"""
Scorer Service — SQS consumer that scores parsed resumes against a job description.

Environment variables (set by ECS task definition):
    SCORE_QUEUE_URL    – SQS queue URL to poll
    PROCESSED_BUCKET   – bucket holding parsed JSON from the Parser
    RESULTS_TABLE_NAME – table to write scored results
    JD_TABLE_NAME      – table holding job descriptions
    AWS_DEFAULT_REGION – AWS region (default: us-east-1)
    RETRY_DELAY_SECONDS – delay before a failed message is retried (default: 20)
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from lib.scoring import load_job_description, score_resume

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SCORE_QUEUE_URL = os.environ["SCORE_QUEUE_URL"]
PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]
RESULTS_TABLE = os.environ["RESULTS_TABLE_NAME"]
JD_TABLE = os.environ["JD_TABLE_NAME"]
REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")

RETRY_DELAY_SECONDS = int(os.environ.get("RETRY_DELAY_SECONDS", "20"))
METRIC_NAMESPACE = "RecruitFlow"

MAX_MESSAGES = 10          # SQS batch size (1-10)
WAIT_SECONDS = 20          # long-poll duration
IDLE_BACKOFF = 5           # sleep when queue is empty

# ---------------------------------------------------------------------------
# Structured JSON logging (CloudWatch Logs Insights friendly)
# ---------------------------------------------------------------------------


class _JSONFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "service": "scorer",
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(_JSONFormatter())
logging.root.handlers = [_handler]
logging.root.setLevel(logging.INFO)
logger = logging.getLogger("scorer")

# ---------------------------------------------------------------------------
# AWS clients
# ---------------------------------------------------------------------------

sqs = boto3.client("sqs", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
dynamodb = boto3.resource("dynamodb", region_name=REGION)
cloudwatch = boto3.client("cloudwatch", region_name=REGION)
results_table = dynamodb.Table(RESULTS_TABLE)

# ---------------------------------------------------------------------------
# Graceful shutdown
# ---------------------------------------------------------------------------

_running = True


def _shutdown(signum: int, _frame) -> None:
    global _running
    logger.info("Received signal %s — shutting down gracefully", signum)
    _running = False


signal.signal(signal.SIGTERM, _shutdown)
signal.signal(signal.SIGINT, _shutdown)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _float_to_decimal(obj):
    """Convert floats to Decimal for DynamoDB compatibility."""
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _float_to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_float_to_decimal(v) for v in obj]
    return obj


def _download_parsed_json(bucket: str, key: str) -> dict:
    """Download and parse the JSON file the Parser wrote to S3."""
    resp = s3.get_object(Bucket=bucket, Key=key)
    return json.loads(resp["Body"].read().decode("utf-8"))


def _emit_duration_metric(duration_ms: float) -> None:
    """Publish ProcessingDuration (Service=scorer) to CloudWatch."""
    try:
        cloudwatch.put_metric_data(
            Namespace=METRIC_NAMESPACE,
            MetricData=[
                {
                    "MetricName": "ProcessingDuration",
                    "Dimensions": [{"Name": "Service", "Value": "scorer"}],
                    "Value": duration_ms,
                    "Unit": "Milliseconds",
                }
            ],
        )
    except ClientError:
        logger.warning("Failed to emit ScoreDuration metric", exc_info=True)


def _write_result(result: dict) -> bool:
    """Persist the scored result to DynamoDB.

    Uses a conditional write keyed on parsed_at: if the same resume+JD
    combination was already scored from the same parse run, it's a
    duplicate SQS delivery and we skip.  A re-upload (new parsed_at) or
    a JD swap always overwrites, so "swap JD without redeploy" works.
    """
    item = _float_to_decimal(result)
    item["scored_at"] = datetime.now(timezone.utc).isoformat()
    try:
        results_table.put_item(
            Item=item,
            ConditionExpression=(
                "attribute_not_exists(resume_id) OR parsed_at <> :pa"
            ),
            ExpressionAttributeValues={":pa": item.get("parsed_at", "")},
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


# ---------------------------------------------------------------------------
# Message handler
# ---------------------------------------------------------------------------


def handle_message(message: dict) -> None:
    """Process one SQS message: download parsed JSON, score, persist."""
    body = json.loads(message["Body"])
    s3_bucket = body.get("bucket", PROCESSED_BUCKET)
    s3_key = body["parsed_key"]
    jd_id = body.get("jd_id", "default")

    logger.info("Scoring %s (JD: %s)", s3_key, jd_id)
    start = time.monotonic()

    # 1. Download parsed resume from S3
    parsed = _download_parsed_json(s3_bucket, s3_key)

    # 2. Load job description (cached after first call)
    jd = load_job_description(JD_TABLE, jd_id)

    # 3. Score
    result = score_resume(parsed, jd)
    result["source_key"] = parsed.get("source_key", "")
    result["parsed_at"] = parsed.get("parsed_at", "")

    # 4. Write result to DynamoDB — idempotent conditional put
    is_new = _write_result(result)

    # 5. Delete message regardless — duplicate work is harmless once guarded
    sqs.delete_message(
        QueueUrl=SCORE_QUEUE_URL,
        ReceiptHandle=message["ReceiptHandle"],
    )

    duration_ms = (time.monotonic() - start) * 1000
    _emit_duration_metric(duration_ms)

    if is_new:
        logger.info(
            "Scored %s -> %.1f (%s) in %.0f ms",
            parsed.get("candidate_name", s3_key),
            result["score"],
            result["recommendation"],
            duration_ms,
        )
    else:
        logger.info(
            "Duplicate delivery for %s — already scored, skipping",
            parsed.get("candidate_name", s3_key),
        )


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------


def main() -> None:
    logger.info("Scorer starting — polling %s", SCORE_QUEUE_URL)

    while _running:
        try:
            resp = sqs.receive_message(
                QueueUrl=SCORE_QUEUE_URL,
                MaxNumberOfMessages=MAX_MESSAGES,
                WaitTimeSeconds=WAIT_SECONDS,
                AttributeNames=["ApproximateReceiveCount"],
            )
        except ClientError:
            logger.exception("SQS receive failed — backing off")
            time.sleep(IDLE_BACKOFF)
            continue

        messages = resp.get("Messages", [])
        if not messages:
            continue  # long-poll returned empty; loop will re-poll

        for msg in messages:
            if not _running:
                break
            try:
                handle_message(msg)
            except Exception:
                logger.exception(
                    "Failed to process message %s — leaving for retry/DLQ",
                    msg["MessageId"],
                )
                # Do NOT delete — SQS redelivers and moves to the DLQ after
                # maxReceiveCount. Shorten the wait so retries happen quickly.
                try:
                    sqs.change_message_visibility(
                        QueueUrl=SCORE_QUEUE_URL,
                        ReceiptHandle=msg["ReceiptHandle"],
                        VisibilityTimeout=RETRY_DELAY_SECONDS,
                    )
                except ClientError:
                    logger.warning("Could not shorten visibility timeout", exc_info=True)

    logger.info("Scorer stopped")


if __name__ == "__main__":
    main()

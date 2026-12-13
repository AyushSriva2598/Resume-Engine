"""Parser service — SQS-driven resume text extraction.

Runs as a long-lived process inside an ECS Fargate task.
Reads from SQS-Parse, writes parsed JSON to S3, enqueues to SQS-Score.
"""

import json
import logging
import os
import signal
import sys
import tempfile
import time
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3

from lib.extractors import parse_resume
from lib.utils import generate_resume_id, get_skill_list

# ---------------------------------------------------------------------------
# Configuration (all from environment — no hardcoded values)
# ---------------------------------------------------------------------------
PARSE_QUEUE_URL = os.environ["PARSE_QUEUE_URL"]
SCORE_QUEUE_URL = os.environ["SCORE_QUEUE_URL"]
PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]
AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
# Seconds before a failed message becomes visible again. Short on purpose so a
# poison message reaches the DLQ (maxReceiveCount=3) in about a minute instead
# of waiting out the full queue visibility timeout for each attempt.
RETRY_DELAY_SECONDS = int(os.environ.get("RETRY_DELAY_SECONDS", "20"))
METRIC_NAMESPACE = "RecruitFlow"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
    stream=sys.stdout,
)
log = logging.getLogger("parser")

# ---------------------------------------------------------------------------
# AWS clients
# ---------------------------------------------------------------------------
sqs = boto3.client("sqs", region_name=AWS_REGION)
s3 = boto3.client("s3", region_name=AWS_REGION)
cloudwatch = boto3.client("cloudwatch", region_name=AWS_REGION)

# ---------------------------------------------------------------------------
# Graceful shutdown (ECS sends SIGTERM before stopping a task)
# ---------------------------------------------------------------------------
_running = True


def _handle_signal(signum, _frame):
    global _running
    log.info("Received signal %s — finishing current message then exiting", signum)
    _running = False


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT, _handle_signal)

# ---------------------------------------------------------------------------
# Skill list (loaded once at startup — reused across all messages)
# ---------------------------------------------------------------------------
SKILL_LIST = get_skill_list()


# ---------------------------------------------------------------------------
# Core processing
# ---------------------------------------------------------------------------

def _emit_metric(duration_ms: float) -> None:
    """Push ProcessingDuration (Service=parser) to CloudWatch.

    One metric name + a Service dimension lets the dashboard and load test
    compare Parser and Scorer latency (p50 / p95) side by side.
    """
    try:
        cloudwatch.put_metric_data(
            Namespace=METRIC_NAMESPACE,
            MetricData=[
                {
                    "MetricName": "ProcessingDuration",
                    "Dimensions": [{"Name": "Service", "Value": "parser"}],
                    "Value": duration_ms,
                    "Unit": "Milliseconds",
                    "Timestamp": datetime.now(timezone.utc),
                }
            ],
        )
    except Exception as exc:
        # Metric emission failure must not kill the pipeline
        log.warning("CloudWatch metric emit failed: %s", exc)


def _process_message(body: dict) -> None:
    """Download a resume from S3, parse it, write results, enqueue for scoring."""
    # The S3 event notification wraps records in a list
    # S3 sends an "s3:TestEvent" when the notification is first configured —
    # it has no Records and nothing to parse, so acknowledge it and move on.
    if body.get("Event") == "s3:TestEvent":
        log.info("Ignoring s3:TestEvent")
        return

    records = body.get("Records", [body])
    for record in records:
        # Support both raw S3 event format and simple {bucket, key} format
        if "s3" in record:
            bucket = record["s3"]["bucket"]["name"]
            # S3 URL-encodes keys in event notifications ("my+resume.pdf")
            key = unquote_plus(record["s3"]["object"]["key"])
        else:
            bucket = record.get("bucket")
            key = record["key"]

        resume_id = generate_resume_id(key)
        log.info("Processing resume_id=%s key=%s", resume_id, key)

        start = time.monotonic()

        # 1. Download to a temp file (Fargate has writable /tmp)
        suffix = os.path.splitext(key)[1] or ".pdf"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp_path = tmp.name
            s3.download_file(bucket, key, tmp_path)

        try:
            # 2. Parse
            parsed = parse_resume(tmp_path, SKILL_LIST)
            parsed["resume_id"] = resume_id
            parsed["source_key"] = key
            parsed["parsed_at"] = datetime.now(timezone.utc).isoformat()

            parsed_json = json.dumps(parsed, indent=2)

            # 3. Write parsed JSON to S3 output bucket
            output_key = f"parsed/{resume_id}.json"
            s3.put_object(
                Bucket=PROCESSED_BUCKET,
                Key=output_key,
                Body=parsed_json.encode("utf-8"),
                ContentType="application/json",
            )
            log.info("Wrote parsed output to s3://%s/%s", PROCESSED_BUCKET, output_key)

            # 4. Enqueue to SQS-Score
            score_message = {
                "resume_id": resume_id,
                "parsed_key": output_key,
                "bucket": PROCESSED_BUCKET,
            }
            sqs.send_message(
                QueueUrl=SCORE_QUEUE_URL,
                MessageBody=json.dumps(score_message),
            )
            log.info("Enqueued resume_id=%s to SQS-Score", resume_id)

        finally:
            # Clean up temp file regardless of success/failure
            os.unlink(tmp_path)

        # 5. Emit parse duration metric
        duration_ms = (time.monotonic() - start) * 1000
        _emit_metric(duration_ms)
        log.info("Parsed resume_id=%s in %.0fms", resume_id, duration_ms)


def _retry_soon(receipt_handle: str) -> None:
    """Make a failed message visible again after RETRY_DELAY_SECONDS."""
    try:
        sqs.change_message_visibility(
            QueueUrl=PARSE_QUEUE_URL,
            ReceiptHandle=receipt_handle,
            VisibilityTimeout=RETRY_DELAY_SECONDS,
        )
    except Exception as exc:
        log.warning("Could not shorten visibility timeout: %s", exc)


def main() -> None:
    """Main loop — long-poll SQS until shutdown signal."""
    log.info(
        "Parser service starting — queue=%s region=%s",
        PARSE_QUEUE_URL, AWS_REGION,
    )

    while _running:
        try:
            resp = sqs.receive_message(
                QueueUrl=PARSE_QUEUE_URL,
                MaxNumberOfMessages=1,       # one at a time for predictable scaling
                WaitTimeSeconds=20,           # long-poll (reduces API calls + cost)
            )
        except Exception as exc:
            log.error("SQS receive failed: %s", exc)
            time.sleep(5)
            continue

        messages = resp.get("Messages", [])
        if not messages:
            continue

        for msg in messages:
            receipt = msg["ReceiptHandle"]
            try:
                body = json.loads(msg["Body"])
                _process_message(body)

                # Delete ONLY after successful processing + downstream writes
                sqs.delete_message(
                    QueueUrl=PARSE_QUEUE_URL,
                    ReceiptHandle=receipt,
                )
                log.info("Deleted processed message from SQS-Parse")

            except Exception as exc:
                # Don't delete — SQS redelivers it and, after maxReceiveCount
                # failures, moves it to the DLQ. Shorten the wait so retries
                # (and the DLQ landing) happen quickly.
                log.error("Failed to process message: %s", exc, exc_info=True)
                _retry_soon(receipt)

    log.info("Parser service shutting down gracefully")


if __name__ == "__main__":
    main()

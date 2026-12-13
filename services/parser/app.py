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
from botocore.exceptions import ClientError

from lib.extractors import parse_resume
from lib.utils import generate_resume_id, get_skill_list

# ---------------------------------------------------------------------------
# Configuration (all from environment — no hardcoded values)
# ---------------------------------------------------------------------------
PARSE_QUEUE_URL = os.environ["PARSE_QUEUE_URL"]
SCORE_QUEUE_URL = os.environ["SCORE_QUEUE_URL"]
PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]
AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
RETRY_DELAY_SECONDS = int(os.environ.get("RETRY_DELAY_SECONDS", "20"))
METRIC_NAMESPACE = "RecruitFlow"

# ---------------------------------------------------------------------------
# Structured JSON logging (CloudWatch Logs Insights friendly)
# ---------------------------------------------------------------------------


class _JSONFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "service": "parser",
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(_JSONFormatter())
logging.root.handlers = [_handler]
logging.root.setLevel(logging.INFO)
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


def _already_processed(resume_id: str) -> bool:
    """Idempotency check — skip if the parsed output already exists in S3."""
    try:
        s3.head_object(Bucket=PROCESSED_BUCKET, Key=f"parsed/{resume_id}.json")
        return True
    except ClientError:
        return False


def _process_record(record: dict) -> None:
    """Process a single S3 event record: download, parse, store, enqueue."""
    if "s3" in record:
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])
    else:
        bucket = record.get("bucket")
        key = record["key"]

    resume_id = generate_resume_id(key)

    if _already_processed(resume_id):
        log.info("Skipping already-processed resume_id=%s", resume_id)
        return

    log.info("Processing resume_id=%s key=%s", resume_id, key)
    start = time.monotonic()

    suffix = os.path.splitext(key)[1] or ".pdf"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp_path = tmp.name
        s3.download_file(bucket, key, tmp_path)

    try:
        parsed = parse_resume(tmp_path, SKILL_LIST)
        parsed["resume_id"] = resume_id
        parsed["source_key"] = key
        parsed["parsed_at"] = datetime.now(timezone.utc).isoformat()

        output_key = f"parsed/{resume_id}.json"
        s3.put_object(
            Bucket=PROCESSED_BUCKET,
            Key=output_key,
            Body=json.dumps(parsed, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        log.info("Wrote parsed output to s3://%s/%s", PROCESSED_BUCKET, output_key)

        sqs.send_message(
            QueueUrl=SCORE_QUEUE_URL,
            MessageBody=json.dumps({
                "resume_id": resume_id,
                "parsed_key": output_key,
                "bucket": PROCESSED_BUCKET,
            }),
        )
        log.info("Enqueued resume_id=%s to SQS-Score", resume_id)
    finally:
        os.unlink(tmp_path)

    duration_ms = (time.monotonic() - start) * 1000
    _emit_metric(duration_ms)
    log.info("Parsed resume_id=%s in %.0fms", resume_id, duration_ms)


def _process_message(body: dict) -> int:
    """Process all S3 event records in one SQS message.

    Returns the number of records that succeeded. Each record is handled
    independently so one failure does not block the others.
    """
    if body.get("Event") == "s3:TestEvent":
        log.info("Ignoring s3:TestEvent")
        return 1  # treat as success so the message is deleted

    records = body.get("Records", [body])
    succeeded = 0
    for record in records:
        try:
            _process_record(record)
            succeeded += 1
        except Exception:
            failed_key = record.get("s3", {}).get("object", {}).get(
                "key", record.get("key", "?"))
            log.exception("Failed to process record key=%s", failed_key)
    return succeeded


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
                succeeded = _process_message(body)
                total = len(body.get("Records", [body]))

                if succeeded == total:
                    sqs.delete_message(
                        QueueUrl=PARSE_QUEUE_URL,
                        ReceiptHandle=receipt,
                    )
                    log.info("Deleted message (%d/%d records ok)", succeeded, total)
                else:
                    log.error("%d/%d records failed — leaving for retry/DLQ", total - succeeded, total)
                    _retry_soon(receipt)

            except Exception as exc:
                log.error("Failed to process message: %s", exc, exc_info=True)
                _retry_soon(receipt)

    log.info("Parser service shutting down gracefully")


if __name__ == "__main__":
    main()

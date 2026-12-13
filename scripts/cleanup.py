#!/usr/bin/env python3
"""
Pre-demo cleanup: empty S3 buckets + results table, purge queues/DLQs, scale ECS to 0.

Usage:
  python scripts/cleanup.py                    # reads terraform-outputs.json
  python scripts/cleanup.py --input-bucket X --processed-bucket Y --results-table Z \
                    --parse-queue-url A --score-queue-url B
"""

import argparse
import sys

import boto3
from botocore.exceptions import ClientError

from _common import load_outputs, pick


def empty_s3_bucket(s3, bucket: str):
    """Delete all objects in a bucket."""
    paginator = s3.get_paginator("list_objects_v2")
    deleted = 0

    for page in paginator.paginate(Bucket=bucket):
        objects = page.get("Contents", [])
        if not objects:
            continue

        delete_keys = [{"Key": obj["Key"]} for obj in objects]
        s3.delete_objects(Bucket=bucket, Delete={"Objects": delete_keys})
        deleted += len(delete_keys)

    print(f"  S3 s3://{bucket}: deleted {deleted} objects")


def empty_dynamodb_table(dynamodb, table_name: str):
    """Delete all items from a DynamoDB table."""
    table = dynamodb.Table(table_name)

    # Get key schema to know which attributes are keys
    key_names = [k["AttributeName"] for k in table.key_schema]
    deleted = 0

    scan_kwargs = {"ProjectionExpression": ", ".join(key_names)}
    while True:
        resp = table.scan(**scan_kwargs)
        items = resp.get("Items", [])

        with table.batch_writer() as batch:
            for item in items:
                key = {k: item[k] for k in key_names}
                batch.delete_item(Key=key)
                deleted += 1

        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    print(f"  DynamoDB {table_name}: deleted {deleted} items")


def purge_sqs_queue(sqs, queue_url: str, name: str):
    """Purge all messages from a queue."""
    try:
        sqs.purge_queue(QueueUrl=queue_url)
        print(f"  SQS {name}: purged")
    except ClientError as e:
        if "PurgeQueueInProgress" in str(e):
            print(f"  SQS {name}: purge already in progress (wait 60s)")
        else:
            print(f"  SQS {name}: ERROR - {e.response['Error']['Message']}")


def main():
    parser = argparse.ArgumentParser(description="Pre-demo cleanup — reset all pipeline state")
    parser.add_argument("--config", help="terraform-outputs.json (default: ./terraform-outputs.json)")
    parser.add_argument("--input-bucket")
    parser.add_argument("--processed-bucket")
    parser.add_argument("--results-table")
    parser.add_argument("--parse-queue-url")
    parser.add_argument("--score-queue-url")
    parser.add_argument("--parse-dlq-url")
    parser.add_argument("--score-dlq-url")
    parser.add_argument("--cluster")
    parser.add_argument("--region")
    args = parser.parse_args()

    out = load_outputs(args.config)
    args.input_bucket = pick(args.input_bucket, out, "input_bucket", "INPUT_BUCKET")
    args.processed_bucket = pick(args.processed_bucket, out, "processed_bucket", "PROCESSED_BUCKET")
    args.results_table = pick(args.results_table, out, "results_table", "RESULTS_TABLE")
    args.parse_queue_url = pick(args.parse_queue_url, out, "parse_queue_url", "PARSE_QUEUE_URL")
    args.score_queue_url = pick(args.score_queue_url, out, "score_queue_url", "SCORE_QUEUE_URL")
    args.parse_dlq_url = pick(args.parse_dlq_url, out, "parse_dlq_url", "PARSE_DLQ_URL")
    args.score_dlq_url = pick(args.score_dlq_url, out, "score_dlq_url", "SCORE_DLQ_URL")
    args.cluster = pick(args.cluster, out, "ecs_cluster")
    args.region = pick(args.region, out, "aws_region", "AWS_REGION", "us-east-1")
    services = [out.get("parser_service"), out.get("scorer_service")]

    missing = []
    if not args.input_bucket:
        missing.append("--input-bucket")
    if not args.processed_bucket:
        missing.append("--processed-bucket")
    if not args.results_table:
        missing.append("--results-table")
    if not args.parse_queue_url:
        missing.append("--parse-queue-url")
    if not args.score_queue_url:
        missing.append("--score-queue-url")

    if missing:
        print(f"[ERROR] Missing required args: {', '.join(missing)}", file=sys.stderr)
        print("  Provide them directly or via --config terraform-outputs.json", file=sys.stderr)
        sys.exit(1)

    s3 = boto3.client("s3", region_name=args.region)
    ecs = boto3.client("ecs", region_name=args.region)
    sqs = boto3.client("sqs", region_name=args.region)
    dynamodb = boto3.resource("dynamodb", region_name=args.region)

    print("Pre-demo cleanup starting...\n")

    # Scale both services to zero first so nothing refills the queues mid-cleanup
    if args.cluster:
        for svc in filter(None, services):
            try:
                ecs.update_service(cluster=args.cluster, service=svc, desiredCount=0)
                print(f"  ECS {svc}: desired count -> 0")
            except ClientError as e:
                print(f"  ECS {svc}: ERROR - {e.response['Error']['Message']}")

    # Empty buckets
    empty_s3_bucket(s3, args.input_bucket)
    empty_s3_bucket(s3, args.processed_bucket)

    # Empty results table (keep JD table intact)
    empty_dynamodb_table(dynamodb, args.results_table)

    # Purge queues
    purge_sqs_queue(sqs, args.parse_queue_url, "SQS-Parse")
    purge_sqs_queue(sqs, args.score_queue_url, "SQS-Score")

    # Purge DLQs if provided
    if args.parse_dlq_url:
        purge_sqs_queue(sqs, args.parse_dlq_url, "SQS-Parse-DLQ")
    if args.score_dlq_url:
        purge_sqs_queue(sqs, args.score_dlq_url, "SQS-Score-DLQ")

    print("\n[OK] Cleanup complete — pipeline is ready for a fresh demo run")


if __name__ == "__main__":
    main()

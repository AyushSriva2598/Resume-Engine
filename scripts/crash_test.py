#!/usr/bin/env python3
"""Crash Test 1 — kill a parser task mid-processing, prove zero data loss.

Usage:
    python3 scripts/crash_test.py

Flow:
  1. Upload 50 resumes
  2. Poll until parser task is RUNNING
  3. Wait 5 seconds (let it process a few, but not all)
  4. Kill the task
  5. Print status and PAUSE — you verify on the dashboard
  6. Press Enter → resume autoscaling, wait for all results
"""

import os
import sys
import time

import boto3

REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
CLUSTER = "recruitflow"
PARSER_SERVICE = "parser-service"
INPUT_BUCKET = f"recruitflow-input-{boto3.client('sts', region_name=REGION).get_caller_identity()['Account']}"
RESULTS_TABLE = "recruitflow-results"

s3 = boto3.client("s3", region_name=REGION)
ecs = boto3.client("ecs", region_name=REGION)
sqs = boto3.client("sqs", region_name=REGION)
dynamodb = boto3.resource("dynamodb", region_name=REGION)
table = dynamodb.Table(RESULTS_TABLE)

BULK_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "bulk-resumes")


def count_results():
    n, kwargs = 0, {"Select": "COUNT"}
    while True:
        resp = table.scan(**kwargs)
        n += resp["Count"]
        if "LastEvaluatedKey" not in resp:
            return n
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def running_task_arns():
    resp = ecs.list_tasks(cluster=CLUSTER, serviceName=PARSER_SERVICE, desiredStatus="RUNNING")
    return resp.get("taskArns", [])


def upload_bulk():
    files = sorted(f for f in os.listdir(BULK_DIR)
                   if f.endswith((".pdf", ".docx")))
    print(f"  Uploading {len(files)} resumes...")
    for f in files:
        s3.upload_file(os.path.join(BULK_DIR, f), INPUT_BUCKET, f"crash-test/{f}")
    print(f"  Done — {len(files)} files in s3://{INPUT_BUCKET}/crash-test/")


def main():
    baseline = count_results()
    print("=" * 60)
    print("  CRASH TEST 1 — Kill parser mid-processing")
    print(f"  Results already in table: {baseline}")
    print("=" * 60)

    # Step 1: Upload
    print("\n[1/5] Uploading 50 resumes...")
    upload_bulk()

    # Step 2: Wait for parser to start
    print("\n[2/5] Waiting for parser task to start...")
    for i in range(120):
        tasks = running_task_arns()
        if tasks:
            print(f"  Parser task RUNNING: {tasks[0]}")
            break
        sys.stdout.write(".")
        sys.stdout.flush()
        time.sleep(2)
    else:
        print("\n  [ERROR] Parser never started after 4 min. Check alarms.")
        sys.exit(1)

    # Step 3: Let it process a few (5 seconds)
    print("\n[3/5] Letting parser work for 5 seconds...")
    time.sleep(5)
    results_before_kill = count_results() - baseline
    print(f"  Processed so far: {results_before_kill} resumes")

    # Step 4: Kill the task
    task_arn = running_task_arns()[0]
    print(f"\n[4/5] KILLING task: {task_arn}")
    ecs.stop_task(
        cluster=CLUSTER,
        task=task_arn,
        reason="Crash test 1: simulating mid-processing failure"
    )
    print("  Task killed!")

    time.sleep(3)
    results_after_kill = count_results() - baseline
    print(f"\n  Results before kill: {results_before_kill}")
    print(f"  Results after kill:  {results_after_kill}")
    print(f"  Remaining to process: {50 - results_after_kill}")

    # Step 5: Pause for verification
    print("\n" + "=" * 60)
    print("  CHECK THE DASHBOARD NOW:")
    print("    - Running Tasks should show 0 (task was killed)")
    print("    - SQS Parse Queue should show remaining messages")
    print("    - Messages are SAFE — visibility timeout will return them")
    print("=" * 60)
    input("\n  Press ENTER when ready to resume processing...\n")

    # Step 6: Wait for autoscaling to recover
    print("[5/5] Waiting for autoscaling to recover and finish all 50...")
    print(f"  {'t(s)':>5}  {'parser':>6}  {'results':>10}")
    t0 = time.monotonic()
    while time.monotonic() - t0 < 600:
        now = time.monotonic() - t0
        tasks = running_task_arns()
        current = count_results() - baseline
        print(f"  {now:5.0f}  {len(tasks):6d}  {current:4d}/50")
        if current >= 50:
            break
        time.sleep(10)

    final = count_results() - baseline
    print("\n" + "=" * 60)
    print(f"  RESULT: {final}/50 resumes processed")
    if final >= 50:
        print("  ZERO DATA LOSS — crash test PASSED")
    else:
        print(f"  {50 - final} resumes missing — check DLQs")
    print("=" * 60)


if __name__ == "__main__":
    main()

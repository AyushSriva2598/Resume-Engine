#!/usr/bin/env python3
"""
Load test for the RecruitFlow pipeline (Act 3 scalability + Act 5 performance).

    python scripts/load_test.py --count 50

Uploads N resumes (cycling through bulk-resumes/ or test-resumes/) under a
unique run prefix, then polls SQS / ECS / DynamoDB every few seconds until all
N results exist. Reports:

  * total wall-clock drain time and throughput (resumes/min)
  * per-queue drain time (Parse, Score)
  * scaling response time  (first upload -> first Parser task RUNNING)
  * peak task count per service (proof autoscaling kicked in)
  * end-to-end latency p50 / p95 per resume (S3 upload -> scored)
  * per-service processing latency p50 / p95 (custom CloudWatch metrics)
"""

import argparse
import math
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr

from _common import ROOT, load_outputs, pick, require

SUPPORTED = {".pdf", ".docx"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def percentile(values, pct):
    """Nearest-rank percentile (no numpy needed)."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def queue_depth(sqs, url) -> int:
    """Visible + in-flight messages."""
    a = sqs.get_queue_attributes(
        QueueUrl=url,
        AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"],
    )["Attributes"]
    return int(a["ApproximateNumberOfMessages"]) + int(a["ApproximateNumberOfMessagesNotVisible"])


def running_tasks(ecs, cluster, service) -> int:
    if not cluster or not service:
        return 0
    svcs = ecs.describe_services(cluster=cluster, services=[service])["services"]
    return svcs[0]["runningCount"] if svcs else 0


def count_results(table) -> int:
    n, kwargs = 0, {"Select": "COUNT"}
    while True:
        resp = table.scan(**kwargs)
        n += resp["Count"]
        if "LastEvaluatedKey" not in resp:
            return n
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def upload(s3, bucket, prefix, count, source_dir):
    files = sorted(f for f in Path(source_dir).iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED)
    if not files:
        sys.exit(f"[ERROR] No PDF/DOCX files in {source_dir} — run: python scripts/generate_resumes.py")
    for i in range(count):
        src = files[i % len(files)]
        s3.upload_file(str(src), bucket, f"{prefix}/{i:04d}_{src.name}")


def e2e_latencies(s3, table, bucket, prefix):
    """Seconds from S3 upload (LastModified) to scored_at, per resume of this run."""
    uploaded = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix + "/"):
        for obj in page.get("Contents", []):
            uploaded[obj["Key"]] = obj["LastModified"]
    out, kwargs = [], {"FilterExpression": Attr("source_key").begins_with(prefix + "/")}
    while True:
        resp = table.scan(**kwargs)
        for item in resp["Items"]:
            t0 = uploaded.get(item.get("source_key"))
            if t0 and item.get("scored_at"):
                out.append((datetime.fromisoformat(item["scored_at"]) - t0).total_seconds())
        if "LastEvaluatedKey" not in resp:
            return out
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def service_latency(cw, service, start, end):
    """(p50_ms, p95_ms) from the RecruitFlow/ProcessingDuration metric, or None."""
    resp = cw.get_metric_statistics(
        Namespace="RecruitFlow", MetricName="ProcessingDuration",
        Dimensions=[{"Name": "Service", "Value": service}],
        StartTime=start - timedelta(minutes=1), EndTime=end + timedelta(minutes=1),
        Period=60, ExtendedStatistics=["p50", "p95"],
    )
    pts = resp.get("Datapoints", [])
    if not pts:
        return None
    return (statistics.median(p["ExtendedStatistics"]["p50"] for p in pts),
            max(p["ExtendedStatistics"]["p95"] for p in pts))


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Load test the RecruitFlow pipeline")
    ap.add_argument("--count", type=int, default=50, help="Resumes to upload (default: 50)")
    ap.add_argument("--source-dir", help="Resumes to cycle through (default: bulk-resumes, else test-resumes)")
    ap.add_argument("--timeout", type=int, default=900, help="Give up after N seconds (default: 900)")
    ap.add_argument("--poll-interval", type=int, default=5)
    ap.add_argument("--config", help="terraform-outputs.json (default: ./terraform-outputs.json)")
    ap.add_argument("--bucket")
    ap.add_argument("--parse-queue-url")
    ap.add_argument("--score-queue-url")
    ap.add_argument("--parse-dlq-url")
    ap.add_argument("--score-dlq-url")
    ap.add_argument("--results-table")
    ap.add_argument("--cluster")
    ap.add_argument("--region")
    args = ap.parse_args()

    out = load_outputs(args.config)
    region = pick(args.region, out, "aws_region", "AWS_REGION", "us-east-1")
    bucket = pick(args.bucket, out, "input_bucket", "INPUT_BUCKET")
    pq = pick(args.parse_queue_url, out, "parse_queue_url", "PARSE_QUEUE_URL")
    sq = pick(args.score_queue_url, out, "score_queue_url", "SCORE_QUEUE_URL")
    pdlq = pick(args.parse_dlq_url, out, "parse_dlq_url", "PARSE_DLQ_URL")
    sdlq = pick(args.score_dlq_url, out, "score_dlq_url", "SCORE_DLQ_URL")
    table_name = pick(args.results_table, out, "results_table", "RESULTS_TABLE")
    cluster = pick(args.cluster, out, "ecs_cluster")
    parser_svc, scorer_svc = out.get("parser_service"), out.get("scorer_service")
    require(bucket=bucket, parse_queue_url=pq, score_queue_url=sq, results_table=table_name)

    source_dir = args.source_dir or str(ROOT / ("bulk-resumes" if (ROOT / "bulk-resumes").is_dir() else "test-resumes"))

    s3 = boto3.client("s3", region_name=region)
    sqs = boto3.client("sqs", region_name=region)
    ecs = boto3.client("ecs", region_name=region)
    cw = boto3.client("cloudwatch", region_name=region)
    table = boto3.resource("dynamodb", region_name=region).Table(table_name)

    run_id = datetime.now().strftime("loadtest-%Y%m%d-%H%M%S")
    baseline = count_results(table)
    print("=" * 64)
    print(f"  LOAD TEST  {args.count} resumes   run={run_id}")
    print(f"  Cluster: {cluster or '(unknown)'}   results already in table: {baseline}")
    print("=" * 64)

    # ---- upload ----------------------------------------------------------
    started_utc = datetime.now(timezone.utc)
    t0 = time.monotonic()
    upload(s3, bucket, run_id, args.count, source_dir)
    upload_time = time.monotonic() - t0
    print(f"\n[1/3] Uploaded {args.count} files in {upload_time:.1f}s — watching the pipeline...\n")
    print(f"  {'t(s)':>5}  {'parse-q':>7} {'score-q':>7}  {'parser':>6} {'scorer':>6}  {'results':>7}")

    # ---- watch -----------------------------------------------------------
    first_task = parse_drained = score_drained = None
    saw_parse = saw_score = False
    peak_parser = peak_scorer = 0
    new_results = 0
    while time.monotonic() - t0 < args.timeout:
        now = time.monotonic() - t0
        pd, sd = queue_depth(sqs, pq), queue_depth(sqs, sq)
        pt, st = running_tasks(ecs, cluster, parser_svc), running_tasks(ecs, cluster, scorer_svc)
        new_results = count_results(table) - baseline
        peak_parser, peak_scorer = max(peak_parser, pt), max(peak_scorer, st)

        saw_parse, saw_score = saw_parse or pd > 0, saw_score or sd > 0
        if first_task is None and pt > 0:
            first_task = now
        if parse_drained is None and saw_parse and pd == 0:
            parse_drained = now
        if score_drained is None and saw_score and sd == 0 and parse_drained is not None:
            score_drained = now
        print(f"  {now:5.0f}  {pd:7d} {sd:7d}  {pt:6d} {st:6d}  {new_results:4d}/{args.count}")

        if new_results >= args.count:
            break
        if pdlq and sdlq and pd == sd == 0:
            in_dlq = queue_depth(sqs, pdlq) + queue_depth(sqs, sdlq)
            if new_results + in_dlq >= args.count:
                print("  (remaining resumes are in the DLQ)")
                break
        time.sleep(args.poll_interval)

    total = time.monotonic() - t0
    finished_utc = datetime.now(timezone.utc)

    # ---- latency ---------------------------------------------------------
    print("\n[2/3] Computing latency...")
    e2e = e2e_latencies(s3, table, bucket, run_id)
    svc_lat = {}
    for svc in ("parser", "scorer"):
        for _ in range(4):  # custom metrics land in CloudWatch ~1-2 min late
            svc_lat[svc] = service_latency(cw, svc, started_utc, finished_utc)
            if svc_lat[svc]:
                break
            time.sleep(20)

    # ---- report ----------------------------------------------------------
    def fmt(v):
        return f"{v:.1f}s" if v is not None else "n/a"

    print("\n[3/3] RESULTS")
    print("=" * 64)
    print(f"  Resumes uploaded           {args.count}")
    print(f"  Results in DynamoDB        {new_results}/{args.count}")
    print(f"  Total drain time           {total:.1f}s   (upload -> last result)")
    print(f"  Throughput                 {(new_results / total * 60) if total else 0:.1f} resumes/min")
    print(f"  Parse queue drained at     {fmt(parse_drained)}")
    print(f"  Score queue drained at     {fmt(score_drained)}")
    print(f"  Scaling response time      {fmt(first_task)}   (upload -> first Parser task running)")
    print(f"  Peak tasks                 parser={peak_parser}  scorer={peak_scorer}")
    if e2e:
        print(f"  End-to-end latency         p50={percentile(e2e, 50):.1f}s  "
              f"p95={percentile(e2e, 95):.1f}s  (upload -> scored)")
    for svc in ("parser", "scorer"):
        lat = svc_lat.get(svc)
        label = f"{svc.capitalize()} processing latency"
        text = f"p50={lat[0] / 1000:.2f}s  p95={lat[1] / 1000:.2f}s" if lat else "n/a (metric not published yet)"
        print(f"  {label:<26} {text}")
    print("=" * 64)

    if new_results < args.count:
        print(f"\n[WARN] Only {new_results}/{args.count} results — check the DLQs")
        sys.exit(1)
    print(f"\n[OK] All {args.count} resumes processed. Dashboard: see `terraform output dashboard_url`")


if __name__ == "__main__":
    main()

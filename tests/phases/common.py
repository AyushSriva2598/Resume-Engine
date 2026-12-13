"""Shared helpers for the per-phase live tests (run AFTER `terraform apply`).

Each phase script is independent: it resets only what it needs, checks its own
preconditions, prints PASS/FAIL lines and exits non-zero if anything failed.
Run:  python tests/phases/phaseN_*.py     (needs AWS creds + terraform-outputs.json)
"""
import sys
import time
from datetime import datetime
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from _common import load_outputs  # noqa: E402

OUT = load_outputs()
if not OUT:
    sys.exit("[ERROR] no terraform outputs - run `make outputs` first")
REGION = OUT.get("aws_region", "us-east-1")
CLUSTER = OUT["ecs_cluster"]
PARSER = OUT["parser_service"]
SCORER = OUT["scorer_service"]

s3 = boto3.client("s3", region_name=REGION)
sqs = boto3.client("sqs", region_name=REGION)
ecs = boto3.client("ecs", region_name=REGION)
ecr = boto3.client("ecr", region_name=REGION)
iam = boto3.client("iam", region_name=REGION)
cw = boto3.client("cloudwatch", region_name=REGION)
aas = boto3.client("application-autoscaling", region_name=REGION)
ddb = boto3.resource("dynamodb", region_name=REGION)
results_table = ddb.Table(OUT["results_table"])

_results = []


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def check(name, ok, detail=""):
    _results.append((name, bool(ok)))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  -- {detail}" if detail else ""), flush=True)
    return bool(ok)


def finish(title):
    failed = [n for n, ok in _results if not ok]
    print(f"\n== {title}: {len(_results) - len(failed)}/{len(_results)} checks passed ==")
    for n in failed:
        print(f"   FAILED: {n}")
    sys.exit(1 if failed else 0)


def depth(url):
    a = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=[
        "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
    return int(a["ApproximateNumberOfMessages"]) + int(a["ApproximateNumberOfMessagesNotVisible"])


def counts(svc):
    s = ecs.describe_services(cluster=CLUSTER, services=[svc])["services"][0]
    return s["desiredCount"], s["runningCount"]


def result_count():
    n, kw = 0, {"Select": "COUNT"}
    while True:
        r = results_table.scan(**kw)
        n += r["Count"]
        if "LastEvaluatedKey" not in r:
            return n
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def wait_for(cond, timeout, interval=5, label=""):
    """Poll cond() until truthy; returns (ok, seconds_elapsed)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        v = cond()
        if v:
            return True, time.monotonic() - t0
        time.sleep(interval)
    return False, time.monotonic() - t0


def purge_all():
    """Empty buckets/table/queues and set both services to 0 (like `make cleanup`, quieter)."""
    import subprocess
    subprocess.run([sys.executable, str(ROOT / "scripts" / "cleanup.py")], check=False, capture_output=True)
    # purge is async + rate limited; give SQS a moment
    time.sleep(3)


def upload_dir(directory, prefix=""):
    n = 0
    for f in sorted(Path(directory).iterdir()):
        if f.suffix.lower() in (".pdf", ".docx"):
            s3.upload_file(str(f), OUT["input_bucket"], prefix + f.name)
            n += 1
    return n


def seed_jd():
    import seed_jd
    seed_jd.seed_job_description(OUT["jd_table"], REGION)

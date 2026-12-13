#!/usr/bin/env python3
"""Seed the job-descriptions DynamoDB table with the default job description.

The Scorer reads jd_id="default" unless a message names another JD, so the
default record MUST use that id. Re-run with --from-file to swap the JD live —
no redeploy needed (running Scorer tasks re-read the record every ~30 s).
"""

import argparse
import json
import sys
import uuid

import boto3
from botocore.exceptions import ClientError

from _common import load_outputs, pick, require

DEFAULT_JD = {
    "jd_id": "default",
    "title": "Senior Software Engineer",
    "department": "Engineering",
    "required_skills": [
        "python", "aws", "docker", "sql",
        "git", "linux", "rest api", "ci/cd",
    ],
    "preferred_skills": [
        "kubernetes", "terraform", "redis", "graphql",
        "typescript", "react", "kafka", "elasticsearch",
    ],
    "weights": {"required": 70, "preferred": 30},
    "min_experience_years": 3,
}


def seed_job_description(table_name: str, region: str, jd: dict | None = None):
    jd = jd or DEFAULT_JD
    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    try:
        table.put_item(Item=jd)
    except ClientError as e:
        sys.exit(f"[ERROR] Failed to seed JD: {e.response['Error']['Message']}")
    print(f"[OK] Seeded JD '{jd['title']}' (jd_id={jd['jd_id']}) into {table_name}")
    print(f"     required : {', '.join(jd['required_skills'])}")
    print(f"     preferred: {', '.join(jd['preferred_skills'])}")


def main():
    ap = argparse.ArgumentParser(description="Seed a job description into DynamoDB")
    ap.add_argument("--table", help="JD table (default: from terraform outputs)")
    ap.add_argument("--region")
    ap.add_argument("--config", help="terraform-outputs.json (default: ./terraform-outputs.json)")
    ap.add_argument("--from-file", help="JSON file with a custom JD (jd_id defaults to 'default')")
    args = ap.parse_args()

    out = load_outputs(args.config)
    table = pick(args.table, out, "jd_table", "JD_TABLE")
    region = pick(args.region, out, "aws_region", "AWS_REGION", "us-east-1")
    require(table=table)

    jd = None
    if args.from_file:
        with open(args.from_file) as f:
            jd = json.load(f)
        jd.setdefault("jd_id", "default")
        jd.setdefault("title", jd["jd_id"] or str(uuid.uuid4()))
        print(f"Loaded custom JD from {args.from_file}")

    seed_job_description(table, region, jd)


if __name__ == "__main__":
    main()

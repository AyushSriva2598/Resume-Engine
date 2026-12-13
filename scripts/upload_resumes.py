#!/usr/bin/env python3
"""Upload resume files (PDF/DOCX) from a local directory to the S3 input bucket.

Same effect as: aws s3 cp ./test-resumes/ s3://<input-bucket>/ --recursive
"""

import argparse
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from _common import ROOT, load_outputs, pick, require

SUPPORTED_EXTENSIONS = {".pdf", ".docx"}  # what the Parser can extract text from


def upload_resumes(bucket: str, directory: str, region: str) -> int:
    s3 = boto3.client("s3", region_name=region)
    dir_path = Path(directory)
    if not dir_path.is_dir():
        sys.exit(f"[ERROR] Directory not found: {directory}")

    files = sorted(f for f in dir_path.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS)
    if not files:
        print(f"[WARN] No PDF/DOCX files in {directory} — run: python scripts/generate_resumes.py")
        return 0

    uploaded = 0
    for f in files:
        try:
            s3.upload_file(str(f), bucket, f.name)
            print(f"  Uploaded: {f.name}")
            uploaded += 1
        except ClientError as e:
            print(f"  [ERROR] {f.name}: {e.response['Error']['Message']}", file=sys.stderr)
    print(f"\n[OK] {uploaded}/{len(files)} files uploaded to s3://{bucket}/")
    return uploaded


def main():
    ap = argparse.ArgumentParser(description="Upload resumes to the S3 input bucket")
    ap.add_argument("--bucket", help="Input bucket (default: from terraform outputs)")
    ap.add_argument("--dir", default=str(ROOT / "test-resumes"), help="Folder of resumes (default: test-resumes)")
    ap.add_argument("--region")
    ap.add_argument("--config")
    args = ap.parse_args()

    out = load_outputs(args.config)
    bucket = pick(args.bucket, out, "input_bucket", "INPUT_BUCKET")
    region = pick(args.region, out, "aws_region", "AWS_REGION", "us-east-1")
    require(bucket=bucket)
    upload_resumes(bucket, args.dir, region)


if __name__ == "__main__":
    main()

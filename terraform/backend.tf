# ──────────────────────────────────────────────────────────────
# Remote state: S3 bucket + DynamoDB lock table.
#
# Partial configuration — the bucket name includes the AWS account id (bucket
# names are global) and backend blocks cannot use variables, so `make init`
# supplies the values with -backend-config. First time only: `make bootstrap`
# creates the bucket and lock table (idempotent).
# ──────────────────────────────────────────────────────────────
terraform {
  backend "s3" {}
}

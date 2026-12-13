#!/usr/bin/env python3
"""Phase 0 - Opening / pre-demo state: everything deployed, services idle at 0, images present."""
from common import *  # noqa: F401,F403
import common as c

log("Phase 0: infrastructure & opening state")
for k in ("input_bucket", "processed_bucket", "parse_queue_url", "score_queue_url", "parse_dlq_url", "score_dlq_url",
          "results_table", "jd_table", "ecs_cluster", "parser_service", "scorer_service", "dashboard_url"):
    c.check(f"output {k} present", bool(c.OUT.get(k)))

c.check("cluster is named 'recruitflow'", c.CLUSTER == "recruitflow", c.CLUSTER)
c.check("services named parser-service / scorer-service", (c.PARSER, c.SCORER) == ("parser-service", "scorer-service"))

for svc in (c.PARSER, c.SCORER):
    d, r = c.counts(svc)
    c.check(f"{svc} idle at 0 tasks (opening scene)", d == 0 and r == 0, f"desired={d} running={r}")

for b in (c.OUT["input_bucket"], c.OUT["processed_bucket"]):
    enc = c.s3.get_bucket_encryption(Bucket=b)["ServerSideEncryptionConfiguration"]["Rules"][0][
        "ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"]
    c.check(f"{b} encrypted with KMS", enc == "aws:kms", enc)
    pab = c.s3.get_public_access_block(Bucket=b)["PublicAccessBlockConfiguration"]
    c.check(f"{b} blocks public access", all(pab.values()))

for q in ("parse_queue_url", "score_queue_url", "parse_dlq_url", "score_dlq_url"):
    a = c.sqs.get_queue_attributes(QueueUrl=c.OUT[q], AttributeNames=["All"])["Attributes"]
    c.check(f"{q} encrypted (SSE)", a.get("SqsManagedSseEnabled") == "true")
    if q in ("parse_queue_url", "score_queue_url"):
        c.check(f"{q} visibility 300s, retention 4d", a["VisibilityTimeout"] == "300" and a["MessageRetentionPeriod"] == "345600")
        import json
        c.check(f"{q} DLQ maxReceiveCount=3", json.loads(a["RedrivePolicy"])["maxReceiveCount"] == 3)

for repo in ("recruitflow/parser", "recruitflow/scorer"):
    imgs = c.ecr.describe_images(repositoryName=repo)["imageDetails"]
    tags = [t for i in imgs for t in i.get("imageTags", [])]
    c.check(f"ECR {repo} has an image", bool(tags), f"tags={tags}")

c.check("dashboard exists", bool(c.cw.get_dashboard(DashboardName="recruitflow-dashboard")["DashboardBody"]))
rules = c.s3.get_bucket_notification_configuration(Bucket=c.OUT["input_bucket"]).get("QueueConfigurations", [])
c.check("S3 -> SQS-Parse notification configured", len(rules) == 1)
finish("Phase 0")

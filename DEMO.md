# RecruitFlow — Demo Runbook

Command-by-command companion to the demo script (Opening + Acts 1–6 + Closing, ~23 min).
Every command below works against this repo as written.

## Prerequisites

- **AWS CLI v2** configured with credentials (`aws sts get-caller-identity`)
- **Terraform ≥ 1.5** (uses `backend "s3" {}` partial config)
- **Docker** running (`docker info`)
- **Python 3.11+** with `pip` (for `make venv`)
- **make** (GNU Make)

## 0. One-time setup (before the day)

```bash
aws sts get-caller-identity                 # credentials OK?
make venv && source .venv/bin/activate      # python deps for scripts/
make generate                               # builds test-resumes/ (10) + bulk-resumes/ (50) as real PDF/DOCX
make init                                   # S3 backend + DynamoDB lock, terraform init
make apply                                  # infra (creates the ECR repos; services idle at 0 tasks)
make push TAG=v1                            # build + push images (ECR is immutable: one new TAG per push; v1 = terraform default)
make seed                                   # job description  (jd_id = "default")
source scripts/demo-env.sh                  # exports $INPUT_BUCKET $CLUSTER $PARSE_QUEUE ... for the commands below
```

> Order matters once: `make apply` creates the ECR repos, then `make push TAG=v1`. Services start at **0 tasks**, so
> nothing pulls an image until work arrives. If you push a different tag, run `make apply TAG=<tag>` afterwards.

## 10 minutes before (pre-demo checklist)

```bash
make cleanup            # ECS -> 0, empty buckets + results table, purge queues + DLQs, autoscaling resumed
source scripts/demo-env.sh
make seed               # cleanup keeps the JD table, but re-seed if you edited it
terraform -chdir=terraform output dashboard_url
```
Open tabs: CloudWatch dashboard · ECS · SQS · DynamoDB · S3 · terminal in the repo root.
Have ready: `test-resumes/` (10 files) · `bulk-resumes/` (50) · `poison/corrupted_resume.pdf`.

## Opening
ECS shows `parser-service` / `scorer-service` at 0 tasks, input bucket empty, results table empty, dashboard flat.

## Act 1 — Microservices proof
```bash
docker images | grep recruitflow             # two images, different sizes — quote the REAL numbers
cat services/parser/Dockerfile services/scorer/Dockerfile
cat services/parser/requirements.txt services/scorer/requirements.txt   # PyPDF2+python-docx vs boto3 only
aws ecs describe-services --cluster $CLUSTER --services $PARSER_SERVICE $SCORER_SERVICE \
  --query 'services[].{name:serviceName,desired:desiredCount,taskDef:taskDefinition}'
aws sqs list-queues --queue-url-prefix https://sqs.us-east-1.amazonaws.com   # 2 queues + 2 DLQs
aws application-autoscaling describe-scaling-policies --service-namespace ecs \
  --query 'ScalingPolicies[?PolicyType==`TargetTrackingScaling`].{policy:PolicyName,target:TargetTrackingScalingPolicyConfiguration.TargetValue}'
```
Targets shown: Parser **50**, Scorer **200** messages/task (backlog-per-task, metric math on SQS + RunningTaskCount).

## Act 2 — Live pipeline run
```bash
aws s3 cp ./test-resumes/ s3://$INPUT_BUCKET/ --recursive     # 10 files (5 PDF + 5 DOCX)
# watch dashboard: SQS-Parse 0 -> 10, parser task starts, SQS-Score fills, scorer starts
aws dynamodb scan --table-name $RESULTS_TABLE --select COUNT
make results                                                   # ranked list, best first (DynamoDB GSI does the sort)
aws s3 ls s3://$PROCESSED_BUCKET/parsed/ ; aws s3 cp s3://$PROCESSED_BUCKET/parsed/<id>.json -
```
Expected spread (default JD): Deepika 100, Meera 100, Rahul 85, Ananya 61, Priya 52, Amit 35, Sneha 17, Vikram 15, Ravi 9, Suresh 0.

Swap the JD live (viva Q "different job postings"): `python scripts/seed_jd.py --from-file my_jd.json` — running Scorer tasks pick it up within ~30 s, no redeploy.

## Act 3 — Scalability
```bash
make upload-bulk                    # or: aws s3 cp ./bulk-resumes/ s3://$INPUT_BUCKET/ --recursive
aws ecs describe-services --cluster $CLUSTER --services $PARSER_SERVICE --query 'services[0].[desiredCount,runningCount]'
```
Scaling signal = `(visible + in-flight) / running tasks`, target 50 (Parser) / 200 (Scorer). Dashboard panel
"Backlog per Task" plots it. Scale-to-zero: 3 empty minutes -> `drain-to-zero` alarm -> 0 tasks.

## Act 4 — HA & fault tolerance
1. **Kill a worker** — `make upload` then
   `aws ecs stop-task --cluster $CLUSTER --task <arn> --reason "Demo: simulating task failure"`
   (`aws ecs list-tasks --cluster $CLUSTER --service-name $PARSER_SERVICE`). ECS launches a replacement; count results = 10.
2. **Kill ALL workers** — pause autoscaling first, otherwise wake-from-zero restarts a task for you:
   ```bash
   make pause-scaling
   make upload
   aws ecs update-service --cluster $CLUSTER --service $PARSER_SERVICE --desired-count 0
   aws ecs update-service --cluster $CLUSTER --service $SCORER_SERVICE --desired-count 0
   # SQS console: messages stay (retention 4 days)
   aws ecs update-service --cluster $CLUSTER --service $PARSER_SERVICE --desired-count 1
   aws ecs update-service --cluster $CLUSTER --service $SCORER_SERVICE --desired-count 1
   make resume-scaling             # after the queue drains
   ```
3. **Poison message** — `aws s3 cp poison/corrupted_resume.pdf s3://$INPUT_BUCKET/` (`make poison` does the same).
   Parser fails, retries every ~20 s, 3rd failure -> `$PARSE_DLQ` (about a minute). Show:
   `aws sqs get-queue-attributes --queue-url $PARSE_DLQ --attribute-names ApproximateNumberOfMessages`
   An SNS alarm (`parse-dlq-not-empty`) fires; set `alert_email` to receive it.

## Act 5 — Performance
```bash
make load-test COUNT=50     # prints drain time, throughput, per-queue drain, scaling response, peak tasks, p50/p95
```
Then show the dashboard's latency panel (Parser/Scorer p50 + p95 from the `RecruitFlow/ProcessingDuration` metric).
**Read out the numbers the script printed** — don't use the example figures from the speaking notes.

## Act 6 — Cost
Cost Explorer filtered by tag `Project=recruitflow` (allow ~24 h for data to appear; have a screenshot ready).

## Closing — rubric recap
See "Claims check" below before saying the security line.

---

## Rollback & Recovery Runbook

### Roll back a bad deployment
```bash
# Find the previous task definition revision
aws ecs describe-services --cluster $CLUSTER --services $PARSER_SERVICE \
  --query 'services[0].taskDefinition' --output text
# e.g. arn:aws:ecs:us-east-1:456197018722:task-definition/recruitflow-parser:2
# Roll back to revision N-1:
aws ecs update-service --cluster $CLUSTER --service $PARSER_SERVICE \
  --task-definition recruitflow-parser:<previous-revision> --force-new-deployment
```
The deployment circuit breaker (`compute/main.tf`) also auto-rolls back if new tasks fail health checks.

### Drain / purge queues
```bash
aws sqs purge-queue --queue-url $PARSE_QUEUE
aws sqs purge-queue --queue-url $SCORE_QUEUE
```

### Check DLQ depth
```bash
aws sqs get-queue-attributes --queue-url $PARSE_DLQ \
  --attribute-names ApproximateNumberOfMessages --output text
aws sqs get-queue-attributes --queue-url $SCORE_DLQ \
  --attribute-names ApproximateNumberOfMessages --output text
```

### Force scale to zero (emergency)
```bash
aws ecs update-service --cluster $CLUSTER --service $PARSER_SERVICE --desired-count 0
aws ecs update-service --cluster $CLUSTER --service $SCORER_SERVICE --desired-count 0
```

### Full reset
```bash
make cleanup   # scales to 0, empties buckets/tables/queues, resumes autoscaling
make seed      # re-seed the JD
```

---

## Claims check — what the speaking notes say vs. what is built

| Speaking-note claim | Reality in this repo | Suggested wording |
|---|---|---|
| Image sizes ~200 MB / ~50 MB | Both build on `python:3.11-slim`; Parser is larger (PyPDF2+python-docx+lxml), Scorer is smaller (boto3 only). Images are pushed to ECR — run `docker images \| grep recruitflow` and quote the real sizes. | Quote `docker images` output live; the point is *different dependency sets*. |
| Act 3: "Parser scaled to 2 tasks" with 50 resumes | Target is 50 msgs/task, and one task clears 50 PDFs in about a minute, so autoscaling stays at 1. | Say "50 = 1 task; 500 would want 10", or run `make load-test COUNT=500`, or temporarily `-var parser_scaling_target=10`. |
| Act 5: "scaling response ~15 s" | Wake-from-zero = 60 s alarm period + Fargate start (~30–60 s). Expect 1.5–3 min. | Quote what `load_test.py` prints. |
| Act 4: kill task, message returns after 300 s | `stop-task` sends SIGTERM; the Parser finishes its current resume before exiting, so the message usually completes instead of reappearing. The visibility-timeout path only matters on SIGKILL/crash. | "Two layers: graceful drain on SIGTERM, visibility timeout (300 s) if the task dies hard." |
| Act 4: DynamoDB throttle -> "auto-scaling kicks in" | Tables are **on-demand**; there is no capacity auto-scaling to configure. | "On-demand capacity absorbs bursts; boto3 retries with backoff; message isn't deleted until the write succeeds." |
| Act 6: Lambda "no local filesystem" | Lambda has `/tmp` (512 MB–10 GB). That claim won't survive a follow-up question. | "Lambda would also work and is cheaper at this scale; we chose Fargate for long-poll workers, container reuse and the course's container focus." |
| Closing: "Private subnets. VPC endpoints." | **Not implemented** — tasks run in public subnets (`assign_public_ip = true`), no VPC endpoints. | Say "private subnets + VPC endpoints is the documented production hardening; the demo uses public subnets with egress-only security groups." |
| Closing: "KMS encryption" | S3 buckets use SSE-**KMS** (AWS-managed key); DynamoDB encrypted at rest; SQS uses SSE-SQS (not KMS). | "Encryption at rest on S3, SQS and DynamoDB, KMS for S3." |
| Closing: "API spec" | There is no API (event-driven, no HTTP endpoints). | Drop it; docs = README, DEMO.md, PROJECT_CONTEXT.md, Terraform. |
| Opening: "250 resumes ~ $0.20" etc. | Estimates, not measured. | Present as estimates unless Cost Explorer shows otherwise. |

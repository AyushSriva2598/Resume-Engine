# RecruitFlow — Project Context

Single source of truth for what is *actually built*. Presentation steps: [DEMO.md](DEMO.md).

## Course & submission
- **IT317E — AWS DevOps**, end-semester project, 70 marks, deadline **13 Dec 2026**, solo (Dev Kumar Singh).
- Use case UC15 "Event-driven, scalable image-processing microservice", reframed as a **hiring-drive resume pipeline**.
- Demo: ~23 min + 7 min viva (Opening, Acts 1–6, Closing).

## Problem
Hiring drives bring 200–300 resumes; HR spends ~6 min on each (~25 h). RecruitFlow parses, scores and ranks them automatically.

## Architecture
```
S3 input ─(ObjectCreated)► SQS parse (+DLQ) ► Parser ─► S3 processed (parsed/<id>.json) ─► SQS score (+DLQ) ► Scorer ─► DynamoDB results
```
| | Parser | Scorer |
|---|---|---|
| Work | PDF/DOCX text → contact, skills (word-boundary match, ~90 skills), education, experience | skills vs JD → score, matched/missing, recommendation |
| Compute | Fargate 0.5 vCPU / 1 GB (CPU-heavy) | Fargate 0.25 vCPU / 0.5 GB (I/O-bound) |
| Scales on | backlog-per-task target 50 | backlog-per-task target 200 |
| ECS name | `parser-service` in cluster `recruitflow` | `scorer-service` |
| Image | `recruitflow/parser` (PyPDF2, python-docx, boto3) | `recruitflow/scorer` (boto3) |

Why microservices: independent scaling (CPU vs I/O), failure domains, deploys and queue backlogs.

### Reliability behaviour
- Visibility timeout 300 s, `maxReceiveCount` 3 → DLQ (14-day retention). Messages retained 4 days.
- Delete-after-success. On failure the services shorten visibility to 20 s (`RETRY_DELAY_SECONDS`) so a poison message
  reaches the DLQ in ~1 min instead of ~15.
- SIGTERM: finish the current message, then exit. S3 `TestEvent` ignored; S3 keys URL-decoded.
- Task failure → ECS replaces it; deploy failure → circuit breaker rolls back.

### Autoscaling (Application Auto Scaling, per service)
1. **Target tracking** on `backlog_per_task = (visible + in-flight) / max(running, 1)` (metric math), target 50 / 200, max 10 tasks.
2. **wake-from-zero** step policy: messages visible but none in flight → +1 task (alarm, 60 s period).
3. **drain-to-zero** step policy: empty (visible + in-flight = 0) for 3 min → 0 tasks.
Min capacity 0 → no idle compute cost. Pause with `scripts/scaling.sh pause` for crash test 2.

### Scoring & JD
`score = req_ratio × 70 + pref_ratio × 30` (weights come from the JD). ≥70 Strong, ≥40 Potential, else Weak Match.
JD item `jd_id="default"` in `recruitflow-job-descriptions`; cached ≤30 s in the Scorer. Results table GSI
`jd-score-index` (hash `jd_id`, range `score`) returns a ranked list: `make results`.

## AWS services
S3 · SQS · ECS Fargate · ECR (immutable tags, scan on push) · DynamoDB (on-demand) · CloudWatch (logs, Container Insights,
custom `RecruitFlow/ProcessingDuration{Service}` p50/p95, 8-panel dashboard, alarms) · IAM (per-service least privilege) · SNS (DLQ alarms, optional email) · Application Auto Scaling. Region `us-east-1`.

## Terraform (`terraform/`)
`network` (VPC, 2 public subnets/AZs, egress-only SG) · `storage` (S3 SSE-KMS, DynamoDB, ECR) · `queue` (SSE-SQS) ·
`compute` (cluster, task defs, IAM, services, autoscaling) · `monitoring`. Remote state: S3 + DynamoDB lock via
`make bootstrap` / `make init`. Validated and applied — 55 resources deployed to `us-east-1` (account 456197018722).
State stored in `recruitflow-tf-state-<account-id>` with DynamoDB locking (`recruitflow-tf-lock`).

## CI/CD (`.github/workflows/`)
Per service, path-filtered: flake8 → pytest → Trivy (pinned action, HIGH/CRITICAL, unfixed ignored) → build + push to ECR
tagged with the commit SHA (OIDC, no keys) → ECS rolling deploy (`wait-for-service-stability`). Rollback = previous task-definition revision.

## Security (accurate)
IAM roles only, no keys · Parser can't write results / Scorer can't read raw input · S3 public access blocked, SSE-KMS ·
DynamoDB + SQS encrypted at rest · containers run non-root · Trivy in CI · ECR immutable tags ·
S3 gateway + DynamoDB gateway VPC endpoints (free) keep bulk data traffic off the IGW.
**Not implemented:** private subnets + NAT gateway (demo uses public subnets); interface VPC endpoints omitted
(~$29/month exceeds the $10 budget in a public-subnet topology — they belong with private subnets).

## Rubric map (70)
Architecture 8 · AWS integration 12 · IaC 10 · CI/CD 10 · Security 8 · Monitoring 7 · Cost 3 · Documentation 5 · Demo/viva 7.
Teacher's 5 pointers: HA crash tests (Act 4) · load-test numbers (Act 5) · cost + alternatives (Act 6) · scalability factors (Act 3) · microservices/containers (Act 1).

## Deployment status
- [x] `terraform plan/apply` — 55 resources deployed; images pushed to ECR (`v1`); services verified running on Fargate.
- [x] JD seeded (`jd_id=default`); pipeline tested end-to-end (S3 upload → parse → score → DynamoDB results).
- [x] Autoscaling verified: wake-from-zero alarm triggers on first message; drain-to-zero scales back after 3 min idle.
- [ ] Record `docker images` sizes during demo — quote real numbers, not estimates.
- [ ] Optional hardening: private subnets + VPC endpoints; Phase 2 candidate gap report; Phase 3 SNS recruiter alerts.

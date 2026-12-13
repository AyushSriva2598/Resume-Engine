# RecruitFlow

Event-driven, microservices-based resume processing pipeline on AWS. Upload resumes to S3; a **Parser** extracts
structured data and a **Scorer** ranks candidates against a job description stored in DynamoDB.

```
S3 upload ──► SQS-Parse ──► Parser (ECS Fargate) ──► S3 processed + SQS-Score ──► Scorer (ECS Fargate) ──► DynamoDB
               └─► DLQ                                                              └─► DLQ
```

| Service | Job | Size | Scales on |
|---|---|---|---|
| **Parser** | PDF/DOCX → name, email, phone, skills, education, experience | 0.5 vCPU / 1 GB | backlog-per-task, target **50** |
| **Scorer** | skills vs JD → weighted score, gap analysis, recommendation | 0.25 vCPU / 0.5 GB | backlog-per-task, target **200** |

Both start at **0 tasks** and scale to zero when idle. Each has its own queue, DLQ (maxReceiveCount 3), IAM role, image and scaling policy.

## Scoring
```
score = (matched_required / total_required) × 70 + (matched_preferred / total_preferred) × 30
```
≥ 70 **Strong Match** · ≥ 40 **Potential Match** · else **Weak Match**. Each result also stores
`matched_/missing_ required/preferred` (the gap analysis). The JD (`required_skills[]`, `preferred_skills[]`, `weights{}`)
lives in DynamoDB and is re-read every ~30 s — swap it without redeploying.

## Quick start
```bash
make venv && source .venv/bin/activate
make generate                 # PDF/DOCX demo resumes from resume-sources/
make init                     # remote state (S3 + DynamoDB lock) + terraform init
make apply                    # infra          (services idle at 0 tasks)
make push TAG=v1              # build + push images (tag must match terraform image_tag, default v1)
make seed                     # default job description
source scripts/demo-env.sh    # export resource names
make upload && make results   # run the pipeline, see the ranked list
make load-test COUNT=50       # performance report
make cleanup                  # reset;  make destroy  to tear down
```
Full presentation walkthrough, commands and a claims check: **[DEMO.md](DEMO.md)**. Architecture/decisions: **[PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)**.

## Layout
```
services/parser|scorer   app.py (SQS long-poll, graceful SIGTERM) · lib/ · Dockerfile (non-root) · tests/
terraform/               network · storage · queue · compute · monitoring  (+ S3 remote state)
scripts/                 generate_resumes · seed_jd · upload_resumes · show_results · load_test · cleanup · scaling.sh · demo-env.sh
test-resumes/ (10) · bulk-resumes/ (50) · poison/ (corrupted PDF) · resume-sources/ (text originals)
.github/workflows/       parser-ci.yml · scorer-ci.yml  (lint → test → Trivy → ECR push by SHA → ECS rolling deploy)
```

## Tests
`make test` (parser 24, scorer 19 unit tests) · `make lint` (flake8).

# RecruitFlow

Event-driven, microservices-based resume processing pipeline on AWS. Upload resumes to S3; a **Parser** extracts
structured data and a **Scorer** ranks candidates against a job description stored in DynamoDB.

## Architecture

```mermaid
flowchart LR
    subgraph Input
        S3In["S3 Input Bucket<br/>(Resume Upload)"]
    end

    subgraph Parsing
        PQ["SQS Parse Queue"]
        PDLQ["Parse DLQ"]
        Parser["Parser Service<br/>(ECS Fargate)<br/>0.5 vCPU / 1 GB"]
    end

    subgraph Scoring
        S3P["S3 Processed Bucket<br/>(parsed JSON)"]
        SQ["SQS Score Queue"]
        SDLQ["Score DLQ"]
        Scorer["Scorer Service<br/>(ECS Fargate)<br/>0.25 vCPU / 0.5 GB"]
    end

    subgraph Storage
        DDB["DynamoDB Results<br/>(GSI: jd-score-index)"]
        JD["DynamoDB Job Descriptions"]
    end

    subgraph Observability
        CW["CloudWatch<br/>Dashboard + Alarms"]
        SNS["SNS Alerts"]
    end

    subgraph Autoscaling
        AS["Application Auto Scaling<br/>wake-from-zero / drain-to-zero<br/>backlog-per-task metric math"]
    end

    S3In -- "S3 Event Notification" --> PQ
    PQ --> Parser
    PQ -. "maxReceiveCount 3" .-> PDLQ
    Parser --> S3P
    Parser --> SQ
    SQ --> Scorer
    SQ -. "maxReceiveCount 3" .-> SDLQ
    Scorer --> DDB
    Scorer -. "reads JD (cached 30s)" .-> JD

    CW -. "DLQ alarms" .-> SNS
    AS -. "scales" .-> Parser
    AS -. "scales" .-> Scorer
    PQ -. "metrics" .-> AS
    SQ -. "metrics" .-> AS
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

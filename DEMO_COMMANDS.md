# RecruitFlow Demo — Command Cheat Sheet

> 13 Dec 2026 | Dev Kumar Singh | IT317E AWS DevOps

**Before starting:** Open these side by side:
- Terminal (in `~/Projects/resume-engine (1)/resume-engine`)
- AWS Console: CloudWatch Dashboard (`recruitflow-dashboard`)
- AWS Console: DynamoDB → `recruitflow-results` → Explore table items

---

## Pre-Demo Setup (run once, 2 min before demo)

```bash
cd ~/Projects/resume-engine\ \(1\)/resume-engine
make cleanup        # wipe S3, DynamoDB, SQS — clean slate
make seed           # seed default JD into DynamoDB
```

Verify everything is at zero:
```bash
make status
```

---

## Act 1 — Architecture & Microservices (~3 min)

**What you're proving:** Two independent microservices with different resource profiles.

```bash
# Show different image sizes (Parser ~200MB vs Scorer ~50MB)
docker images | grep recruitflow

# Show Terraform resource count
cd terraform && terraform state list | wc -l && cd ..
```

**Console:** Show ECS → Cluster `recruitflow` → 2 services, 2 task defs.
**Console:** Show SQS → 4 queues (parse, score, parse-dlq, score-dlq).

**Say:** "Parser is CPU-heavy (0.5 vCPU, 1GB) for PDF/DOCX extraction. Scorer is I/O-bound (0.25 vCPU, 0.5GB) for skill matching. They scale independently — Parser at 50 msg/task, Scorer at 200 msg/task."

---

## Act 2 — Live Pipeline Run (~5 min)

**What you're proving:** End-to-end event-driven pipeline works.

```bash
# Upload 10 resumes
aws s3 cp ./test-resumes/ s3://recruitflow-input-456197018722/ --recursive
```

**Dashboard:** Watch these panels change:
1. SQS Parse Queue: 0 → 10
2. Running Tasks: Parser goes 0 → 1 (wake-from-zero)
3. SQS Score Queue fills as parser outputs results
4. Running Tasks: Scorer goes 0 → 1
5. Both queues drain to 0

**Wait ~3-4 min, then:**
```bash
make results
```

**Console:** DynamoDB → Explore table items → Query `jd-score-index`, partition key `default`, sort descending.

**Say:** "10 resumes uploaded, S3 fired notifications to SQS, parser extracted text, scorer matched skills against the JD. DynamoDB's GSI sorts by score — no client-side sorting. Three tiers: Strong Match above 70, Potential above 40, Weak below."

---

## Act 3 — Scalability (~3 min)

**What you're proving:** More resumes = more tasks (autoscaling).

```bash
# Upload 50 bulk resumes
aws s3 cp ./bulk-resumes/ s3://recruitflow-input-456197018722/ --recursive
```

**Dashboard:** Watch Running Tasks — parser scales to 2-3 tasks (not just 1 like Act 2).

```bash
# After queues drain
make results
```

**Say:** "With 10 resumes we got 1 task. With 50, the backlog-per-task formula scales to 2-3. The formula: (visible + inflight) / running. With 10,000 resumes, it asks for 200 workers — we cap at max_tasks=10 for cost, but that's one variable. SQS handles millions of messages/sec. The pipeline scales linearly."

---

## Act 4 — Fault Tolerance (3 crash tests) (~5 min)

**Run cleanup first:**
```bash
make cleanup
make seed
```

### Crash Test 1: Kill a task mid-processing

```bash
# Automated script — uploads 50, waits for parser, kills it, pauses for you
python3 scripts/crash_test.py
```

The script will:
1. Upload 50 resumes
2. Wait for the parser task to start
3. Let it work for 5 seconds, then **kill the task**
4. **PAUSE** — check the dashboard and SQS console now

**What you'll see:** Parser is so fast it processes all 50 before the kill. But the score queue has ~249 messages sitting safely in SQS. The parser died, but no data was lost.

**Console:** SQS → score-queue shows ~249 messages available. Parse queue = 0 (parser finished). DLQs = 0 (no failures).

**Press Enter** in the script → scorer wakes up, processes everything → all 50 results in DynamoDB.

**Say:** "The parser processed all 50 resumes in under 5 seconds and I killed the task. But all the score messages are safely in SQS — 249 messages waiting. SQS is the durability layer. Compute can die, data survives. Watch the scorer wake up and finish the job. Zero data loss."

### Crash Test 2: Kill ALL workers

```bash
make cleanup
make seed

# Scale both to 0
aws ecs update-service --cluster recruitflow --service parser-service --desired-count 0
aws ecs update-service --cluster recruitflow --service scorer-service --desired-count 0

# Upload while nobody is processing
aws s3 cp ./test-resumes/ s3://recruitflow-input-456197018722/ --recursive
```

**Console:** SQS → `recruitflow-parse-queue` → Messages Available = 10. Messages are safe.

**Say:** "Total compute loss. But SQS retains messages for 4 days. No data lost."

```bash
# Bring workers back
aws ecs update-service --cluster recruitflow --service parser-service --desired-count 1
aws ecs update-service --cluster recruitflow --service scorer-service --desired-count 1
```

**Wait ~3-4 min, verify:**
```bash
aws dynamodb scan --table-name recruitflow-results --select COUNT
# Should show 10
```

**Reset autoscaling after:**
```bash
aws ecs update-service --cluster recruitflow --service parser-service --desired-count 0
aws ecs update-service --cluster recruitflow --service scorer-service --desired-count 0
```

### Crash Test 3: Poison message

```bash
echo "CORRUPTED FILE NOT A REAL PDF" > /tmp/poison.pdf
aws s3 cp /tmp/poison.pdf s3://recruitflow-input-456197018722/poison_test.pdf
```

**Wait ~3 min (3 retries), then check DLQ:**
```bash
aws sqs get-queue-attributes \
  --queue-url https://sqs.us-east-1.amazonaws.com/456197018722/recruitflow-parse-dlq \
  --attribute-names ApproximateNumberOfMessages
# Should show 1
```

**Say:** "Parser tried 3 times, failed each time. SQS moved it to the Dead Letter Queue. The other 9 good resumes processed normally. One bad file doesn't block the pipeline."

---

## Act 5 — Performance (~5 min)

**What you're proving:** Measured numbers, not estimates.

```bash
make cleanup
make seed
make load-test COUNT=50
```

**This takes ~5-8 min.** It prints a live table, then a final report with:
- Throughput (resumes/min)
- Queue drain times
- Scaling response time
- Peak task count
- P50/P95 latency

**Screenshot the final report.**

**Say:** "These are real measured numbers from CloudWatch and the pipeline. At 50 resumes we get X resumes/min throughput with Y-second P95 latency. The architecture scales linearly — 10x the resumes means 10x the workers."

---

## Act 6 — IaC & CI/CD (~3 min)

**What you're proving:** Everything is code, nothing is manual.

```bash
# Show module structure
ls terraform/modules/

# Show resource count
cd terraform && terraform state list | wc -l && cd ..

# Show CI/CD workflows
ls .github/workflows/

# Show remote state
cat terraform/backend.tf
```

**Console:** GitHub → Actions tab → show green CI run.

**Key points to say:**
- "7 Terraform modules, 55+ resources, zero manual clicks"
- "CI/CD: lint → test → Trivy CVE scan → build → deploy → smoke test → auto rollback"
- "OIDC — no AWS keys in GitHub, temporary credentials only"
- "Reusable workflow pattern — parser and scorer share the same pipeline"

---

## Closing

**Say:** "RecruitFlow is fully event-driven, scales to zero when idle, handles failures gracefully, and everything is infrastructure-as-code with automated CI/CD. Any questions?"

---

## Quick Reference

| Resource | Value |
|----------|-------|
| AWS Account | 456197018722 |
| Region | us-east-1 |
| ECS Cluster | recruitflow |
| Input Bucket | recruitflow-input-456197018722 |
| Processed Bucket | recruitflow-processed-456197018722 |
| Results Table | recruitflow-results |
| Parse Queue | recruitflow-parse-queue |
| Score Queue | recruitflow-score-queue |
| Dashboard | recruitflow-dashboard |
| GitHub Repo | AyushSriva2598/Resume-Engine |

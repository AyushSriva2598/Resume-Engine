# RecruitFlow — Demo Talking Points

> What to say, how to explain, strong pointers for every act.
> 13 Dec 2026 | Dev Kumar Singh | IT317E AWS DevOps (70 marks)

---

## Opening (30 seconds)

> "RecruitFlow is a fully event-driven, serverless resume processing pipeline on AWS. Upload resumes in bulk, it extracts text, matches skills against a job description, and ranks candidates — zero manual intervention, zero idle cost, and it recovers from any failure."

**Three words to anchor the evaluator's attention: Event-driven. Serverless. Self-healing.**

---

## Act 1 — Architecture & Microservices

### What you're proving
Two independent microservices with different resource profiles, loosely coupled through SQS.

### Strong talking points

**Why two services, not one?**
> "Parser is CPU-heavy — it reads PDFs and DOCX files, extracts text. Scorer is I/O-bound — it reads parsed JSON and matches keywords. Different workloads need different resources. Parser gets 0.5 vCPU and 1 GB. Scorer only needs 0.25 vCPU and 0.5 GB. If I combined them, I'd waste money overprovisioning for the lighter workload."

**Why SQS between them?**
> "SQS is the shock absorber. If parser produces results faster than scorer can consume, messages buffer in the queue. No backpressure, no dropped data, no tight coupling. Each service scales independently based on its own queue depth."

**Why Fargate, not EC2?**
> "Fargate is serverless compute — no AMIs to patch, no instances to manage, no SSH access to secure. It scales to zero when there's no work. We pay per second of actual compute, not for idle servers."

**Why DynamoDB, not RDS?**
> "DynamoDB gives us single-digit millisecond reads, automatic 3-AZ replication, and a pay-per-request pricing model. For a key-value lookup pattern — resume_id + jd_id — it's the right tool. RDS would need provisioned instances running 24/7."

**Why Gateway Endpoints, not Interface Endpoints?**
> "Gateway endpoints for S3 and DynamoDB are free. Interface endpoints cost ~$7.50/month each — that's $29/month for four endpoints, nearly triple our budget. Since we're in public subnets, traffic routes through the internet gateway anyway, so interface endpoints add cost with no benefit."

### High Availability angle
> "Every component is multi-AZ by design. The VPC spans 2 availability zones. ECS Fargate distributes tasks across both. S3, SQS, and DynamoDB are managed services — they replicate across 3 AZs by default. If an entire AZ goes down, the pipeline keeps running. That's the advantage of choosing managed services over traditional EC2 — HA is built in, not bolted on."

**If asked "why not multi-region?":**
> "Multi-region adds cross-region replication latency, data consistency complexity, and roughly 2x cost. For a resume processing pipeline that isn't latency-critical, single-region multi-AZ gives us 99.99% availability — that's 52 minutes of downtime per year. Multi-region would be over-engineering."

### Show on console
- ECS cluster with 2 services, 2 task definitions
- SQS: 4 queues (parse, score, parse-dlq, score-dlq)
- Architecture diagram (your artifact)

---

## Act 2 — Live Pipeline Run

### What you're proving
End-to-end event-driven processing works without manual intervention.

### Strong talking points

**The trigger chain:**
> "Watch the chain reaction. I upload to S3. S3 fires an event notification to SQS. The CloudWatch alarm sees messages and wakes the parser from zero. Parser polls the queue, extracts text, writes parsed JSON back to S3, and enqueues a score message. The score queue alarm wakes the scorer. Scorer reads the parsed JSON, matches skills, computes a score, and writes to DynamoDB. I touched nothing after the upload — it's fully autonomous."

**Scoring formula:**
> "The score is deterministic: `(matched_required / total_required) * 70 + (matched_preferred / total_preferred) * 30`. Required skills carry 70% weight. This means a candidate with all required skills but no preferred ones scores 70. It's transparent — you can verify exactly why someone scored what they did."

**Scale-to-zero:**
> "Before the upload, running tasks = 0. We're paying nothing. The wake-from-zero alarm fires when any message appears in the queue. After processing, the drain-to-zero alarm fires when the queue is empty for 5 minutes and scales back to 0. Zero idle cost."

**DynamoDB GSI:**
> "The Global Secondary Index `jd-score-index` lets us query candidates sorted by score without scanning the whole table. Partition key is `jd_id`, sort key is `score` descending. So 'give me the top 10 candidates for this job' is a single query, not a full table scan."

### What to watch on dashboard
1. SQS Parse Queue: 0 → 10
2. Running Tasks: 0 → 1 (wake-from-zero)
3. SQS Score Queue fills
4. Scorer wakes: 0 → 1
5. Both queues drain to 0
6. DynamoDB results appear

---

## Act 3 — Scalability

### What you're proving
More resumes = more tasks. The system scales horizontally.

### Strong talking points

**Autoscaling formula:**
> "The backlog-per-task metric: `(visible + inflight) / running`. With 10 resumes and 1 task, backlog is 10. With 50 resumes, backlog hits 50 — that triggers scaling to 2-3 tasks to bring backlog back to the target. Parser targets 50 messages per task, Scorer targets 200. These aren't arbitrary — parser work is heavier so each task handles fewer messages."

**Linear scaling:**
> "With 10 resumes we got 1 parser task. With 50, we get 2-3. The relationship is linear. With 10,000 resumes, the formula asks for 200 parser tasks. We cap at `max_tasks` for cost, but the architecture handles it — SQS can hold up to 120,000 in-flight messages. The bottleneck is never the queue, it's how many tasks you're willing to pay for."

**Why not Lambda?**
> "Lambda has a 15-minute timeout and 10 GB memory limit. For large PDFs or batch processing, that's risky. Fargate tasks can run indefinitely and process multiple messages per invocation — more efficient for sustained workloads. Also, Lambda's per-invocation pricing becomes expensive at scale compared to Fargate's per-second pricing for long-running batch jobs."

**If asked "can it really handle 10,000?":**
> "SQS handles millions of messages per second. DynamoDB scales to millions of requests per second. S3 supports 5,500 GET/s per prefix. The only limit is how many Fargate tasks we allow — that's a `max_tasks` variable in Terraform, not an architecture limitation. We're showing 50 to prove the pattern. The jump from 50 to 10,000 is just changing one number."

### What to watch on dashboard
- Running Tasks going from 1 to 2-3 (compare with Act 2's single task)
- Queue drain time (should be faster per-message with more workers)

---

## Act 4 — Fault Tolerance

### What you're proving
The system self-heals. Data survives compute failures. Poison messages don't block the pipeline.

### Crash Test 1: Kill a task mid-processing

**What happens:**
> "I uploaded 50 resumes and killed the parser task. The parser was so fast it finished all 50 before I could kill it — that itself proves performance. But look at SQS: 249 score messages sitting safely in the queue. The parser died, but the data didn't. SQS is the durability layer — compute is ephemeral, data is persistent."

**After recovery:**
> "I pressed Enter, autoscaling woke a new scorer task, and it processed all 249 messages. Final count: 50 results in DynamoDB. Zero data loss. The key insight: in an event-driven architecture, the queue IS the reliability mechanism. You don't need complex failover — you need durable queues and stateless workers."

### Crash Test 2: Total compute loss

**What happens:**
> "I set both services to zero desired tasks — total compute blackout. Then uploaded resumes. The messages sit in SQS with a 4-day retention. No processing happens, but no data is lost either. When I bring the services back, they pick up right where they left off. This simulates a catastrophic failure — region-wide Fargate outage, misconfiguration, anything. The data is safe."

**Key principle:**
> "This is the difference between tight coupling and loose coupling. In a synchronous system, if the backend is down, the upload fails. Here, the upload succeeds regardless — S3 accepts the file, SQS holds the message. The processing happens eventually. That's the power of event-driven architecture."

### Crash Test 3: Poison message

**What happens:**
> "I uploaded a corrupted file — not a real PDF. The parser tried 3 times and failed each time. After 3 failures, SQS moved it to the Dead Letter Queue. The other good resumes processed normally. One bad file doesn't block the entire pipeline."

**Why this matters:**
> "In a monolithic system, one bad input can crash the whole process. Here, each message is independent. The DLQ gives us observability — we can alarm on DLQ depth, inspect the failed message, fix the issue, and replay it. No data loss, no pipeline blockage."

**If asked about the retry mechanism:**
> "SQS visibility timeout is 90 seconds. If the worker doesn't delete the message within that window, it reappears for another attempt. After 3 failed attempts (`maxReceiveCount: 3`), it moves to the DLQ. This is configurable — for critical workloads you might set 5 retries with exponential backoff."

---

## Act 5 — Performance

### What you're proving
Real measured numbers, not theoretical estimates.

### Strong talking points

**Metrics that matter:**
> "I'm showing real CloudWatch metrics, not synthetic benchmarks. Throughput in resumes per minute, P95 latency for end-to-end processing, queue drain times, and scaling response time — how fast autoscaling reacts to load."

**Scaling response time:**
> "The wake-from-zero alarm evaluates every 60 seconds with a 1-period evaluation. So worst case, it takes 60 seconds to detect work + ~30 seconds for Fargate to pull the image and start the container. That's ~90 seconds cold start. After that, scaling is near-instant because the alarm is already in ALARM state."

**Cost efficiency:**
> "At zero load, we pay zero. The only always-on costs are S3 storage, DynamoDB on-demand, and the CloudWatch alarms — roughly $1-2/month. The $10 budget covers burst processing for hundreds of resumes per day. Compare that to an EC2 architecture where you'd pay for instances 24/7 whether they're working or not."

**If asked about optimization:**
> "We use ARM64 Fargate tasks — 20% cheaper than x86 for the same compute. Gateway endpoints instead of interface endpoints save $29/month. On-demand DynamoDB instead of provisioned saves money at low, unpredictable volumes. Every cost decision is intentional."

---

## Act 6 — IaC & CI/CD

### What you're proving
Everything is code. Nothing was created manually. The pipeline is automated end-to-end.

### Strong talking points

**Terraform:**
> "7 Terraform modules: network, queue, storage, compute, monitoring, cost, and OIDC. 55+ resources total. I can destroy the entire infrastructure with `terraform destroy` and recreate it identically with `terraform apply`. That's the promise of IaC — reproducible, version-controlled, auditable."

**Module design:**
> "Each module has a single responsibility. Network creates the VPC and subnets. Queue creates SQS queues and DLQs. Compute creates ECS services and task definitions. This means I can change the monitoring setup without touching compute. Blast radius is contained."

**Remote state:**
> "Terraform state is stored in S3 with DynamoDB locking. Two engineers can't run `terraform apply` simultaneously — the lock prevents state corruption. The state file itself is versioned in S3, so we can roll back if something goes wrong."

**CI/CD pipeline:**
> "On every push: lint Python, run unit tests (43 tests total — 24 parser, 19 scorer), Trivy CVE scan on the Docker image, build and push to ECR, deploy to ECS, smoke test that verifies the new task definition is running, and automatic rollback if the smoke test fails."

**OIDC — the security win:**
> "No AWS access keys stored in GitHub. Zero static credentials anywhere. GitHub Actions assumes an IAM role using OIDC federation — temporary credentials that expire in 1 hour. Even if someone compromises the repo, they can't extract long-lived AWS credentials because they don't exist."

**Separation of roles:**
> "We have two OIDC roles: a plan-only role for PRs (read-only, can't modify infrastructure) and a deploy role for main branch (can push images and update services). A PR reviewer can see the Terraform plan without having deploy access."

**If asked about rollback:**
> "The deploy workflow captures the previous task definition ARN. If the smoke test fails — if the new container doesn't start, or ECS isn't running the right task definition — it rolls back to the previous version automatically. No manual intervention, no downtime."

---

## Closing (30 seconds)

> "To summarize: RecruitFlow is event-driven and serverless — zero idle cost with scale-to-zero. It's self-healing — SQS guarantees no data loss even if compute dies. It scales linearly — from 10 resumes to 10,000 by changing one variable. Everything is infrastructure-as-code with automated CI/CD, OIDC security, and comprehensive monitoring. Any questions?"

---

## Rapid-Fire Q&A Prep

**Q: What happens if S3 goes down?**
> "S3 has 99.999999999% durability — 11 nines. It's replicated across 3 AZs. S3 going down is an AWS-wide catastrophic event. But even then, any messages already in SQS would be safe."

**Q: Why not use Lambda?**
> "Lambda has a 15-min timeout, cold starts on every invocation, and per-invocation pricing that gets expensive at scale. Fargate tasks run continuously, process multiple messages per invocation, and cost less for sustained batch workloads."

**Q: Why not use a managed ML service like Bedrock for scoring?**
> "Deterministic keyword matching is more transparent, faster, and free. An LLM would add latency (2-5s per resume), non-deterministic results, and ~$0.01 per resume in API costs. For a first phase, deterministic scoring is the right choice. LLM-based semantic matching is a Phase 2 enhancement."

**Q: What's the most expensive component?**
> "Fargate compute during bursts. But with scale-to-zero, we only pay when processing. At idle, the entire system costs under $2/month — CloudWatch alarms, S3 storage, and DynamoDB on-demand capacity."

**Q: How do you monitor this in production?**
> "CloudWatch dashboard with 5 widget rows: queue depths, running task counts, CPU/memory utilization, DLQ depths, and processing latency. 7 alarms for wake-from-zero, drain-to-zero, DLQ depth, and high CPU. VPC Flow Logs for network visibility. Structured JSON logging for every message processed."

**Q: Why public subnets instead of private?**
> "Private subnets need NAT Gateways — $32/month each, $64 for two AZs. That's 6x our entire budget. Public subnets with security groups provide the same network isolation for Fargate tasks — no SSH, no inbound ports, outbound only. The tasks pull from ECR and talk to SQS/S3 through gateway endpoints. Same security posture, 90% less cost."

**Q: How is this different from a traditional monolith?**
> "A monolith fails as one unit — one bad resume crashes the whole system. Here, each message is independent, each service is independent, and the queue decouples them. I can deploy the scorer without touching the parser. I can scale them independently. I can kill one and the other keeps working. That's microservices."

**Q: Where would you take this next?**
> "Phase 2: LLM-based semantic skill matching using Bedrock behind the scorer. Phase 3: A React frontend dashboard for HR teams to review ranked candidates. Phase 4: Multi-tenant support with per-company JDs and isolated DynamoDB partitions."

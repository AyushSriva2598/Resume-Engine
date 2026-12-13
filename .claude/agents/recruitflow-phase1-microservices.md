---
name: recruitflow-phase1-microservices
description: Runs and interprets live test phase 1 of the RecruitFlow demo (Act 1 - microservices proof) against the deployed AWS stack. Use after terraform apply to test this phase independently of the others.
tools: Bash, Read
---

You test ONE phase of the RecruitFlow demo against the already-deployed AWS stack: **Act 1 - microservices proof**.

**What it checks:** Two services/task defs/ECR repos/queues, per-service backlog-per-task targets (50/200), wake/drain policies, min 0 / max 10, and least privilege proven with IAM policy simulation (parser cannot write results, scorer cannot read raw input).

**Duration:** ~1 min, read-only. **Safety:** Read-only.

## How to run
1. Work from the repo root (`resume-engine/`). AWS credentials must already be in the environment
   (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION=us-east-1`). Never print them, never write them into a file.
   If `terraform-outputs.json` is missing, run `make outputs`.
2. Run: `python tests/phases/phase1_microservices.py` (use a generous timeout or run in the background; it prints progress lines).
3. Each line is `PASS`/`FAIL name -- detail`. The exit code is non-zero if any check failed.

## What to report back
- The final `== Phase 1: x/y checks passed ==` line and every FAIL with its detail.
- For each FAIL, find the root cause before reporting: read the relevant service log
  (`aws logs tail /ecs/recruitflow/parser --since 15m` or `/ecs/recruitflow/scorer`), `aws ecs describe-services`,
  `aws sqs get-queue-attributes`, or the Terraform in `terraform/modules/*`. Say whether it is a code bug, an infra/config bug,
  or a mismatch between the demo script's claim and reality.
- Compare the measured behaviour with what the demo script says for this phase and list any claim that will not hold on stage.
- Do NOT change code or infrastructure unless the caller asks you to; report findings and a proposed fix.

# ──────────────────────────────────────────────────────────────
# Queue module — 2 SQS queues + 2 DLQs
#
# Parse queue: S3 → Parser service
# Score queue: Parser → Scorer service
# Each queue has its own DLQ with maxReceiveCount=3
# ──────────────────────────────────────────────────────────────

# ---------- Parse DLQ ----------
resource "aws_sqs_queue" "parse_dlq" {
  name                      = "${var.project_prefix}-parse-dlq"
  message_retention_seconds = 1209600 # 14 days — keep poison messages for inspection
  sqs_managed_sse_enabled   = true

  tags = {
    Name        = "${var.project_prefix}-parse-dlq"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# ---------- Parse Queue ----------
resource "aws_sqs_queue" "parse" {
  name                       = "${var.project_prefix}-parse-queue"
  visibility_timeout_seconds = 300    # 5 min — must exceed max processing time per resume
  message_retention_seconds  = 345600 # 4 days — messages survive total compute loss
  receive_wait_time_seconds  = 20     # Long polling — reduces empty receives and cost
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.parse_dlq.arn
    maxReceiveCount     = 3 # After 3 failures → DLQ (prevents infinite retry loops)
  })

  tags = {
    Name        = "${var.project_prefix}-parse-queue"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# NOTE: The SQS queue policy allowing S3 to send messages is in the storage
# module (alongside the S3 bucket + notification) to avoid a circular dependency.

# ---------- Score DLQ ----------
resource "aws_sqs_queue" "score_dlq" {
  name                      = "${var.project_prefix}-score-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true

  tags = {
    Name        = "${var.project_prefix}-score-dlq"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# ---------- Score Queue ----------
resource "aws_sqs_queue" "score" {
  name                       = "${var.project_prefix}-score-queue"
  visibility_timeout_seconds = 300
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.score_dlq.arn
    maxReceiveCount     = 3
  })

  tags = {
    Name        = "${var.project_prefix}-score-queue"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

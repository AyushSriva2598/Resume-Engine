# ──────────────────────────────────────────────────────────────
# Storage module — S3, DynamoDB, ECR
# ──────────────────────────────────────────────────────────────

data "aws_caller_identity" "current" {}

# ---------- S3: Input bucket ----------
resource "aws_s3_bucket" "input" {
  bucket        = "${var.project_prefix}-input-${data.aws_caller_identity.current.account_id}"
  force_destroy = var.force_destroy

  tags = {
    Name        = "${var.project_prefix}-input"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# Block public access — resumes are sensitive
resource "aws_s3_bucket_public_access_block" "input" {
  bucket = aws_s3_bucket.input.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Encryption at rest with KMS (AWS-managed key aws/s3 — no extra IAM needed)
resource "aws_s3_bucket_server_side_encryption_configuration" "input" {
  bucket = aws_s3_bucket.input.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_versioning" "input" {
  bucket = aws_s3_bucket.input.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_lifecycle_configuration" "input" {
  bucket = aws_s3_bucket.input.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.input]
}

# Allow S3 to send messages to the parse queue
resource "aws_sqs_queue_policy" "parse_s3_policy" {
  queue_url = var.parse_queue_url

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowS3SendMessage"
      Effect    = "Allow"
      Principal = { Service = "s3.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = var.parse_queue_arn
      Condition = {
        ArnEquals = { "aws:SourceArn" = aws_s3_bucket.input.arn }
      }
    }]
  })
}

# S3 event → SQS parse queue (fires on every new object)
resource "aws_s3_bucket_notification" "input_to_parse" {
  bucket = aws_s3_bucket.input.id

  queue {
    queue_arn = var.parse_queue_arn
    events    = ["s3:ObjectCreated:*"]
  }

  # The queue policy must exist before S3 can send to it
  depends_on = [aws_sqs_queue_policy.parse_s3_policy]
}

# ---------- S3: Processed bucket ----------
resource "aws_s3_bucket" "processed" {
  bucket        = "${var.project_prefix}-processed-${data.aws_caller_identity.current.account_id}"
  force_destroy = var.force_destroy

  tags = {
    Name        = "${var.project_prefix}-processed"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

resource "aws_s3_bucket_public_access_block" "processed" {
  bucket = aws_s3_bucket.processed.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Encryption at rest with KMS (AWS-managed key aws/s3 — no extra IAM needed)
resource "aws_s3_bucket_server_side_encryption_configuration" "processed" {
  bucket = aws_s3_bucket.processed.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_versioning" "processed" {
  bucket = aws_s3_bucket.processed.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_lifecycle_configuration" "processed" {
  bucket = aws_s3_bucket.processed.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.processed]
}

# ---------- DynamoDB: Job Descriptions ----------
resource "aws_dynamodb_table" "job_descriptions" {
  name         = "${var.project_prefix}-job-descriptions"
  billing_mode = "PAY_PER_REQUEST" # On-demand — no capacity planning for a demo
  hash_key     = "jd_id"

  attribute {
    name = "jd_id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true #tfsec:ignore:aws-dynamodb-enable-at-rest-encryption uses AWS-managed CMK; customer CMK adds cost with no benefit for a demo
  }

  tags = {
    Name        = "${var.project_prefix}-job-descriptions"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# ---------- DynamoDB: Results ----------
resource "aws_dynamodb_table" "results" {
  name         = "${var.project_prefix}-results"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "resume_id"
  range_key    = "jd_id"

  attribute {
    name = "resume_id"
    type = "S"
  }

  attribute {
    name = "jd_id"
    type = "S"
  }

  attribute {
    name = "score"
    type = "N"
  }

  # Ranked list: query jd_id = <job>, ScanIndexForward = false -> best score first
  global_secondary_index {
    name            = "jd-score-index"
    hash_key        = "jd_id"
    range_key       = "score"
    projection_type = "ALL"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true #tfsec:ignore:aws-dynamodb-enable-at-rest-encryption uses AWS-managed CMK
  }

  tags = {
    Name        = "${var.project_prefix}-results"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# ---------- ECR Repositories ----------
resource "aws_ecr_repository" "parser" {
  name                 = "${var.project_prefix}/parser"
  image_tag_mutability = "IMMUTABLE" # SHA-tagged images — no :latest overwrites
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true # Basic vulnerability scanning on every push
  }

  tags = {
    Project     = var.project_prefix
    Environment = var.environment
  }
}

resource "aws_ecr_repository" "scorer" {
  name                 = "${var.project_prefix}/scorer"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# Lifecycle policy — keep only the last 10 images to avoid storage costs
resource "aws_ecr_lifecycle_policy" "parser" {
  repository = aws_ecr_repository.parser.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep only last 10 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}

resource "aws_ecr_lifecycle_policy" "scorer" {
  repository = aws_ecr_repository.scorer.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep only last 10 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}

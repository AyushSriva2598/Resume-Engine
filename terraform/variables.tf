variable "project_prefix" {
  description = "Prefix for all AWS resource names — change this to rename the whole stack"
  type        = string
  default     = "recruitflow"
}

variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment tag (dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "image_tag" {
  description = "Image tag the first task definitions point at (ECR tags are immutable). CI/CD deploys SHA tags after that."
  type        = string
  default     = "v1"
}

variable "alert_email" {
  description = "E-mail subscribed to the alerts SNS topic. REQUIRED for alarms to notify anyone - set in terraform.tfvars."
  type        = string
  default     = ""
}

variable "budget_limit" {
  description = "Monthly AWS budget limit in USD"
  type        = string
  default     = "10"
}

variable "force_destroy" {
  description = "Allow terraform destroy to delete non-empty S3 buckets. Set false for production."
  type        = bool
  default     = true
}

variable "github_org" {
  description = "GitHub organization or username for OIDC CI/CD role"
  type        = string
  default     = "AyushSriva2598"
}

variable "github_repo" {
  description = "GitHub repository name for OIDC CI/CD role"
  type        = string
  default     = "Resume-Engine"
}

# ---------- Parser (CPU-heavy) ----------

variable "parser_cpu" {
  description = "Parser task vCPU units (256 = 0.25, 512 = 0.5, 1024 = 1)"
  type        = number
  default     = 512 # 0.5 vCPU — CPU-heavy PDF/DOCX parsing
}

variable "parser_memory" {
  description = "Parser task memory in MiB"
  type        = number
  default     = 1024 # 1 GB — holds PyPDF2 + python-docx in memory
}

variable "parser_min_tasks" {
  description = "Minimum Parser tasks (0 = scale to zero when idle)"
  type        = number
  default     = 0
}

variable "parser_max_tasks" {
  description = "Maximum Parser tasks"
  type        = number
  default     = 10
}

variable "parser_scaling_target" {
  description = "Target backlog (messages) per Parser task before scaling out"
  type        = number
  default     = 50 # CPU-heavy → needs more workers sooner
}

# ---------- Scorer (I/O-bound) ----------

variable "scorer_cpu" {
  description = "Scorer task vCPU units"
  type        = number
  default     = 256 # 0.25 vCPU — lightweight I/O-bound scoring
}

variable "scorer_memory" {
  description = "Scorer task memory in MiB"
  type        = number
  default     = 512 # 0.5 GB — only boto3
}

variable "scorer_min_tasks" {
  description = "Minimum Scorer tasks (0 = scale to zero when idle)"
  type        = number
  default     = 0
}

variable "scorer_max_tasks" {
  description = "Maximum Scorer tasks"
  type        = number
  default     = 10
}

variable "scorer_scaling_target" {
  description = "Target backlog (messages) per Scorer task before scaling out"
  type        = number
  default     = 200 # I/O-bound → one worker handles more
}

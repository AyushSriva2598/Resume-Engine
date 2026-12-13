variable "project_prefix" {
  type = string
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

# --- Network ---
variable "subnet_ids" {
  type = list(string)
}

variable "security_group_id" {
  type = string
}

# --- Storage ---
variable "input_bucket_arn" {
  type = string
}

variable "processed_bucket_name" {
  type = string
}

variable "processed_bucket_arn" {
  type = string
}

variable "jd_table_name" {
  type = string
}

variable "jd_table_arn" {
  type = string
}

variable "results_table_name" {
  type = string
}

variable "results_table_arn" {
  type = string
}

# --- ECR ---
variable "parser_ecr_url" {
  type = string
}

variable "scorer_ecr_url" {
  type = string
}

# --- Queues ---
variable "parse_queue_url" {
  type = string
}

variable "parse_queue_arn" {
  type = string
}

variable "parse_queue_name" {
  type = string
}

variable "score_queue_url" {
  type = string
}

variable "score_queue_arn" {
  type = string
}

variable "score_queue_name" {
  type = string
}

# --- Parser sizing ---
variable "parser_cpu" {
  type    = number
  default = 512 # 0.5 vCPU
}

variable "parser_memory" {
  type    = number
  default = 1024 # 1 GB
}

variable "parser_min_tasks" {
  type    = number
  default = 0 # scale to zero when idle
}

variable "parser_max_tasks" {
  type    = number
  default = 10
}

variable "parser_scaling_target" {
  description = "Target backlog (messages) per Parser task (CPU-heavy = lower)"
  type        = number
  default     = 50
}

# --- Scorer sizing ---
variable "scorer_cpu" {
  type    = number
  default = 256 # 0.25 vCPU
}

variable "scorer_memory" {
  type    = number
  default = 512 # 0.5 GB
}

variable "scorer_min_tasks" {
  type    = number
  default = 0
}

variable "scorer_max_tasks" {
  type    = number
  default = 10
}

variable "scorer_scaling_target" {
  description = "Target backlog (messages) per Scorer task (I/O-bound = higher)"
  type        = number
  default     = 200
}

variable "image_tag" {
  description = "Image tag for the initial task definitions (ECR is immutable; CI deploys SHA tags)"
  type        = string
  default     = "v1"
}

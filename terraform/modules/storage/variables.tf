variable "project_prefix" {
  type = string
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "parse_queue_arn" {
  description = "ARN of the parse SQS queue for S3 event notification"
  type        = string
}

variable "parse_queue_url" {
  description = "URL of the parse SQS queue (for queue policy)"
  type        = string
}

variable "force_destroy" {
  description = "Allow terraform destroy to delete non-empty buckets. Set false for production."
  type        = bool
  default     = true
}

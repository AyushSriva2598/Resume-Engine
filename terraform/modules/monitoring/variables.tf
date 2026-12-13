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

variable "cluster_name" {
  type = string
}

variable "parser_service_name" {
  type = string
}

variable "scorer_service_name" {
  type = string
}

variable "parse_queue_name" {
  type = string
}

variable "score_queue_name" {
  type = string
}

variable "parse_dlq_name" {
  description = "Name of the parse dead-letter queue"
  type        = string
}

variable "score_dlq_name" {
  description = "Name of the score dead-letter queue"
  type        = string
}

variable "alert_email" {
  description = "E-mail subscribed to the alerts SNS topic. REQUIRED for alarms to notify anyone — set in terraform.tfvars"
  type        = string
  default     = ""
}

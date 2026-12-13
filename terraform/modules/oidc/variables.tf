variable "github_org" {
  description = "GitHub organization or username"
  type        = string
}

variable "github_repo" {
  description = "GitHub repository name"
  type        = string
}

variable "project_prefix" {
  description = "Project prefix for resource naming"
  type        = string
}

variable "ecr_arns" {
  description = "List of ECR repository ARNs the CI role may push to"
  type        = list(string)
}

variable "ecs_cluster_arn" {
  description = "ARN of the ECS cluster"
  type        = string
}

variable "ecs_service_arns" {
  description = "List of ECS service ARNs the CI role may deploy to"
  type        = list(string)
}

variable "task_execution_role_arn" {
  description = "ARN of the ECS task execution role (for iam:PassRole)"
  type        = string
}

variable "task_role_arns" {
  description = "List of ECS task role ARNs (for iam:PassRole)"
  type        = list(string)
}

variable "state_bucket_arn" {
  description = "ARN of the S3 bucket holding Terraform remote state"
  type        = string
}

variable "lock_table_arn" {
  description = "ARN of the DynamoDB table used for Terraform state locking"
  type        = string
}

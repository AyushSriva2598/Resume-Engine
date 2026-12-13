# ──────────────────────────────────────────────────────────────
# Root outputs — everything needed for CI/CD and demo scripts
# ──────────────────────────────────────────────────────────────

# --- General ---
output "aws_region" {
  value = var.aws_region
}

# --- Network ---
output "vpc_id" {
  value = module.network.vpc_id
}

# --- Storage ---
output "input_bucket" {
  value = module.storage.input_bucket_name
}

output "processed_bucket" {
  value = module.storage.processed_bucket_name
}

output "jd_table" {
  value = module.storage.jd_table_name
}

output "results_table" {
  value = module.storage.results_table_name
}

output "parser_ecr_url" {
  value = module.storage.parser_ecr_url
}

output "scorer_ecr_url" {
  value = module.storage.scorer_ecr_url
}

# --- Queues ---
output "parse_queue_url" {
  value = module.queue.parse_queue_url
}

output "score_queue_url" {
  value = module.queue.score_queue_url
}

output "parse_dlq_url" {
  value = module.queue.parse_dlq_url
}

output "score_dlq_url" {
  value = module.queue.score_dlq_url
}

# --- Compute ---
output "ecs_cluster" {
  value = module.compute.cluster_name
}

output "parser_service" {
  value = module.compute.parser_service_name
}

output "scorer_service" {
  value = module.compute.scorer_service_name
}

# --- Monitoring ---
output "sns_topic_arn" {
  value = module.monitoring.sns_topic_arn
}

output "dashboard_url" {
  value = "https://${var.aws_region}.console.aws.amazon.com/cloudwatch/home?region=${var.aws_region}#dashboards:name=${module.monitoring.dashboard_name}"
}

# --- OIDC ---
output "ci_role_arn" {
  value = module.oidc.ci_role_arn
}

output "ci_plan_role_arn" {
  value = module.oidc.ci_plan_role_arn
}

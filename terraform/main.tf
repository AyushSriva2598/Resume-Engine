# ──────────────────────────────────────────────────────────────
# Root module — wires network, queue, storage, compute, monitoring
# ──────────────────────────────────────────────────────────────

# ---------- Network ----------
module "network" {
  source = "./modules/network"

  project_prefix = var.project_prefix
  environment    = var.environment
}

# ---------- Queues ----------
module "queue" {
  source = "./modules/queue"

  project_prefix = var.project_prefix
  environment    = var.environment
}

# ---------- Storage ----------
# S3 bucket + notification + SQS policy (all in one module to avoid circular deps)
module "storage" {
  source = "./modules/storage"

  project_prefix  = var.project_prefix
  environment     = var.environment
  parse_queue_arn = module.queue.parse_queue_arn
  parse_queue_url = module.queue.parse_queue_url
  force_destroy   = var.force_destroy
}

# ---------- Compute ----------
module "compute" {
  source = "./modules/compute"

  project_prefix = var.project_prefix
  environment    = var.environment
  aws_region     = var.aws_region

  # Network
  subnet_ids        = module.network.subnet_ids
  security_group_id = module.network.security_group_id

  # Storage
  input_bucket_arn      = module.storage.input_bucket_arn
  processed_bucket_name = module.storage.processed_bucket_name
  processed_bucket_arn  = module.storage.processed_bucket_arn
  jd_table_name         = module.storage.jd_table_name
  jd_table_arn          = module.storage.jd_table_arn
  results_table_name    = module.storage.results_table_name
  results_table_arn     = module.storage.results_table_arn

  # ECR
  parser_ecr_url = module.storage.parser_ecr_url
  scorer_ecr_url = module.storage.scorer_ecr_url

  # Queues
  parse_queue_url  = module.queue.parse_queue_url
  parse_queue_arn  = module.queue.parse_queue_arn
  parse_queue_name = module.queue.parse_queue_name
  score_queue_url  = module.queue.score_queue_url
  score_queue_arn  = module.queue.score_queue_arn
  score_queue_name = module.queue.score_queue_name

  # Sizing (from root variables or defaults)
  parser_cpu            = var.parser_cpu
  parser_memory         = var.parser_memory
  parser_min_tasks      = var.parser_min_tasks
  parser_max_tasks      = var.parser_max_tasks
  parser_scaling_target = var.parser_scaling_target
  scorer_cpu            = var.scorer_cpu
  scorer_memory         = var.scorer_memory
  scorer_min_tasks      = var.scorer_min_tasks
  scorer_max_tasks      = var.scorer_max_tasks
  scorer_scaling_target = var.scorer_scaling_target
  image_tag             = var.image_tag
}

# ---------- Monitoring ----------
module "monitoring" {
  source = "./modules/monitoring"

  project_prefix      = var.project_prefix
  environment         = var.environment
  aws_region          = var.aws_region
  cluster_name        = module.compute.cluster_name
  parser_service_name = module.compute.parser_service_name
  scorer_service_name = module.compute.scorer_service_name
  parse_queue_name    = module.queue.parse_queue_name
  score_queue_name    = module.queue.score_queue_name
  parse_dlq_name      = module.queue.parse_dlq_name
  score_dlq_name      = module.queue.score_dlq_name
  alert_email         = var.alert_email
}

# ---------- Cost ----------
module "cost" {
  source = "./modules/cost"

  project_prefix = var.project_prefix
  budget_limit   = var.budget_limit
  alert_email    = var.alert_email
}

# ---------- OIDC (GitHub Actions CI/CD) ----------
module "oidc" {
  source = "./modules/oidc"

  github_org              = var.github_org
  github_repo             = var.github_repo
  project_prefix          = var.project_prefix
  ecr_arns                = [module.storage.parser_ecr_arn, module.storage.scorer_ecr_arn]
  ecs_cluster_arn         = module.compute.cluster_arn
  ecs_service_arns        = [module.compute.parser_service_arn, module.compute.scorer_service_arn]
  task_execution_role_arn = module.compute.execution_role_arn
  task_role_arns          = [module.compute.parser_task_role_arn, module.compute.scorer_task_role_arn]
  state_bucket_arn        = "arn:aws:s3:::recruitflow-tf-state-${data.aws_caller_identity.current.account_id}"
  lock_table_arn          = "arn:aws:dynamodb:${var.aws_region}:${data.aws_caller_identity.current.account_id}:table/recruitflow-tf-lock"
}

data "aws_caller_identity" "current" {}

output "cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "cluster_arn" {
  value = aws_ecs_cluster.main.arn
}

output "parser_service_name" {
  value = aws_ecs_service.parser.name
}

output "scorer_service_name" {
  value = aws_ecs_service.scorer.name
}

output "parser_task_definition_arn" {
  value = aws_ecs_task_definition.parser.arn
}

output "scorer_task_definition_arn" {
  value = aws_ecs_task_definition.scorer.arn
}

output "parser_log_group" {
  value = aws_cloudwatch_log_group.parser.name
}

output "scorer_log_group" {
  value = aws_cloudwatch_log_group.scorer.name
}

output "execution_role_arn" {
  value = aws_iam_role.ecs_execution.arn
}

output "parser_task_role_arn" {
  value = aws_iam_role.parser_task.arn
}

output "scorer_task_role_arn" {
  value = aws_iam_role.scorer_task.arn
}

output "parser_service_arn" {
  value = aws_ecs_service.parser.id
}

output "scorer_service_arn" {
  value = aws_ecs_service.scorer.id
}

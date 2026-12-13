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

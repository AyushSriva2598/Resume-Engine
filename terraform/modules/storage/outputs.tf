output "input_bucket_name" {
  value = aws_s3_bucket.input.id
}

output "input_bucket_arn" {
  value = aws_s3_bucket.input.arn
}

output "processed_bucket_name" {
  value = aws_s3_bucket.processed.id
}

output "processed_bucket_arn" {
  value = aws_s3_bucket.processed.arn
}

output "jd_table_name" {
  value = aws_dynamodb_table.job_descriptions.name
}

output "jd_table_arn" {
  value = aws_dynamodb_table.job_descriptions.arn
}

output "results_table_name" {
  value = aws_dynamodb_table.results.name
}

output "results_table_arn" {
  value = aws_dynamodb_table.results.arn
}

output "parser_ecr_url" {
  value = aws_ecr_repository.parser.repository_url
}

output "parser_ecr_arn" {
  value = aws_ecr_repository.parser.arn
}

output "scorer_ecr_url" {
  value = aws_ecr_repository.scorer.repository_url
}

output "scorer_ecr_arn" {
  value = aws_ecr_repository.scorer.arn
}

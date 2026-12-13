output "parse_queue_url" {
  value = aws_sqs_queue.parse.url
}

output "parse_queue_arn" {
  value = aws_sqs_queue.parse.arn
}

output "parse_queue_name" {
  value = aws_sqs_queue.parse.name
}

output "parse_dlq_arn" {
  value = aws_sqs_queue.parse_dlq.arn
}

output "score_queue_url" {
  value = aws_sqs_queue.score.url
}

output "score_queue_arn" {
  value = aws_sqs_queue.score.arn
}

output "score_queue_name" {
  value = aws_sqs_queue.score.name
}

output "score_dlq_arn" {
  value = aws_sqs_queue.score_dlq.arn
}

output "parse_dlq_name" {
  value = aws_sqs_queue.parse_dlq.name
}

output "score_dlq_name" {
  value = aws_sqs_queue.score_dlq.name
}

output "parse_dlq_url" {
  value = aws_sqs_queue.parse_dlq.url
}

output "score_dlq_url" {
  value = aws_sqs_queue.score_dlq.url
}

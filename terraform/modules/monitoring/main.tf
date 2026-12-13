# ──────────────────────────────────────────────────────────────
# Monitoring module — CloudWatch Dashboard, SNS, Alarms
# ──────────────────────────────────────────────────────────────

# ---------- SNS Topic for alerts ----------
resource "aws_sns_topic" "alerts" {
  name = "${var.project_prefix}-alerts"

  tags = {
    Project     = var.project_prefix
    Environment = var.environment
  }
}

resource "aws_sns_topic_subscription" "email" {
  count = var.alert_email == "" ? 0 : 1

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ---------- DLQ Alarms — messages landing in DLQ = failed processing ----------
resource "aws_cloudwatch_metric_alarm" "parse_dlq" {
  alarm_name          = "${var.project_prefix}-parse-dlq-not-empty"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "Messages in parse DLQ — parser failures detected"

  dimensions = {
    QueueName = var.parse_dlq_name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "score_dlq" {
  alarm_name          = "${var.project_prefix}-score-dlq-not-empty"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "Messages in score DLQ — scorer failures detected"

  dimensions = {
    QueueName = var.score_dlq_name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

# ---------- CloudWatch Dashboard ----------
resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "${var.project_prefix}-dashboard"

  dashboard_body = jsonencode({
    widgets = [
      # Row 1: Queue depths side by side
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "Queue Depths"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.parse_queue_name, { label = "Parse Queue" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.score_queue_name, { label = "Score Queue" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.parse_dlq_name,   { label = "Parse DLQ", color = "#d62728" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.score_dlq_name,   { label = "Score DLQ", color = "#ff7f0e" }]
          ]
          period = 60
        }
      },
      # Row 1 right: ECS running task count
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "Running Tasks"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          metrics = [
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.parser_service_name, { label = "Parser Tasks" }],
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.scorer_service_name, { label = "Scorer Tasks" }]
          ]
          period = 60
        }
      },
      # Row 2: CPU + Memory
      {
        type   = "metric"
        x      = 0
        y      = 6
        width  = 12
        height = 6
        properties = {
          title   = "CPU Utilization (%)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          metrics = [
            ["AWS/ECS", "CPUUtilization", "ClusterName", var.cluster_name, "ServiceName", var.parser_service_name, { label = "Parser CPU" }],
            ["AWS/ECS", "CPUUtilization", "ClusterName", var.cluster_name, "ServiceName", var.scorer_service_name, { label = "Scorer CPU" }]
          ]
          period = 60
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 6
        width  = 12
        height = 6
        properties = {
          title   = "Memory Utilization (%)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          metrics = [
            ["AWS/ECS", "MemoryUtilization", "ClusterName", var.cluster_name, "ServiceName", var.parser_service_name, { label = "Parser Mem" }],
            ["AWS/ECS", "MemoryUtilization", "ClusterName", var.cluster_name, "ServiceName", var.scorer_service_name, { label = "Scorer Mem" }]
          ]
          period = 60
        }
      },
      # Row 3: Messages processed (sent/received)
      {
        type   = "metric"
        x      = 0
        y      = 12
        width  = 12
        height = 6
        properties = {
          title   = "Messages Sent (throughput)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          metrics = [
            ["AWS/SQS", "NumberOfMessagesSent",    "QueueName", var.parse_queue_name, { label = "Parse Enqueued", stat = "Sum" }],
            ["AWS/SQS", "NumberOfMessagesDeleted",  "QueueName", var.parse_queue_name, { label = "Parse Completed", stat = "Sum" }],
            ["AWS/SQS", "NumberOfMessagesDeleted",  "QueueName", var.score_queue_name, { label = "Score Completed", stat = "Sum" }]
          ]
          period = 60
        }
      },
      # Row 3 right: Message age (latency proxy)
      {
        type   = "metric"
        x      = 12
        y      = 12
        width  = 12
        height = 6
        properties = {
          title   = "Oldest Message Age (seconds)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          metrics = [
            ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", var.parse_queue_name, { label = "Parse Queue Age" }],
            ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", var.score_queue_name, { label = "Score Queue Age" }]
          ]
          period = 60
        }
      }
      ,
      # Row 4 left: per-service processing latency (custom metric from the services)
      {
        type   = "metric"
        x      = 0
        y      = 18
        width  = 12
        height = 6
        properties = {
          title   = "Processing Latency per Resume (ms) — p50 / p95"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          period  = 60
          metrics = [
            ["RecruitFlow", "ProcessingDuration", "Service", "parser", { label = "Parser p50", stat = "p50" }],
            ["RecruitFlow", "ProcessingDuration", "Service", "parser", { label = "Parser p95", stat = "p95" }],
            ["RecruitFlow", "ProcessingDuration", "Service", "scorer", { label = "Scorer p50", stat = "p50" }],
            ["RecruitFlow", "ProcessingDuration", "Service", "scorer", { label = "Scorer p95", stat = "p95" }]
          ]
        }
      },
      # Row 4 right: the autoscaling signal itself
      {
        type   = "metric"
        x      = 12
        y      = 18
        width  = 12
        height = 6
        properties = {
          title   = "Backlog per Task (autoscaling signal)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          period  = 60
          metrics = [
            [{ expression = "(pv + pi) / MAX([FILL(pr, 1), 1])", label = "Parser backlog/task (target 50)", id = "pbt" }],
            [{ expression = "(sv + si) / MAX([FILL(sr, 1), 1])", label = "Scorer backlog/task (target 200)", id = "sbt" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.parse_queue_name, { id = "pv", visible = false }],
            ["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", var.parse_queue_name, { id = "pi", visible = false }],
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.parser_service_name, { id = "pr", visible = false }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.score_queue_name, { id = "sv", visible = false }],
            ["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", var.score_queue_name, { id = "si", visible = false }],
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.scorer_service_name, { id = "sr", visible = false }]
          ]
        }
      }
    ]
  })
}

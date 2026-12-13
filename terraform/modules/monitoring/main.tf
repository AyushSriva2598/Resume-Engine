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

# ---------- SQS Oldest Message Age — stuck messages indicate processing problems ----------
resource "aws_cloudwatch_metric_alarm" "parse_queue_age" {
  alarm_name          = "${var.project_prefix}-parse-queue-age"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateAgeOfOldestMessage"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Maximum"
  threshold           = 300
  alarm_description   = "Parse queue oldest message > 5 min — processing may be stuck"
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = var.parse_queue_name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "score_queue_age" {
  alarm_name          = "${var.project_prefix}-score-queue-age"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateAgeOfOldestMessage"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Maximum"
  threshold           = 300
  alarm_description   = "Score queue oldest message > 5 min — processing may be stuck"
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = var.score_queue_name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

# ---------- ECS CPU / Memory alarms ----------
locals {
  ecs_services = {
    parser = var.parser_service_name
    scorer = var.scorer_service_name
  }
}

resource "aws_cloudwatch_metric_alarm" "cpu_high" {
  for_each = local.ecs_services

  alarm_name          = "${var.project_prefix}-${each.key}-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/ECS"
  period              = 60
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "${title(each.key)} CPU > 80% for 2 min"
  treat_missing_data  = "notBreaching"

  dimensions = {
    ClusterName = var.cluster_name
    ServiceName = each.value
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "memory_high" {
  for_each = local.ecs_services

  alarm_name          = "${var.project_prefix}-${each.key}-memory-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "MemoryUtilization"
  namespace           = "AWS/ECS"
  period              = 60
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "${title(each.key)} memory > 80% for 2 min"
  treat_missing_data  = "notBreaching"

  dimensions = {
    ClusterName = var.cluster_name
    ServiceName = each.value
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

# ---------- ECS Crash-loop detection — desired > 0 but nothing running ----------
resource "aws_cloudwatch_metric_alarm" "crash_loop" {
  for_each = local.ecs_services

  alarm_name          = "${var.project_prefix}-${each.key}-crash-loop"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 5
  threshold           = 1
  alarm_description   = "${title(each.key)} desired > 0 but no running tasks for 5 min — possible crash loop"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "desired"
    return_data = false
    metric {
      metric_name = "DesiredTaskCount"
      namespace   = "ECS/ContainerInsights"
      period      = 60
      stat        = "Average"
      dimensions = {
        ClusterName = var.cluster_name
        ServiceName = each.value
      }
    }
  }

  metric_query {
    id          = "running"
    return_data = false
    metric {
      metric_name = "RunningTaskCount"
      namespace   = "ECS/ContainerInsights"
      period      = 60
      stat        = "Average"
      dimensions = {
        ClusterName = var.cluster_name
        ServiceName = each.value
      }
    }
  }

  metric_query {
    id          = "crash"
    expression  = "IF(FILL(desired, 0) > 0 AND FILL(running, 0) < 1, 1, 0)"
    label       = "CrashLoop"
    return_data = true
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
            [{ expression = "IF(FILL(pr, 0) > 0, (pv + pi) / pr, pv + pi)", label = "Parser backlog/task (target 50)", id = "pbt" }],
            [{ expression = "IF(FILL(sr, 0) > 0, (sv + si) / sr, sv + si)", label = "Scorer backlog/task (target 200)", id = "sbt" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.parse_queue_name, { id = "pv", visible = false }],
            ["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", var.parse_queue_name, { id = "pi", visible = false }],
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.parser_service_name, { id = "pr", visible = false }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.score_queue_name, { id = "sv", visible = false }],
            ["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", var.score_queue_name, { id = "si", visible = false }],
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.scorer_service_name, { id = "sr", visible = false }]
          ]
        }
      },
      # Row 5: Alarm status overview
      {
        type   = "alarm"
        x      = 0
        y      = 24
        width  = 24
        height = 3
        properties = {
          title  = "Alarm Status"
          alarms = [
            aws_cloudwatch_metric_alarm.parse_dlq.arn,
            aws_cloudwatch_metric_alarm.score_dlq.arn,
            aws_cloudwatch_metric_alarm.parse_queue_age.arn,
            aws_cloudwatch_metric_alarm.score_queue_age.arn,
            aws_cloudwatch_metric_alarm.cpu_high["parser"].arn,
            aws_cloudwatch_metric_alarm.cpu_high["scorer"].arn,
            aws_cloudwatch_metric_alarm.memory_high["parser"].arn,
            aws_cloudwatch_metric_alarm.memory_high["scorer"].arn,
            aws_cloudwatch_metric_alarm.crash_loop["parser"].arn,
            aws_cloudwatch_metric_alarm.crash_loop["scorer"].arn
          ]
        }
      }
    ]
  })
}

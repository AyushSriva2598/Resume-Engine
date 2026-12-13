# ──────────────────────────────────────────────────────────────
# Compute module — ECS Fargate cluster, services, IAM, autoscaling
# ──────────────────────────────────────────────────────────────

# ---------- ECS Cluster ----------
resource "aws_ecs_cluster" "main" {
  name = var.project_prefix # cluster == "recruitflow"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }

  tags = {
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# ---------- CloudWatch Log Groups ----------
resource "aws_cloudwatch_log_group" "parser" {
  name              = "/ecs/${var.project_prefix}/parser"
  retention_in_days = 7

  tags = {
    Project = var.project_prefix
    Service = "parser"
  }
}

resource "aws_cloudwatch_log_group" "scorer" {
  name              = "/ecs/${var.project_prefix}/scorer"
  retention_in_days = 7

  tags = {
    Project = var.project_prefix
    Service = "scorer"
  }
}

# ──────────────────────────────────────────────────────────────
# IAM — ECS Execution Role (pulls images, writes logs)
# ──────────────────────────────────────────────────────────────
resource "aws_iam_role" "ecs_execution" {
  name = "${var.project_prefix}-ecs-execution"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
    }]
  })

  tags = { Project = var.project_prefix }
}

resource "aws_iam_role_policy_attachment" "ecs_execution_base" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# ──────────────────────────────────────────────────────────────
# IAM — Parser Task Role (what the container can do at runtime)
# ──────────────────────────────────────────────────────────────
resource "aws_iam_role" "parser_task" {
  name = "${var.project_prefix}-parser-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
    }]
  })

  tags = { Project = var.project_prefix, Service = "parser" }
}

resource "aws_iam_role_policy" "parser_task" {
  name = "${var.project_prefix}-parser-task-policy"
  role = aws_iam_role.parser_task.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadInputBucket"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["${var.input_bucket_arn}/*"]
      },
      {
        Sid      = "ReadProcessedBucket"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["${var.processed_bucket_arn}/parsed/*"]
      },
      {
        Sid      = "WriteProcessedBucket"
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = ["${var.processed_bucket_arn}/*"]
      },
      {
        Sid    = "ConsumeParseQueue"
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes",
          "sqs:ChangeMessageVisibility"
        ]
        Resource = [var.parse_queue_arn]
      },
      {
        Sid      = "SendToScoreQueue"
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = [var.score_queue_arn]
      },
      {
        Sid      = "EmitMetrics"
        Effect   = "Allow"
        Action   = ["cloudwatch:PutMetricData"]
        Resource = ["*"]
        Condition = {
          StringEquals = {
            "cloudwatch:namespace" = "RecruitFlow"
          }
        }
      }
    ]
  })
}

# ──────────────────────────────────────────────────────────────
# IAM — Scorer Task Role
# ──────────────────────────────────────────────────────────────
resource "aws_iam_role" "scorer_task" {
  name = "${var.project_prefix}-scorer-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
    }]
  })

  tags = { Project = var.project_prefix, Service = "scorer" }
}

resource "aws_iam_role_policy" "scorer_task" {
  name = "${var.project_prefix}-scorer-task-policy"
  role = aws_iam_role.scorer_task.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ConsumeScoreQueue"
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes",
          "sqs:ChangeMessageVisibility"
        ]
        Resource = [var.score_queue_arn]
      },
      {
        Sid      = "ReadProcessedBucket"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["${var.processed_bucket_arn}/*"]
      },
      {
        Sid    = "ReadJobDescriptions"
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:Query",
          "dynamodb:Scan"
        ]
        Resource = [var.jd_table_arn]
      },
      {
        Sid    = "WriteResults"
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:UpdateItem"
        ]
        Resource = [
          var.results_table_arn,
          "${var.results_table_arn}/index/*"
        ]
      },
      {
        Sid      = "EmitMetrics"
        Effect   = "Allow"
        Action   = ["cloudwatch:PutMetricData"]
        Resource = ["*"]
        Condition = {
          StringEquals = {
            "cloudwatch:namespace" = "RecruitFlow"
          }
        }
      }
    ]
  })
}

# ──────────────────────────────────────────────────────────────
# Task Definitions
# ──────────────────────────────────────────────────────────────
resource "aws_ecs_task_definition" "parser" {
  family                   = "${var.project_prefix}-parser"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.parser_cpu
  memory                   = var.parser_memory
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.parser_task.arn

  container_definitions = jsonencode([{
    name      = "parser"
    image     = "${var.parser_ecr_url}:${var.image_tag}" # CI/CD replaces this with the commit SHA
    essential = true

    environment = [
      { name = "PARSE_QUEUE_URL", value = var.parse_queue_url },
      { name = "SCORE_QUEUE_URL", value = var.score_queue_url },
      { name = "PROCESSED_BUCKET", value = var.processed_bucket_name },
      { name = "AWS_DEFAULT_REGION", value = var.aws_region }
    ]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.parser.name
        "awslogs-region"        = var.aws_region
        "awslogs-stream-prefix" = "parser"
      }
    }
  }])

  tags = {
    Project = var.project_prefix
    Service = "parser"
  }
}

resource "aws_ecs_task_definition" "scorer" {
  family                   = "${var.project_prefix}-scorer"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.scorer_cpu
  memory                   = var.scorer_memory
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.scorer_task.arn

  container_definitions = jsonencode([{
    name      = "scorer"
    image     = "${var.scorer_ecr_url}:${var.image_tag}"
    essential = true

    environment = [
      { name = "SCORE_QUEUE_URL", value = var.score_queue_url },
      { name = "JD_TABLE_NAME", value = var.jd_table_name },
      { name = "RESULTS_TABLE_NAME", value = var.results_table_name },
      { name = "PROCESSED_BUCKET", value = var.processed_bucket_name },
      { name = "AWS_DEFAULT_REGION", value = var.aws_region }
    ]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.scorer.name
        "awslogs-region"        = var.aws_region
        "awslogs-stream-prefix" = "scorer"
      }
    }
  }])

  tags = {
    Project = var.project_prefix
    Service = "scorer"
  }
}

# ──────────────────────────────────────────────────────────────
# ECS Services
# ──────────────────────────────────────────────────────────────
resource "aws_ecs_service" "parser" {
  name            = "parser-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.parser.arn
  desired_count   = 0 # scale-to-zero: autoscaling wakes the service when work arrives
  launch_type     = "FARGATE"

  # Bad deploy (task keeps crashing) -> ECS rolls back to the previous revision
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = [var.security_group_id]
    assign_public_ip = true #tfsec:ignore:aws-ecs-no-public-ingress demo uses public subnets; production: private + NAT
  }

  lifecycle {
    ignore_changes = [desired_count, task_definition]
  }

  tags = {
    Project = var.project_prefix
    Service = "parser"
  }
}

resource "aws_ecs_service" "scorer" {
  name            = "scorer-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.scorer.arn
  desired_count   = 0 # scale-to-zero: autoscaling wakes the service when work arrives
  launch_type     = "FARGATE"

  # Bad deploy (task keeps crashing) -> ECS rolls back to the previous revision
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = [var.security_group_id]
    assign_public_ip = true #tfsec:ignore:aws-ecs-no-public-ingress demo uses public subnets
  }

  lifecycle {
    ignore_changes = [desired_count, task_definition]
  }

  tags = {
    Project = var.project_prefix
    Service = "scorer"
  }
}

# ──────────────────────────────────────────────────────────────
# Application Auto Scaling — BACKLOG-PER-TASK (not CPU)
#
#   backlog_per_task = (visible + in-flight messages) / running tasks
#
# Target tracking keeps that ratio at the target:
#   Parser 50 msgs/task (CPU-heavy), Scorer 200 msgs/task (I/O-bound).
# Two small step policies cover what target tracking can't:
#   * wake-from-zero : work is waiting but nothing is running  -> +1 task
#   * drain-to-zero  : queue completely empty for 3 minutes     -> 0 tasks
# ──────────────────────────────────────────────────────────────
locals {
  scaling = {
    parser = {
      service_name = aws_ecs_service.parser.name
      queue_name   = var.parse_queue_name
      target       = var.parser_scaling_target
      min_tasks    = var.parser_min_tasks
      max_tasks    = var.parser_max_tasks
    }
    scorer = {
      service_name = aws_ecs_service.scorer.name
      queue_name   = var.score_queue_name
      target       = var.scorer_scaling_target
      min_tasks    = var.scorer_min_tasks
      max_tasks    = var.scorer_max_tasks
    }
  }
}

resource "aws_appautoscaling_target" "svc" {
  for_each = local.scaling

  min_capacity       = each.value.min_tasks
  max_capacity       = each.value.max_tasks
  resource_id        = "service/${aws_ecs_cluster.main.name}/${each.value.service_name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

# --- Target tracking on backlog-per-task (metric math) ---
resource "aws_appautoscaling_policy" "backlog_per_task" {
  for_each = local.scaling

  name               = "${var.project_prefix}-${each.key}-backlog-per-task"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.svc[each.key].resource_id
  scalable_dimension = aws_appautoscaling_target.svc[each.key].scalable_dimension
  service_namespace  = aws_appautoscaling_target.svc[each.key].service_namespace

  target_tracking_scaling_policy_configuration {
    target_value       = each.value.target
    scale_out_cooldown = 30
    scale_in_cooldown  = 120

    customized_metric_specification {
      metrics {
        id          = "visible"
        return_data = false
        metric_stat {
          stat = "Average"
          metric {
            namespace   = "AWS/SQS"
            metric_name = "ApproximateNumberOfMessagesVisible"
            dimensions {
              name  = "QueueName"
              value = each.value.queue_name
            }
          }
        }
      }

      metrics {
        id          = "inflight"
        return_data = false
        metric_stat {
          stat = "Average"
          metric {
            namespace   = "AWS/SQS"
            metric_name = "ApproximateNumberOfMessagesNotVisible"
            dimensions {
              name  = "QueueName"
              value = each.value.queue_name
            }
          }
        }
      }

      metrics {
        id          = "running"
        return_data = false
        metric_stat {
          stat = "Average"
          metric {
            namespace   = "ECS/ContainerInsights"
            metric_name = "RunningTaskCount"
            dimensions {
              name  = "ClusterName"
              value = aws_ecs_cluster.main.name
            }
            dimensions {
              name  = "ServiceName"
              value = each.value.service_name
            }
          }
        }
      }

      metrics {
        id          = "backlog_per_task"
        label       = "Backlog per task"
        expression  = "IF(FILL(running, 0) > 0, (visible + inflight) / running, visible + inflight)"
        return_data = true
      }
    }
  }
}

# --- Wake from zero: messages waiting, nobody working on them ---
resource "aws_appautoscaling_policy" "wake_from_zero" {
  for_each = local.scaling

  name               = "${var.project_prefix}-${each.key}-wake-from-zero"
  policy_type        = "StepScaling"
  resource_id        = aws_appautoscaling_target.svc[each.key].resource_id
  scalable_dimension = aws_appautoscaling_target.svc[each.key].scalable_dimension
  service_namespace  = aws_appautoscaling_target.svc[each.key].service_namespace

  step_scaling_policy_configuration {
    adjustment_type         = "ChangeInCapacity"
    cooldown                = 60
    metric_aggregation_type = "Maximum"

    step_adjustment {
      scaling_adjustment          = 1
      metric_interval_lower_bound = 0
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "wake_from_zero" {
  for_each = local.scaling

  alarm_name          = "${var.project_prefix}-${each.key}-wake-from-zero"
  alarm_description   = "Messages waiting but none in flight (no worker) - start one ${each.key} task"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_appautoscaling_policy.wake_from_zero[each.key].arn]

  metric_query {
    id          = "wake"
    expression  = "IF(visible > 0 AND FILL(inflight, 0) == 0, 1, 0)"
    label       = "Backlog without workers"
    return_data = true
  }

  metric_query {
    id = "visible"
    metric {
      namespace   = "AWS/SQS"
      metric_name = "ApproximateNumberOfMessagesVisible"
      period      = 60
      stat        = "Maximum"
      dimensions = {
        QueueName = each.value.queue_name
      }
    }
  }

  metric_query {
    id = "inflight"
    metric {
      namespace   = "AWS/SQS"
      metric_name = "ApproximateNumberOfMessagesNotVisible"
      period      = 60
      stat        = "Maximum"
      dimensions = {
        QueueName = each.value.queue_name
      }
    }
  }
}

# --- Drain to zero: queue empty for 3 consecutive minutes ---
resource "aws_appautoscaling_policy" "drain_to_zero" {
  for_each = local.scaling

  name               = "${var.project_prefix}-${each.key}-drain-to-zero"
  policy_type        = "StepScaling"
  resource_id        = aws_appautoscaling_target.svc[each.key].resource_id
  scalable_dimension = aws_appautoscaling_target.svc[each.key].scalable_dimension
  service_namespace  = aws_appautoscaling_target.svc[each.key].service_namespace

  step_scaling_policy_configuration {
    adjustment_type         = "ExactCapacity"
    cooldown                = 60
    metric_aggregation_type = "Maximum"

    step_adjustment {
      scaling_adjustment          = 0
      metric_interval_upper_bound = 0
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "drain_to_zero" {
  for_each = local.scaling

  alarm_name          = "${var.project_prefix}-${each.key}-drain-to-zero"
  alarm_description   = "${each.key} queue empty (nothing waiting, nothing in flight) for 3 min - scale to zero"
  comparison_operator = "LessThanOrEqualToThreshold"
  threshold           = 0
  evaluation_periods  = 3
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_appautoscaling_policy.drain_to_zero[each.key].arn]

  metric_query {
    id          = "backlog"
    expression  = "visible + inflight"
    label       = "Total backlog"
    return_data = true
  }

  metric_query {
    id = "visible"
    metric {
      namespace   = "AWS/SQS"
      metric_name = "ApproximateNumberOfMessagesVisible"
      period      = 60
      stat        = "Maximum"
      dimensions = {
        QueueName = each.value.queue_name
      }
    }
  }

  metric_query {
    id = "inflight"
    metric {
      namespace   = "AWS/SQS"
      metric_name = "ApproximateNumberOfMessagesNotVisible"
      period      = 60
      stat        = "Maximum"
      dimensions = {
        QueueName = each.value.queue_name
      }
    }
  }
}

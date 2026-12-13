data "aws_region" "current" {}

data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_vpc" "main" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name        = "${var.project_prefix}-vpc"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name        = "${var.project_prefix}-igw"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

# Two public subnets in different AZs for high availability
resource "aws_subnet" "public" {
  count = 2

  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(aws_vpc.main.cidr_block, 8, count.index) # 10.0.0.0/24, 10.0.1.0/24
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = true #tfsec:ignore:aws-ec2-no-public-ip-subnet demo uses public subnets; production would use private + NAT

  tags = {
    Name        = "${var.project_prefix}-public-${count.index}"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name        = "${var.project_prefix}-public-rt"
    Project     = var.project_prefix
    Environment = var.environment
  }
}

resource "aws_route_table_association" "public" {
  count = 2

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# Security group for ECS tasks — egress only
# Tasks PULL from SQS (outbound), no inbound traffic needed
resource "aws_security_group" "ecs_tasks" {
  name_prefix = "${var.project_prefix}-ecs-"
  vpc_id      = aws_vpc.main.id
  description = "ECS tasks - egress only (pull from SQS, write to S3/DynamoDB)"

  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
    description = "HTTPS outbound - ECR, SQS, S3, DynamoDB, CloudWatch"
  }

  tags = {
    Name        = "${var.project_prefix}-ecs-sg"
    Project     = var.project_prefix
    Environment = var.environment
  }

  lifecycle {
    create_before_destroy = true
  }
}

# ── VPC Endpoints ─────────────────────────────────────────────
# Gateway endpoints (free) for S3 and DynamoDB
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${data.aws_region.current.name}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public.id]

  tags = {
    Name    = "${var.project_prefix}-vpce-s3"
    Project = var.project_prefix
  }
}

resource "aws_vpc_endpoint" "dynamodb" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${data.aws_region.current.name}.dynamodb"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public.id]

  tags = {
    Name    = "${var.project_prefix}-vpce-dynamodb"
    Project = var.project_prefix
  }
}

# Interface VPC endpoints (ECR, SQS, Logs) are omitted: tasks run in public
# subnets with an IGW, so interface endpoints add ~$29/month with no benefit.
# They belong in a private-subnet topology (production hardening).
# Gateway endpoints above are free and reduce S3/DynamoDB traffic from
# traversing the IGW.

# ── VPC Flow Logs ────────────────────────────────────────────
resource "aws_flow_log" "vpc" {
  vpc_id               = aws_vpc.main.id
  traffic_type         = "ALL"
  log_destination_type = "cloud-watch-logs"
  log_destination      = aws_cloudwatch_log_group.flow_logs.arn
  iam_role_arn         = aws_iam_role.flow_logs.arn

  tags = {
    Name    = "${var.project_prefix}-vpc-flow-logs"
    Project = var.project_prefix
  }
}

resource "aws_cloudwatch_log_group" "flow_logs" {
  name              = "/vpc/${var.project_prefix}/flow-logs"
  retention_in_days = 7

  tags = { Project = var.project_prefix }
}

resource "aws_iam_role" "flow_logs" {
  name = "${var.project_prefix}-vpc-flow-logs"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })

  tags = { Project = var.project_prefix }
}

resource "aws_iam_role_policy" "flow_logs" {
  name = "flow-logs-to-cloudwatch"
  role = aws_iam_role.flow_logs.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogGroups",
        "logs:DescribeLogStreams",
      ]
      Resource = "*"
    }]
  })
}

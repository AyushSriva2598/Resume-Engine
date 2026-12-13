# ──────────────────────────────────────────────────────────────
# Network module — VPC, subnets, IGW, route table, security group
#
# PRODUCTION NOTE: This uses public subnets for simplicity in a
# college demo. In production, ECS tasks would run in PRIVATE
# subnets with a NAT Gateway for outbound access, and VPC
# endpoints for S3/SQS/DynamoDB/ECR/CloudWatch to avoid NAT costs.
# ──────────────────────────────────────────────────────────────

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
  map_public_ip_on_launch = true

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
  description = "ECS tasks — egress only (pull from SQS, write to S3/DynamoDB)"

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
    description = "Allow all outbound — needed for ECR pull, SQS, S3, DynamoDB, CloudWatch"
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

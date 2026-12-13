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

# Security group for interface endpoints — HTTPS from VPC CIDR only
resource "aws_security_group" "vpc_endpoints" {
  name_prefix = "${var.project_prefix}-vpce-"
  vpc_id      = aws_vpc.main.id
  description = "Allow HTTPS from VPC CIDR to interface VPC endpoints"

  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
    description = "HTTPS from VPC"
  }

  tags = {
    Name    = "${var.project_prefix}-vpce-sg"
    Project = var.project_prefix
  }

  lifecycle {
    create_before_destroy = true
  }
}

# Interface endpoints for ECR, SQS, CloudWatch Logs
resource "aws_vpc_endpoint" "ecr_api" {
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${data.aws_region.current.name}.ecr.api"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.public[*].id
  security_group_ids  = [aws_security_group.vpc_endpoints.id]
  private_dns_enabled = true

  tags = {
    Name    = "${var.project_prefix}-vpce-ecr-api"
    Project = var.project_prefix
  }
}

resource "aws_vpc_endpoint" "ecr_dkr" {
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${data.aws_region.current.name}.ecr.dkr"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.public[*].id
  security_group_ids  = [aws_security_group.vpc_endpoints.id]
  private_dns_enabled = true

  tags = {
    Name    = "${var.project_prefix}-vpce-ecr-dkr"
    Project = var.project_prefix
  }
}

resource "aws_vpc_endpoint" "sqs" {
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${data.aws_region.current.name}.sqs"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.public[*].id
  security_group_ids  = [aws_security_group.vpc_endpoints.id]
  private_dns_enabled = true

  tags = {
    Name    = "${var.project_prefix}-vpce-sqs"
    Project = var.project_prefix
  }
}

resource "aws_vpc_endpoint" "logs" {
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${data.aws_region.current.name}.logs"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.public[*].id
  security_group_ids  = [aws_security_group.vpc_endpoints.id]
  private_dns_enabled = true

  tags = {
    Name    = "${var.project_prefix}-vpce-logs"
    Project = var.project_prefix
  }
}

# AWS reference deployment: ALB -> ECS Fargate (API + 3 MCP modules) across 2 AZs, RDS PostgreSQL Multi-AZ,
# Amazon Bedrock via IAM (no keys), Secrets Manager, CloudWatch. Region eu-west-2 (London).

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.60" }
  }
}

provider "aws" { region = var.region }

variable "region" { default = "eu-west-2" }
variable "name" { default = "finopsmind" }
variable "image" { description = "ECR image URI" }
variable "bedrock_model_id" { default = "anthropic.claude-3-5-sonnet-20240620-v1:0" }

module "vpc" {
  source             = "terraform-aws-modules/vpc/aws"
  version            = "~> 5.13"
  name               = var.name
  cidr               = "10.20.0.0/16"
  azs                = ["${var.region}a", "${var.region}b"]
  public_subnets     = ["10.20.1.0/24", "10.20.2.0/24"]
  private_subnets    = ["10.20.11.0/24", "10.20.12.0/24"]
  database_subnets   = ["10.20.21.0/24", "10.20.22.0/24"]
  enable_nat_gateway = true
  single_nat_gateway = false # one per AZ for resilience
}

# ---------- Data tier ----------
resource "aws_security_group" "db" {
  name   = "${var.name}-db"
  vpc_id = module.vpc.vpc_id
  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
}

resource "aws_db_instance" "pg" {
  identifier                  = var.name
  engine                      = "postgres"
  engine_version              = "16"
  instance_class              = "db.t4g.medium"
  allocated_storage           = 50
  multi_az                    = true
  db_name                     = "finopsmind"
  username                    = "finops"
  manage_master_user_password = true # stored and rotated in Secrets Manager
  db_subnet_group_name        = module.vpc.database_subnet_group_name
  vpc_security_group_ids      = [aws_security_group.db.id]
  storage_encrypted           = true
  backup_retention_period     = 7
  skip_final_snapshot         = true
}

# ---------- App tier ----------
resource "aws_security_group" "alb" {
  name   = "${var.name}-alb"
  vpc_id = module.vpc.vpc_id
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "app" {
  name   = "${var.name}-app"
  vpc_id = module.vpc.vpc_id
  ingress {
    from_port       = 8080
    to_port         = 8080
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  ingress { # MCP modules talk to each other inside the VPC only
    from_port = 8000
    to_port   = 8000
    protocol  = "tcp"
    self      = true
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_lb" "this" {
  name               = var.name
  load_balancer_type = "application"
  subnets            = module.vpc.public_subnets
  security_groups    = [aws_security_group.alb.id]
}

resource "aws_lb_target_group" "api" {
  name        = "${var.name}-api"
  port        = 8080
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = module.vpc.vpc_id
  health_check { path = "/healthz" }
}

# HTTPS listener with an ACM certificate is added per environment (omitted to keep the reference portable).

resource "aws_ecs_cluster" "this" {
  name = var.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${var.name}"
  retention_in_days = 30
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "task" {
  name               = "${var.name}-task"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

# Least privilege: invoke one Bedrock model, read cost data, read inventory. No write access to the estate.
resource "aws_iam_role_policy" "task" {
  role = aws_iam_role.task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:Converse"],
        Resource = "arn:aws:bedrock:${var.region}::foundation-model/${var.bedrock_model_id}" },
      { Effect = "Allow", Action = ["ce:GetCostAndUsage", "ce:GetCostAndUsageWithResources",
        "ec2:Describe*", "cloudwatch:GetMetricStatistics"], Resource = "*" },
    ]
  })
}

resource "aws_iam_role" "exec" {
  name               = "${var.name}-exec"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "exec" {
  role       = aws_iam_role.exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

locals {
  services = {
    api         = { command = ["finopsmind-api"], port = 8080 }
    cost        = { command = ["finopsmind-cost-mcp", "--http"], port = 8000 }
    salesforce  = { command = ["finopsmind-salesforce-mcp", "--http"], port = 8000 }
    oracle      = { command = ["finopsmind-oracle-mcp", "--http"], port = 8000 }
    sap         = { command = ["finopsmind-sap-mcp", "--http"], port = 8000 }
    appmod      = { command = ["finopsmind-appmod-mcp", "--http"], port = 8000 }
    remediation = { command = ["finopsmind-remediation-mcp", "--http"], port = 8000 }
  }
}

resource "aws_ecs_task_definition" "svc" {
  for_each                 = local.services
  family                   = "${var.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  task_role_arn            = aws_iam_role.task.arn
  execution_role_arn       = aws_iam_role.exec.arn
  container_definitions = jsonencode([{
    name         = each.key
    image        = var.image
    command      = each.value.command
    portMappings = [{ containerPort = each.value.port }]
    environment = [
      { name = "FINOPSMIND_LLM_PROVIDER", value = "bedrock" },
      { name = "FINOPSMIND_LLM_MODEL", value = var.bedrock_model_id },
      { name = "AWS_REGION", value = var.region },
    ]
    # FINOPSMIND_DATABASE_URL is injected from Secrets Manager in the environment-specific layer.
    logConfiguration = {
      logDriver = "awslogs"
      options = { awslogs-group = aws_cloudwatch_log_group.app.name,
      awslogs-region = var.region, awslogs-stream-prefix = each.key }
    }
  }])
}

resource "aws_ecs_service" "svc" {
  for_each        = local.services
  name            = each.key
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.svc[each.key].arn
  desired_count   = 2 # one per AZ
  launch_type     = "FARGATE"
  network_configuration {
    subnets         = module.vpc.private_subnets
    security_groups = [aws_security_group.app.id]
  }
  dynamic "load_balancer" {
    for_each = each.key == "api" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = "api"
      container_port   = 8080
    }
  }
}

output "alb_dns" { value = aws_lb.this.dns_name }

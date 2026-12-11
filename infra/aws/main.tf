# AWS reference deployment: ALB -> ECS Fargate (API + MCP modules) across 2 AZs, RDS PostgreSQL Multi-AZ,
# Amazon Bedrock via IAM role (no keys), secrets in a separate security account, CloudWatch. Region eu-west-2.
#
#   main.tf       network, data tier, app tier, ECS services
#   bedrock.tf    model allow list, active model parameter, guardrail, invocation logging
#   secrets.tf    security account: KMS key and Secrets Manager secrets shared to the task role only
#   endpoints.tf  VPC interface endpoints so Bedrock, Secrets Manager, SSM and ECR stay off the internet
#   ecr.tf        container registry
#   iam.tf        task and execution roles, least privilege

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.80" }
  }
}

provider "aws" { region = var.region } # workload account

data "aws_caller_identity" "current" {}

variable "region" { default = "eu-west-2" }
variable "name" { default = "finopsmind" }
variable "image" { description = "Image URI in the ECR repository from ecr.tf, e.g. <repo_url>:<git sha>" }
variable "certificate_arn" { description = "ACM certificate for the HTTPS listener" }

module "vpc" {
  source             = "terraform-aws-modules/vpc/aws"
  version            = "~> 5.13"
  name               = var.name
  cidr               = "10.20.0.0/16"
  azs                = ["${var.region}a", "${var.region}b"]
  public_subnets     = ["10.20.1.0/24", "10.20.2.0/24"]
  private_subnets    = ["10.20.11.0/24", "10.20.12.0/24"]
  database_subnets   = ["10.20.21.0/24", "10.20.22.0/24"]
  enable_nat_gateway = true  # only for SaaS and ERP APIs (Salesforce, Oracle, SAP); AWS APIs use endpoints.tf
  single_nat_gateway = false # one per AZ for resilience
  enable_dns_hostnames = true # required for private DNS on interface endpoints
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

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.this.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}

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
    # No secret values here: only names, ARNs and the parameter that holds the active model.
    # The app fetches secrets at runtime with the task role (src/finopsmind/secret_store.py).
    environment = concat([
      { name = "AWS_REGION", value = var.region },
      { name = "FINOPSMIND_LLM_PROVIDER", value = "bedrock" },
      { name = "FINOPSMIND_LLM_MODEL", value = var.bedrock_active_model },
      { name = "FINOPSMIND_LLM_MODEL_PARAM", value = aws_ssm_parameter.active_model.name },
      { name = "FINOPSMIND_LLM_ALLOWED_MODELS", value = join(",", var.bedrock_models) },
      { name = "FINOPSMIND_BEDROCK_GUARDRAIL_ID", value = aws_bedrock_guardrail.finops.guardrail_id },
      { name = "FINOPSMIND_BEDROCK_GUARDRAIL_VERSION", value = aws_bedrock_guardrail_version.finops.version },
      { name = "FINOPSMIND_DB_SECRET_ARN", value = aws_db_instance.pg.master_user_secret[0].secret_arn },
      { name = "FINOPSMIND_DB_HOST", value = aws_db_instance.pg.address },
      ], [for k, v in local.integration_secrets :
      { name = "${v.env}_SECRET_ARN", value = aws_secretsmanager_secret.integration[k].arn }
    ])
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
output "ecr_repository_url" { value = aws_ecr_repository.app.repository_url }
output "active_model_parameter" { value = aws_ssm_parameter.active_model.name }
output "integration_secret_arns" { value = { for k, s in aws_secretsmanager_secret.integration : k => s.arn } }

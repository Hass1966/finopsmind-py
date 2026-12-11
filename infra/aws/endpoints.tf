# ---------- VPC endpoints: AWS APIs stay on the AWS network ----------
#
# Bedrock prompts (which contain cost data), secret reads, parameter reads and image pulls never cross
# the internet. Endpoint policies are a second gate on top of IAM: the Bedrock endpoint only carries
# model invocations by our task role on approved models.

locals {
  interface_endpoints = ["bedrock-runtime", "secretsmanager", "ssm", "ecr.api", "ecr.dkr", "logs", "sts"]
}

resource "aws_security_group" "endpoints" {
  name   = "${var.name}-endpoints"
  vpc_id = module.vpc.vpc_id
  ingress {
    description     = "HTTPS from the app tier only"
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
}

data "aws_iam_policy_document" "bedrock_endpoint" {
  statement {
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = local.bedrock_model_arns
    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.task.arn]
    }
  }
  statement {
    actions   = ["bedrock:ApplyGuardrail"]
    resources = [aws_bedrock_guardrail.finops.guardrail_arn]
    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.task.arn]
    }
  }
}

resource "aws_vpc_endpoint" "interface" {
  for_each            = toset(local.interface_endpoints)
  vpc_id              = module.vpc.vpc_id
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = module.vpc.private_subnets
  security_group_ids  = [aws_security_group.endpoints.id]
  private_dns_enabled = true
  policy              = each.key == "bedrock-runtime" ? data.aws_iam_policy_document.bedrock_endpoint.json : null
  tags                = { Name = "${var.name}-${each.key}" }
}

# ECR stores image layers in S3, so image pulls need the S3 gateway endpoint as well.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = module.vpc.vpc_id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = module.vpc.private_route_table_ids
}

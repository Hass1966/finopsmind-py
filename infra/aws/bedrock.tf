# ---------- Amazon Bedrock: which models, which one is live, and what gets logged ----------
#
# Access control is identity based. The ECS task role (iam.tf) may invoke only the models listed in
# var.bedrock_models, and only through the bedrock-runtime VPC endpoint (endpoints.tf). There are no
# Bedrock API keys anywhere: boto3 gets short lived credentials from the task role.

variable "bedrock_models" {
  description = "Approved model allow list. EU cross region inference profile ids keep traffic in EU regions."
  type        = list(string)
  default = [
    "eu.anthropic.claude-sonnet-4-5-20250929-v1:0",
    "eu.anthropic.claude-haiku-4-5-20251001-v1:0",
    "eu.amazon.nova-pro-v1:0",
    "eu.amazon.nova-lite-v1:0",
  ]
}

variable "bedrock_active_model" {
  description = "Model live on first deploy. Later promotions change the SSM parameter, not this variable."
  type        = string
  default     = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
}

locals {
  # "eu.anthropic.claude-haiku..." -> "anthropic.claude-haiku..." (the foundation model behind the profile)
  bedrock_base_models = [for m in var.bedrock_models : replace(m, "/^(eu|us|apac|global)\\./", "")]

  # A cross region inference profile needs permission on the profile itself and on the foundation model
  # in each EU region it may route to.
  bedrock_model_arns = concat(
    [for m in var.bedrock_models : "arn:aws:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${m}"],
    [for m in local.bedrock_base_models : "arn:aws:bedrock:eu-*::foundation-model/${m}"],
  )
}

# The live model. Promoting a model after it passes the eval harness (finopsmind-eval) is one command:
#   aws ssm put-parameter --name /finopsmind/llm/active-model --value <model id> --overwrite
# The app re-reads it within a minute; IAM still refuses anything outside var.bedrock_models.
resource "aws_ssm_parameter" "active_model" {
  name  = "/${var.name}/llm/active-model"
  type  = "String"
  value = var.bedrock_active_model

  lifecycle {
    ignore_changes = [value] # promotions happen outside Terraform; do not roll them back on apply
    precondition {
      condition     = contains(var.bedrock_models, var.bedrock_active_model)
      error_message = "bedrock_active_model must be one of bedrock_models."
    }
  }
}

# Guardrail applied to every Converse call: blocks prompt injection and masks personal data in answers.
resource "aws_bedrock_guardrail" "finops" {
  name                      = "${var.name}-guardrail"
  blocked_input_messaging   = "This request was blocked by the FinOpsMind guardrail."
  blocked_outputs_messaging = "This answer was blocked by the FinOpsMind guardrail."

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
  }

  sensitive_information_policy_config {
    pii_entities_config {
      type   = "EMAIL"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "NAME"
      action = "ANONYMIZE"
    }
  }
}

resource "aws_bedrock_guardrail_version" "finops" {
  guardrail_arn = aws_bedrock_guardrail.finops.guardrail_arn
  description   = "Released with the application"
}

# Model invocation logging: every prompt and response lands in CloudWatch for audit.
# CloudTrail separately records who invoked which model and when.
resource "aws_cloudwatch_log_group" "bedrock" {
  name              = "/bedrock/${var.name}/invocations"
  retention_in_days = 90
}

data "aws_iam_policy_document" "bedrock_logging_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["bedrock.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "bedrock_logging" {
  name               = "${var.name}-bedrock-logging"
  assume_role_policy = data.aws_iam_policy_document.bedrock_logging_assume.json
}

resource "aws_iam_role_policy" "bedrock_logging" {
  role = aws_iam_role.bedrock_logging.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.bedrock.arn}:*"
    }]
  })
}

resource "aws_bedrock_model_invocation_logging_configuration" "this" {
  logging_config {
    text_data_delivery_enabled      = true
    image_data_delivery_enabled     = false
    embedding_data_delivery_enabled = false
    cloudwatch_config {
      log_group_name = aws_cloudwatch_log_group.bedrock.name
      role_arn       = aws_iam_role.bedrock_logging.arn
    }
  }
}

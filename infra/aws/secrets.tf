# ---------- Secrets in a separate security account ----------
#
# Secrets Manager is a regional service, not something that lives inside a VPC. The isolation boundary
# is therefore an AWS account, not a VPC: integration secrets live in a dedicated security account, are
# encrypted with a customer managed KMS key there, and are shared with exactly one principal (the
# workload's ECS task role), only when the request arrives through the workload VPC's Secrets Manager
# endpoint. The security team owns the key and the values; the workload team can read, never change.
#
# Secret VALUES are never in Terraform (they would end up in state). Terraform creates empty secrets;
# the security team sets values with the console or CLI, and rotation can be attached per secret.
#
# The RDS master password is the exception: RDS creates and rotates it in the workload account
# (manage_master_user_password in main.tf), so it never appears in Terraform, the image or this repo.

variable "security_account_role_arn" {
  description = "Role Terraform assumes in the security account, e.g. arn:aws:iam::<security acct>:role/terraform"
  type        = string
}

variable "rotation_lambda_arn" {
  description = "Optional rotation function in the security account; leave empty to rotate manually"
  type        = string
  default     = ""
}

provider "aws" {
  alias  = "security"
  region = var.region
  assume_role { role_arn = var.security_account_role_arn }
}

data "aws_caller_identity" "security" { provider = aws.security }

locals {
  # One secret per integration. env is the setting the app resolves (NAME, or NAME_SECRET_ARN).
  integration_secrets = {
    salesforce    = { env = "FINOPSMIND_SFDC_TOKEN", desc = "Salesforce OAuth access token" }
    oracle_fusion = { env = "FINOPSMIND_ORACLE_TOKEN", desc = "Oracle Fusion REST token" }
    s4hana        = { env = "FINOPSMIND_S4_TOKEN", desc = "SAP S/4HANA OData token" }
    alert_webhook = { env = "FINOPSMIND_ALERT_WEBHOOK", desc = "Teams or Slack incoming webhook URL" }
  }
  workload_readers = [aws_iam_role.task.arn]
}

data "aws_iam_policy_document" "secrets_key" {
  statement {
    sid       = "SecurityAccountAdministers"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.security.account_id}:root"]
    }
  }
  statement {
    sid       = "WorkloadTaskRoleDecryptsViaSecretsManagerOnly"
    actions   = ["kms:Decrypt"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = local.workload_readers
    }
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["secretsmanager.${var.region}.amazonaws.com"]
    }
  }
}

resource "aws_kms_key" "secrets" {
  provider            = aws.security
  description         = "${var.name} integration secrets"
  enable_key_rotation = true
  policy              = data.aws_iam_policy_document.secrets_key.json
}

resource "aws_kms_alias" "secrets" {
  provider      = aws.security
  name          = "alias/${var.name}-secrets"
  target_key_id = aws_kms_key.secrets.key_id
}

resource "aws_secretsmanager_secret" "integration" {
  for_each    = local.integration_secrets
  provider    = aws.security
  name        = "${var.name}/${each.key}"
  description = each.value.desc
  kms_key_id  = aws_kms_key.secrets.arn
}

data "aws_iam_policy_document" "secret_access" {
  statement {
    sid       = "TaskRoleReadsThroughWorkloadEndpoint"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = local.workload_readers
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceVpce"
      values   = [aws_vpc_endpoint.interface["secretsmanager"].id]
    }
  }
  statement {
    sid       = "NoWorkloadAccessFromAnywhereElse"
    effect    = "Deny"
    actions   = ["secretsmanager:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["*"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:PrincipalAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
    condition {
      test     = "StringNotEquals"
      variable = "aws:SourceVpce"
      values   = [aws_vpc_endpoint.interface["secretsmanager"].id]
    }
  }
}

resource "aws_secretsmanager_secret_policy" "integration" {
  for_each   = aws_secretsmanager_secret.integration
  provider   = aws.security
  secret_arn = each.value.arn
  policy     = data.aws_iam_policy_document.secret_access.json
}

resource "aws_secretsmanager_secret_rotation" "integration" {
  for_each            = var.rotation_lambda_arn == "" ? {} : aws_secretsmanager_secret.integration
  provider            = aws.security
  secret_id           = each.value.id
  rotation_lambda_arn = var.rotation_lambda_arn
  rotation_rules { automatically_after_days = 30 }
}

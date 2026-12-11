# ---------- IAM: the task role is the only identity the app has ----------
#
# Task role (the app's own identity): invoke approved Bedrock models, read its secrets and the active
# model parameter, read cost and inventory data. It has no write access to the estate; remediation in
# a live deployment would use a separate, narrowly scoped role behind the approval gate.
#
# Execution role (used by ECS itself): pull the image and write logs. It cannot read app secrets.

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "task" {
  name               = "${var.name}-task"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "task" {
  statement {
    sid = "InvokeApprovedModelsOnly"
    # The Converse API is authorised by bedrock:InvokeModel; there is no separate Converse action.
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = local.bedrock_model_arns
  }
  statement {
    sid       = "ApplyOurGuardrail"
    actions   = ["bedrock:ApplyGuardrail"]
    resources = [aws_bedrock_guardrail.finops.guardrail_arn]
  }
  statement {
    sid       = "ReadActiveModel"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.active_model.arn]
  }
  statement {
    sid     = "ReadOwnSecrets"
    actions = ["secretsmanager:GetSecretValue"]
    resources = concat(
      [for s in aws_secretsmanager_secret.integration : s.arn],
      [aws_db_instance.pg.master_user_secret[0].secret_arn],
    )
  }
  statement {
    sid       = "DecryptSecretsViaSecretsManagerOnly"
    actions   = ["kms:Decrypt"]
    resources = [aws_kms_key.secrets.arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["secretsmanager.${var.region}.amazonaws.com"]
    }
  }
  statement {
    sid = "ReadCostAndInventory"
    actions = ["ce:GetCostAndUsage", "ce:GetCostAndUsageWithResources",
    "ec2:Describe*", "cloudwatch:GetMetricStatistics"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "task" {
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

resource "aws_iam_role" "exec" {
  name               = "${var.name}-exec"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "exec" {
  role       = aws_iam_role.exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

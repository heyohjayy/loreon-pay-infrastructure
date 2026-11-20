# Terraform defines the production secret entries; passwords are initialized separately.
locals {
  production_data_secret_names = toset([
    "checkout-redis",
    "orders-db-admin",
    "orders-db",
    "orders-rabbitmq-admin",
    "orders-rabbitmq",
  ])
}

resource "aws_secretsmanager_secret" "production_data" {
  for_each = local.production_data_secret_names
  name     = "${var.cluster_name}/production/${each.key}"
}

# Each workload role can read only the production secrets it needs.
locals {
  production_data_secret_access = {
    orders-db = [
      aws_secretsmanager_secret.production_data["orders-db-admin"].arn,
      aws_secretsmanager_secret.production_data["orders-db"].arn,
    ]
    checkout-redis = [
      aws_secretsmanager_secret.production_data["checkout-redis"].arn,
    ]
    checkout = [
      aws_secretsmanager_secret.production_data["checkout-redis"].arn,
    ]
    orders = [
      aws_secretsmanager_secret.production_data["orders-db"].arn,
      aws_secretsmanager_secret.production_data["orders-rabbitmq"].arn,
    ]
    orders-rabbitmq-setup = [
      aws_secretsmanager_secret.production_data["orders-rabbitmq"].arn,
    ]
  }
}

resource "aws_iam_role" "production_data_secrets" {
  for_each           = local.production_data_secret_access
  name               = "${var.cluster_name}-production-${each.key}-secrets-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "production_data_secrets" {
  for_each = local.production_data_secret_access

  statement {
    actions   = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
    resources = each.value
  }
}

resource "aws_iam_role_policy" "production_data_secrets" {
  for_each = local.production_data_secret_access
  name     = "production-secret-access"
  role     = aws_iam_role.production_data_secrets[each.key].id
  policy   = data.aws_iam_policy_document.production_data_secrets[each.key].json
}

resource "aws_eks_pod_identity_association" "production_data_secrets" {
  for_each        = local.production_data_secret_access
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "production"
  service_account = each.key
  role_arn        = aws_iam_role.production_data_secrets[each.key].arn
}

# Terraform creates the RabbitMQ application secret entry, not its password.
resource "aws_secretsmanager_secret" "orders_rabbitmq_dev_app" {
  name                    = "${var.cluster_name}/dev/orders-rabbitmq"
  recovery_window_in_days = 0
}

# Each application can read only the secrets it needs. The setup service
# account can read the RabbitMQ application password, but not its AWS admin
# secret; the setup Job mounts the existing Kubernetes admin Secret instead.
locals {
  dev_application_secret_access = {
    catalog = [
      aws_secretsmanager_secret.catalog_dev.arn,
    ]
    checkout = [
      aws_secretsmanager_secret.checkout_redis_dev.arn,
    ]
    orders = [
      aws_secretsmanager_secret.orders_dev_app.arn,
      aws_secretsmanager_secret.orders_rabbitmq_dev_app.arn,
    ]
    orders-rabbitmq-setup = [
      aws_secretsmanager_secret.orders_rabbitmq_dev_app.arn,
    ]
  }
}

# Create one Pod Identity role for each service account in the map above.
resource "aws_iam_role" "dev_application_secrets" {
  for_each           = local.dev_application_secret_access
  name               = "${var.cluster_name}-dev-${each.key}-secrets-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

# Limit each role to reading its listed Secrets Manager entries.
data "aws_iam_policy_document" "dev_application_secrets" {
  for_each = local.dev_application_secret_access

  statement {
    actions   = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
    resources = each.value
  }
}

# Attach each generated policy to its matching role.
resource "aws_iam_role_policy" "dev_application_secrets" {
  for_each = local.dev_application_secret_access
  name     = "application-secret-access"
  role     = aws_iam_role.dev_application_secrets[each.key].id
  policy   = data.aws_iam_policy_document.dev_application_secrets[each.key].json
}

# Connect each dev Kubernetes service account to its AWS role.
resource "aws_eks_pod_identity_association" "dev_application_secrets" {
  for_each        = local.dev_application_secret_access
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "dev"
  service_account = each.key
  role_arn        = aws_iam_role.dev_application_secrets[each.key].arn
}

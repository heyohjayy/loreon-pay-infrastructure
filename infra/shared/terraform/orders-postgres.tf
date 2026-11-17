# The development orders database uses two separate secrets: one for the
# PostgreSQL administrator and one for the orders application's login.
# Secret values are populated outside Terraform and are not stored in state.
resource "aws_secretsmanager_secret" "orders_dev_admin" {
  name                    = "${var.cluster_name}/dev/orders-db-admin"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret" "orders_dev_app" {
  name                    = "${var.cluster_name}/dev/orders-db"
  recovery_window_in_days = 0
}

# The database pod reads its credentials through the existing EKS Secrets
# Store CSI provider. The application will receive its own separate access.
resource "aws_iam_role" "orders_db_dev" {
  name               = "${var.cluster_name}-dev-orders-db-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "orders_db_dev_secrets" {
  statement {
    actions = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
    resources = [
      aws_secretsmanager_secret.orders_dev_admin.arn,
      aws_secretsmanager_secret.orders_dev_app.arn,
    ]
  }
}

resource "aws_iam_role_policy" "orders_db_dev_secrets" {
  name   = "orders-db-secret-access"
  role   = aws_iam_role.orders_db_dev.id
  policy = data.aws_iam_policy_document.orders_db_dev_secrets.json
}

resource "aws_eks_pod_identity_association" "orders_db_dev" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "dev"
  service_account = "orders-db"
  role_arn        = aws_iam_role.orders_db_dev.arn
}

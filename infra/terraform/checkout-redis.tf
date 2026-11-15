# Terraform creates the secret entry, not its value, so the password is not
# stored in Terraform state. The value is initialized separately.
resource "aws_secretsmanager_secret" "checkout_redis_dev" {
  name                    = "${var.cluster_name}/dev/checkout-redis"
  recovery_window_in_days = 0
}

# Only the development Redis service account can read its password through
# the existing Secrets Store CSI provider and EKS Pod Identity.
resource "aws_iam_role" "checkout_redis_dev" {
  name               = "${var.cluster_name}-dev-checkout-redis-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "checkout_redis_dev_secret" {
  statement {
    actions   = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.checkout_redis_dev.arn]
  }
}

resource "aws_iam_role_policy" "checkout_redis_dev_secret" {
  name   = "checkout-redis-secret-access"
  role   = aws_iam_role.checkout_redis_dev.id
  policy = data.aws_iam_policy_document.checkout_redis_dev_secret.json
}

resource "aws_eks_pod_identity_association" "checkout_redis_dev" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "dev"
  service_account = "checkout-redis"
  role_arn        = aws_iam_role.checkout_redis_dev.arn
}

# Staging keeps its catalog login separate while sharing the non-production RDS instance.
resource "aws_secretsmanager_secret" "catalog_staging_qa" {
  name = "${var.cluster_name}/staging-qa/catalog-db"
}

# The staging catalog service account receives this role through Pod Identity.
resource "aws_iam_role" "catalog_staging_qa" {
  name               = "${var.cluster_name}-staging-qa-catalog-secrets-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "catalog_staging_qa" {
  statement {
    actions   = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.catalog_staging_qa.arn]
  }
}

resource "aws_iam_role_policy" "catalog_staging_qa" {
  name   = "catalog-secret-access"
  role   = aws_iam_role.catalog_staging_qa.id
  policy = data.aws_iam_policy_document.catalog_staging_qa.json
}

resource "aws_eks_pod_identity_association" "catalog_staging_qa" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "staging-qa"
  service_account = "catalog"
  role_arn        = aws_iam_role.catalog_staging_qa.arn
}

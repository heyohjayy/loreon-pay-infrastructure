resource "aws_dynamodb_table" "carts" {
  name         = "${var.cluster_name}-production-carts"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  attribute {
    name = "customerId"
    type = "S"
  }

  global_secondary_index {
    name            = "idx_global_customerId"
    projection_type = "ALL"
    key_schema {
      attribute_name = "customerId"
      key_type       = "HASH"
    }
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_iam_role" "carts" {
  name               = "${var.cluster_name}-production-carts-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "carts_dynamodb" {
  statement {
    actions = ["dynamodb:DescribeTable", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query"]
    resources = [
      aws_dynamodb_table.carts.arn,
      "${aws_dynamodb_table.carts.arn}/index/idx_global_customerId",
    ]
  }
}

resource "aws_iam_role_policy" "carts_dynamodb" {
  name   = "carts-dynamodb-access"
  role   = aws_iam_role.carts.id
  policy = data.aws_iam_policy_document.carts_dynamodb.json
}

resource "aws_eks_pod_identity_association" "carts" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "production"
  service_account = "carts"
  role_arn        = aws_iam_role.carts.arn
}

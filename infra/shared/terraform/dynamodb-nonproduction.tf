locals {
  nonproduction_cart_environments = toset(["dev", "staging-qa"])
}

resource "aws_dynamodb_table" "carts_nonproduction" {
  for_each     = local.nonproduction_cart_environments
  name         = "${var.cluster_name}-${each.key}-carts"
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

resource "aws_iam_role" "carts_nonproduction" {
  for_each           = local.nonproduction_cart_environments
  name               = "${var.cluster_name}-${each.key}-carts-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "carts_nonproduction_dynamodb" {
  for_each = local.nonproduction_cart_environments

  statement {
    actions = ["dynamodb:DescribeTable", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query"]
    resources = [
      aws_dynamodb_table.carts_nonproduction[each.key].arn,
      "${aws_dynamodb_table.carts_nonproduction[each.key].arn}/index/idx_global_customerId",
    ]
  }
}

resource "aws_iam_role_policy" "carts_nonproduction_dynamodb" {
  for_each = local.nonproduction_cart_environments
  name     = "carts-dynamodb-access"
  role     = aws_iam_role.carts_nonproduction[each.key].id
  policy   = data.aws_iam_policy_document.carts_nonproduction_dynamodb[each.key].json
}

resource "aws_eks_pod_identity_association" "carts_nonproduction" {
  for_each        = local.nonproduction_cart_environments
  cluster_name    = aws_eks_cluster.main.name
  namespace       = each.key
  service_account = "carts"
  role_arn        = aws_iam_role.carts_nonproduction[each.key].arn
}

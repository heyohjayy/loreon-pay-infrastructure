data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

resource "aws_cloudformation_stack" "karpenter" {
  name          = "${var.cluster_name}-karpenter"
  capabilities  = ["CAPABILITY_NAMED_IAM"]
  template_body = file("${path.module}/karpenter-cloudformation.yaml")
  parameters    = { ClusterName = var.cluster_name }
}

resource "aws_iam_role" "karpenter_controller" {
  name               = "${var.cluster_name}-karpenter-controller-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

resource "aws_iam_role_policy_attachment" "karpenter_controller" {
  for_each   = toset(["NodeLifecycle", "IAMIntegration", "EKSIntegration", "Interruption", "ResourceDiscovery"])
  role       = aws_iam_role.karpenter_controller.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/KarpenterController${each.key}Policy-${var.cluster_name}"
  depends_on = [aws_cloudformation_stack.karpenter]
}

resource "aws_eks_pod_identity_association" "karpenter" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "kube-system"
  service_account = "karpenter"
  role_arn        = aws_iam_role.karpenter_controller.arn
}

resource "aws_eks_access_entry" "karpenter_nodes" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:role/KarpenterNodeRole-${var.cluster_name}"
  type          = "EC2_LINUX"
  depends_on    = [aws_cloudformation_stack.karpenter]
}

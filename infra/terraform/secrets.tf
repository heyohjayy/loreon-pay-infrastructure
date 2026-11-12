resource "aws_eks_addon" "secrets_store" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "aws-secrets-store-csi-driver-provider"

  depends_on = [aws_eks_addon.pod_identity]
}

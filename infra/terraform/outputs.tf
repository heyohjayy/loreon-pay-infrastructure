output "vpc_id" {
  description = "VPC containing the cluster."
  value       = aws_vpc.main.id
}

output "cluster_name" {
  description = "EKS cluster name."
  value       = aws_eks_cluster.main.name
}

output "cluster_endpoint" {
  description = "Kubernetes API endpoint."
  value       = aws_eks_cluster.main.endpoint
}

output "private_subnet_ids" {
  description = "Private subnet IDs by availability zone."
  value       = { for zone, subnet in aws_subnet.private : zone => subnet.id }
}

output "catalog_dev_endpoint" {
  description = "Host and port for the development catalog database."
  value       = aws_db_instance.catalog_dev.endpoint
}

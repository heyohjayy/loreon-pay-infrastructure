resource "aws_secretsmanager_secret" "catalog_dev" {
  name                    = "${var.cluster_name}/dev/catalog-db"
  recovery_window_in_days = 0
}

# Terraform creates the development RabbitMQ administrator secret entry.
# Its value is initialized separately and is not stored in Terraform state.
resource "aws_secretsmanager_secret" "orders_rabbitmq_dev_admin" {
  name                    = "${var.cluster_name}/dev/orders-rabbitmq-admin"
  recovery_window_in_days = 0
}

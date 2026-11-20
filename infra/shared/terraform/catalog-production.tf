# Production uses a separate MariaDB instance and a standby in another AZ.
resource "aws_db_subnet_group" "catalog_production" {
  name       = "${var.cluster_name}-catalog-production"
  subnet_ids = [for subnet in aws_subnet.private : subnet.id]

  tags = { Name = "${var.cluster_name}-catalog-production" }
}

resource "aws_security_group" "catalog_production" {
  name        = "${var.cluster_name}-catalog-production-db"
  description = "MariaDB access from the EKS cluster security group"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "MariaDB from EKS nodes"
    from_port       = 3306
    to_port         = 3306
    protocol        = "tcp"
    security_groups = [aws_eks_cluster.main.vpc_config[0].cluster_security_group_id]
  }

  tags = { Name = "${var.cluster_name}-catalog-production-db" }
}

resource "aws_db_parameter_group" "catalog_production" {
  name   = "${var.cluster_name}-catalog-production-mariadb-10-11"
  family = "mariadb10.11"

  parameter {
    # RDS reports the enabled boolean as 1.
    name         = "require_secure_transport"
    value        = "1"
    apply_method = "immediate"
  }
}

resource "aws_db_instance" "catalog_production" {
  identifier                  = "${var.cluster_name}-production-catalog"
  engine                      = "mariadb"
  engine_version              = "10.11"
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "catalogdb"
  username                    = "catalog_admin"
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.catalog_production.name
  vpc_security_group_ids = [aws_security_group.catalog_production.id]
  parameter_group_name   = aws_db_parameter_group.catalog_production.name
  publicly_accessible    = false
  multi_az               = true

  auto_minor_version_upgrade = true
  backup_retention_period    = 7

  # Removing this database requires deliberately disabling protection and
  # retaining a final snapshot; change the snapshot name if it already exists.
  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.cluster_name}-production-catalog-final"
  delete_automated_backups  = false
}

# The catalog application password is initialized outside Terraform state.
resource "aws_secretsmanager_secret" "catalog_production" {
  name = "${var.cluster_name}/production/catalog-db"
}

resource "aws_iam_role" "catalog_production" {
  name               = "${var.cluster_name}-production-catalog-secrets-role"
  assume_role_policy = data.aws_iam_policy_document.ebs_assume_role.json
}

data "aws_iam_policy_document" "catalog_production" {
  statement {
    actions   = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.catalog_production.arn]
  }
}

resource "aws_iam_role_policy" "catalog_production" {
  name   = "catalog-secret-access"
  role   = aws_iam_role.catalog_production.id
  policy = data.aws_iam_policy_document.catalog_production.json
}

resource "aws_eks_pod_identity_association" "catalog_production" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "production"
  service_account = "catalog"
  role_arn        = aws_iam_role.catalog_production.arn
}

output "catalog_production_endpoint" {
  description = "Private production catalog database endpoint."
  value       = "${aws_db_instance.catalog_production.address}:${aws_db_instance.catalog_production.port}"
}

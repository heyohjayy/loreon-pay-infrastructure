# The catalog's development database runs in private subnets. This is a
# short-lived environment; production will need its own availability and
# data-retention settings.
resource "aws_db_subnet_group" "catalog_dev" {
  name       = "${var.cluster_name}-catalog-dev"
  subnet_ids = [for subnet in aws_subnet.private : subnet.id]

  tags = { Name = "${var.cluster_name}-catalog-dev" }
}

resource "aws_security_group" "catalog_dev" {
  name        = "${var.cluster_name}-catalog-dev-db"
  description = "MariaDB access from the EKS cluster security group"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "MariaDB from EKS nodes"
    from_port       = 3306
    to_port         = 3306
    protocol        = "tcp"
    security_groups = [aws_eks_cluster.main.vpc_config[0].cluster_security_group_id]
  }

  tags = { Name = "${var.cluster_name}-catalog-dev-db" }
}

resource "aws_db_parameter_group" "catalog_dev" {
  name   = "${var.cluster_name}-catalog-dev-mariadb-10-11"
  family = "mariadb10.11"

  parameter {
    # RDS reports the enabled boolean as 1; matching it avoids a recurring diff.
    name         = "require_secure_transport"
    value        = "1"
    apply_method = "immediate"
  }
}

resource "aws_db_instance" "catalog_dev" {
  identifier                  = "${var.cluster_name}-dev-catalog"
  engine                      = "mariadb"
  engine_version              = "10.11"
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "catalogdb"
  username                    = "catalog_admin"
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.catalog_dev.name
  vpc_security_group_ids = [aws_security_group.catalog_dev.id]
  parameter_group_name   = aws_db_parameter_group.catalog_dev.name
  publicly_accessible    = false
  multi_az               = false

  auto_minor_version_upgrade = true
  backup_retention_period    = 1

  # Teardown deliberately discards this development database and its backups.
  deletion_protection      = false
  skip_final_snapshot      = true
  delete_automated_backups = true
}

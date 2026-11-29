data "aws_ssm_parameter" "jenkins_ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

data "aws_iam_policy_document" "jenkins_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "jenkins" {
  name               = "${var.cluster_name}-jenkins-role"
  assume_role_policy = data.aws_iam_policy_document.jenkins_assume_role.json
}

resource "aws_iam_role_policy_attachment" "jenkins_ssm" {
  role       = aws_iam_role.jenkins.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# Let the agent obtain this cluster's endpoint and certificate for kubectl.
data "aws_iam_policy_document" "jenkins_eks_describe" {
  statement {
    actions   = ["eks:DescribeCluster"]
    resources = [aws_eks_cluster.main.arn]
  }
}

resource "aws_iam_role_policy" "jenkins_eks_describe" {
  name   = "${var.cluster_name}-jenkins-eks-describe"
  role   = aws_iam_role.jenkins.id
  policy = data.aws_iam_policy_document.jenkins_eks_describe.json
}

# Connect the Jenkins IAM role to the dev-only Kubernetes permissions.
resource "aws_eks_access_entry" "jenkins_dev" {
  cluster_name      = aws_eks_cluster.main.name
  principal_arn     = aws_iam_role.jenkins.arn
  kubernetes_groups = ["loreon-pay-jenkins-dev"]
  type              = "STANDARD"
}

resource "aws_iam_instance_profile" "jenkins" {
  name = "${var.cluster_name}-jenkins-profile"
  role = aws_iam_role.jenkins.name
}

resource "aws_security_group" "jenkins" {
  name        = "${var.cluster_name}-jenkins"
  description = "Outbound connectivity for the Jenkins host"
  vpc_id      = aws_vpc.main.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.cluster_name}-jenkins" }
}

# Allow the Jenkins host to reach the EKS private Kubernetes API over HTTPS.
resource "aws_vpc_security_group_ingress_rule" "jenkins_to_eks_api" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  referenced_security_group_id = aws_security_group.jenkins.id
  description                  = "Jenkins to EKS private API"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_instance" "jenkins" {
  ami                         = data.aws_ssm_parameter.jenkins_ami.value
  instance_type               = var.jenkins_instance_type
  subnet_id                   = aws_subnet.private[sort(keys(local.zones))[0]].id
  vpc_security_group_ids      = [aws_security_group.jenkins.id]
  iam_instance_profile        = aws_iam_instance_profile.jenkins.name
  associate_public_ip_address = false

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    encrypted             = true
    volume_type           = "gp3"
    volume_size           = var.jenkins_root_volume_gib
    delete_on_termination = true
  }

  lifecycle {
    ignore_changes = [ami]
  }

  depends_on = [aws_iam_role_policy_attachment.jenkins_ssm, aws_route_table_association.private]
  tags       = { Name = "${var.cluster_name}-jenkins" }
}

output "jenkins_instance_id" {
  description = "Jenkins host instance ID for Systems Manager access."
  value       = aws_instance.jenkins.id
}

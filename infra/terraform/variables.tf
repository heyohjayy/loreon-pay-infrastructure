variable "aws_region" {
  description = "AWS region for the infrastructure."
  type        = string
  default     = "eu-west-1"
}

variable "cluster_name" {
  description = "Name of the EKS cluster."
  type        = string
  default     = "loreon-pay"
}

variable "kubernetes_version" {
  description = "EKS Kubernetes minor version. Verify component compatibility before deployment."
  type        = string
  default     = "1.35"
}

variable "vpc_cidr" {
  description = "IPv4 address range for the VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "api_public_access_cidrs" {
  description = "IPv4 CIDR ranges permitted to reach the public Kubernetes API endpoint."
  type        = list(string)

  validation {
    condition     = length(var.api_public_access_cidrs) > 0 && alltrue([for cidr in var.api_public_access_cidrs : can(cidrnetmask(cidr)) && cidr != "0.0.0.0/0"])
    error_message = "Provide at least one restricted IPv4 CIDR; 0.0.0.0/0 is not permitted."
  }
}

variable "node_instance_type" {
  description = "Initial EC2 instance type for the three baseline workers; validate with load tests."
  type        = string
  default     = "m6i.xlarge"
}

variable "jenkins_instance_type" {
  description = "EC2 instance type for the Jenkins controller and build agent."
  type        = string
  default     = "t3.medium"
}

variable "jenkins_root_volume_gib" {
  description = "Size of the Jenkins host root volume in GiB."
  type        = number
  default     = 40
}

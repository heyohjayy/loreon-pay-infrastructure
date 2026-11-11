# Infrastructure

The infrastructure runs in AWS Europe (Ireland) and is managed with Terraform. It includes the network, an Amazon EKS cluster, storage components, and a DynamoDB table for the cart service.

## Network and cluster

One VPC spans three Availability Zones. Each zone has a public subnet, a private subnet, and a NAT gateway for outbound traffic from the private subnet. An internet gateway connects the public subnets to the internet.

The EKS cluster runs Kubernetes 1.35. Three managed node groups provide one `m6i.xlarge` worker in each zone. The workers run in private subnets. The Kubernetes API has private access enabled, and its public endpoint is restricted to configured IP addresses.

The EBS CSI driver provides the cluster with access to Amazon EBS volumes. The EKS Pod Identity agent and an IAM role provide the driver with its AWS permissions.

## Cart storage

The `loreon-pay-production-carts` DynamoDB table stores cart items. It uses on-demand billing, an index for customer lookups, and point-in-time recovery. A dedicated IAM role and EKS Pod Identity association grant the production cart service access to the table.

## Terraform files

| File | Purpose |
| --- | --- |
| [versions.tf](terraform/versions.tf) | Terraform and AWS provider configuration |
| [variables.tf](terraform/variables.tf) | Region, cluster, network, API access, and worker settings |
| [network.tf](terraform/network.tf) | VPC, subnets, gateways, IP addresses, and routing |
| [eks.tf](terraform/eks.tf) | EKS cluster, managed node groups, and their IAM roles |
| [storage.tf](terraform/storage.tf) | EBS CSI driver, Pod Identity agent, and storage permissions |
| [dynamodb.tf](terraform/dynamodb.tf) | Cart table, customer index, recovery settings, and workload access |
| [outputs.tf](terraform/outputs.tf) | Cluster, VPC, and subnet outputs |
| [.terraform.lock.hcl](terraform/.terraform.lock.hcl) | Locked provider version and checksums |

The [architecture document](../docs/ARCHITECTURE.md) describes the wider system and its application dependencies.

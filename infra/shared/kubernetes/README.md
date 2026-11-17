# Kubernetes

The [platform](platform/) directory contains the manifests for the cluster's namespaces, storage classes, and platform components.

## Namespaces

[namespaces.yaml](platform/namespaces.yaml) creates three namespaces: `dev`, `staging-qa`, and `production`. These organize workloads by environment, so development and testing can be carried out separately from production. Namespace separation can be reinforced with access controls and network policies configured for the workloads.

## Storage classes

[storage-class.yaml](platform/storage-class.yaml) defines two storage classes backed by encrypted Amazon EBS `gp3` volumes. A workload requests storage through a PersistentVolumeClaim (PVC); the EBS CSI driver provisions a volume for that claim.

Both classes use `WaitForFirstConsumer`. Kubernetes waits until a pod using the claim is scheduled before provisioning its volume, so the volume is created in the same Availability Zone as the pod. Both classes also allow volume expansion.

`loreon-gp3-database` is the default class for claims that do not specify a storage class. Its `Retain` policy keeps their volumes after the claims are deleted, so those volumes require manual cleanup when no longer needed.

| Storage class | Use | Reclaim policy |
| --- | --- | --- |
| `loreon-gp3-database` | Database volumes | `Retain` keeps the volume for manual recovery or cleanup when its claim is deleted. |
| `loreon-gp3-test` | Temporary test volumes | `Delete` removes the dynamically provisioned volume when its claim is deleted. |

Retaining a volume does not replace a backup. An EBS volume belongs to one Availability Zone; data recovery and availability also depend on the database's replication and backup configuration.

## Data services

The [development data directory](../../dev/kubernetes/data/) contains configurations for orders PostgreSQL, checkout Redis, and RabbitMQ, along with their credential setup scripts. The services use EBS storage. PostgreSQL and Redis read their passwords from AWS Secrets Manager through Pod Identity; RabbitMQ's operator reads its administrator credentials from a Kubernetes Secret initialized from Secrets Manager.

## Application configuration

The [shared apps directory](apps/) contains the application Deployments and Services. The [development configuration](../../dev/kubernetes/apps/) contains the dev overlay, service accounts, Secrets Manager mount definitions, and the RabbitMQ application-account setup Job. The matching IAM roles and Pod Identity associations are defined in [application-secrets-dev.tf](../terraform/application-secrets-dev.tf).

## Platform controllers

The [AWS Load Balancer Controller manifest](platform/controllers/load-balancer-controller.yaml) deploys the controller that manages AWS load balancers for Kubernetes Ingress resources. Its VPC ID is supplied when the manifest is applied.

The [Karpenter configuration](platform/controllers/karpenter-nodepool.yaml) defines the EC2NodeClass and NodePool used to provision additional workers. It selects On-Demand `m6i.xlarge` instances, with an 8-vCPU NodePool limit; the AMI and cluster security group are supplied when the manifest is applied.

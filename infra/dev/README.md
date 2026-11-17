# Development environment

This directory contains the Kubernetes configuration for the `dev` namespace.
The environment uses the shared EKS cluster and AWS resources defined in the
[shared Terraform configuration](../shared/terraform/).

| Directory | Purpose |
| --- | --- |
| [kubernetes/apps](kubernetes/apps/) | Defines application service accounts, Secrets Manager mounts, and the RabbitMQ application-user setup Job. |
| [kubernetes/apps/workloads](kubernetes/apps/workloads/) | Selects the dev namespace, published image digests, carts table, and application network policies. |
| [kubernetes/data](kubernetes/data/) | Contains the PostgreSQL, Redis, and RabbitMQ manifests and their credential setup scripts. |

The workload overlay uses the [shared application Deployments](../shared/kubernetes/apps/deployments/).
Catalog connects to Amazon RDS for MariaDB, carts uses DynamoDB, checkout uses
Redis, and orders uses PostgreSQL and RabbitMQ. The [application configuration
README](../shared/kubernetes/apps/README.md) explains the credential and RDS
certificate prerequisites. The [data services README](kubernetes/data/README.md)
describes the dev data manifests and scripts.

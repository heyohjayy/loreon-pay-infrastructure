# Development environment

This directory contains the Kubernetes configuration for the `dev` namespace.
The environment uses the shared EKS cluster and AWS resources defined in the
[shared Terraform configuration](../shared/terraform/).

| Path | Purpose |
| --- | --- |
| [kubernetes/apps](kubernetes/apps/) | Defines application service accounts, Secrets Manager mounts, and the RabbitMQ application-user setup Job. |
| [kubernetes/apps/workloads](kubernetes/apps/workloads/) | Selects the dev namespace, published image digests, carts table, and application network policies. |
| [ingress.yaml](kubernetes/apps/workloads/ingress.yaml) | Routes the public dev demonstration through an AWS Application Load Balancer to the UI Service. |
| [kubernetes/data](kubernetes/data/) | Contains the PostgreSQL, Redis, and RabbitMQ manifests and their credential setup scripts. |

The workload overlay uses the [shared application Deployments](../shared/kubernetes/apps/deployments/).
Catalog connects to Amazon RDS for MariaDB, carts uses DynamoDB, checkout uses
Redis, and orders uses PostgreSQL and RabbitMQ. The [application configuration
README](../shared/kubernetes/apps/README.md) explains the credential and RDS
certificate prerequisites. The [data services README](kubernetes/data/README.md)
describes the dev data manifests and scripts.

The Ingress is applied separately from the workload overlay. It routes the
merchant pages and assets to the UI, while paths without a matching rule receive
the load balancer's 404 response. The UI's `/utility` and `/proxy` routes are
not included in the public rules. The Documentation (`/info`) and
Infrastructure (`/topology`) pages remain accessible through the local
port-forward, but their footer links return 404 through the public load
balancer. The load balancer checks the UI's readiness endpoint directly on the
target pod.

The dev demonstration uses the AWS-provided load balancer address over HTTP
with synthetic data only. Trusted HTTPS, a domain, and a certificate require
separate production configuration.

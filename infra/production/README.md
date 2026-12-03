# Production environment

This directory contains the Kubernetes configuration for the `production`
namespace. Production shares the EKS cluster with dev and staging-QA and uses
the same verified application image digests with its own data and credentials.
Its AWS resources are defined in the [shared Terraform configuration](../shared/terraform/).

The catalog uses a separate, private Multi-AZ RDS for MariaDB instance. Carts
uses a production DynamoDB table, checkout uses Redis, and orders uses
PostgreSQL and RabbitMQ.

| File or path | Purpose |
| --- | --- |
| [catalog-production.tf](../shared/terraform/catalog-production.tf) | Defines the production catalog RDS instance, secret entry, and workload identity. |
| [production-data.tf](../shared/terraform/production-data.tf) | Defines data-service secret entries and workload identities. |
| [dynamodb.tf](../shared/terraform/dynamodb.tf) | Defines the production carts table and workload access. |
| [catalog-secret-access.yaml](kubernetes/apps/catalog-secret-access.yaml) | Defines the catalog service account and secret mount. |
| [application-secret-access.yaml](kubernetes/apps/application-secret-access.yaml) | Defines the other application service accounts and secret mounts. |
| [application kustomization](kubernetes/apps/kustomization.yaml) | Groups application access resources and starts the RabbitMQ application-user setup Job. |
| [rabbitmq-user-job.yaml](kubernetes/apps/rabbitmq-user-job.yaml) and [configure-rabbitmq-user.py](kubernetes/apps/configure-rabbitmq-user.py) | Configure the orders application's RabbitMQ account. |
| [catalog-rds-client.yaml](kubernetes/data/catalog-rds-client.yaml) and [initialize-catalog.py](kubernetes/data/initialize-catalog.py) | Prepare the catalog database, application login, and password using a temporary client pod. |
| [orders-db.yaml](kubernetes/data/orders-db.yaml) | Defines PostgreSQL, its storage, and secret mounts. |
| [checkout-redis.yaml](kubernetes/data/checkout-redis.yaml) | Defines Redis, its storage, and secret mount. |
| [orders-rabbitmq.yaml](kubernetes/data/orders-rabbitmq.yaml) | Defines the three RabbitMQ brokers and their storage. |
| [initialize-data-secrets.py](kubernetes/data/initialize-data-secrets.py) | Initializes the PostgreSQL, Redis, and RabbitMQ application passwords. |
| [initialize-rabbitmq-admin-secret.py](kubernetes/data/initialize-rabbitmq-admin-secret.py) | Prepares the RabbitMQ administrator secret. |
| [workloads](kubernetes/apps/workloads/) | Reuses the shared application Deployments and image digests with production settings, HPAs, network policies, and ServiceMonitors. |
| [monitoring configuration](../shared/kubernetes/platform/monitoring/) | Configures the shared Prometheus and Grafana stack and the production dashboard. |

## Deployment prerequisites

Review the shared Terraform plan before applying it. Initialize the data-service
passwords and RabbitMQ administrator secret before deploying PostgreSQL, Redis,
and RabbitMQ. Wait for RabbitMQ to become ready before applying the application
kustomization, because it starts the RabbitMQ account-setup Job.

Complete that Job and the catalog database setup before applying the workload
overlay. Catalog needs a `catalog-rds-config` ConfigMap containing the production
RDS endpoint and AWS regional CA bundle; the [application configuration](../shared/kubernetes/apps/README.md)
describes the certificate and credential requirements. The full workload overlay
also includes ServiceMonitors, so the Prometheus Operator CRDs must be installed
before applying it.

The production HPAs start with one to three replicas per application and a
70% CPU utilisation target. The controlled UI load test demonstrated scaling from one replica to two and back.
Placement during worker or zone failure and additional Karpenter capacity remain unverified. PostgreSQL and Redis each run a single replica; their
failover and recovery remain to be verified. Downstream consumption of RabbitMQ
order events has not been demonstrated.

For the current demonstration, the production UI is accessed through a local
port-forward. The public dev demonstration uses the separate dev Ingress.

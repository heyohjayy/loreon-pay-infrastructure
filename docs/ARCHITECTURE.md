# Architecture

This document describes the infrastructure, application services, data flow, and operational components for the single-cluster Loreon Pay architecture.

## Infrastructure

The architecture uses one VPC in `eu-west-1` (Ireland) across three Availability Zones. Each zone contains public and private subnets. The EKS worker nodes run in private subnets, with a NAT gateway in each zone providing outbound internet access. An internet-facing Application Load Balancer provides the entry point to the application.

AWS manages the EKS control plane. Three managed node groups provide one `m6i.xlarge` worker in each zone. The architecture separates `dev`, `staging-qa`, and `production` workloads into namespaces.

### Terraform provisioning

The following table describes the infrastructure managed through Terraform. The configuration is in the [Terraform directory](../infra/terraform/).

| Component | Configuration |
| --- | --- |
| Network | One VPC, public and private subnets across three AZs, an internet gateway, route tables, and one NAT gateway with an Elastic IP per AZ |
| EKS | One Kubernetes 1.35 cluster and three managed node groups, each with one `m6i.xlarge` worker in a separate AZ |
| Cluster access | Private Kubernetes API access and a public API endpoint restricted to configured IP addresses |
| Cluster storage | EBS CSI driver, EKS Pod Identity agent, and an IAM role for the driver |
| Cart storage | On-demand DynamoDB table, customer index, point-in-time recovery, and scoped workload access through EKS Pod Identity |
| Catalog storage | Development RDS for MariaDB definition with private network access, encrypted storage, and RDS-managed administrator credentials |
| Cluster networking | Amazon VPC CNI EKS add-on with Kubernetes network-policy support enabled |
| Secrets integration | AWS Secrets Store CSI driver and provider EKS add-on for mounting Secrets Manager values in workloads |
| Jenkins host | Private `t3.medium` EC2 instance, encrypted `gp3` root volume, security group, and IAM role for Systems Manager access |

_Infrastructure diagram_

## Application and data services

The application consists of five services and their data dependencies. The UI calls the catalog, carts, checkout, and orders services. Checkout sends activation requests to orders, which stores requests and publishes events. The application architecture diagram below shows these connections:

![Application services and dependencies](architecture.svg)

The diagram and table identify the dependency names and images supplied for local development. In the AWS deployment, the catalog uses Amazon RDS for MariaDB in place of the MariaDB container, and the cart service uses managed DynamoDB in place of the local DynamoDB container.

| Application service | Dependency name | Supplied image | Purpose |
| --- | --- | --- | --- |
| `catalog` | `catalog-db` | `mariadb:10.9` | Stores product catalogue data through the MySQL-compatible provider |
| `cart` — hostname `carts` | `carts-db` | `amazon/dynamodb-local:1.20.0` | Provides DynamoDB-compatible cart storage for the local application configuration |
| `checkout` | `checkout-redis` | `redis:6.0-alpine` | Stores checkout state |
| `orders` | `orders-db` | `postgres:16.1` | Stores submitted requests |
| `orders` | `rabbitmq` | `rabbitmq:3-management` | Handles order events |

## Persistence and availability

The target data architecture uses Amazon RDS for MariaDB and AWS DynamoDB alongside self-managed PostgreSQL, Redis, and RabbitMQ. The production design calls for persistent storage and service-specific replication and failover, with separate data and access permissions for production and non-production environments.

The development RDS definition uses a single Availability Zone for the short-lived test environment. Production is planned to use an RDS Multi-AZ DB instance, with a primary database and a standby in another Availability Zone; that production configuration and its failover remain to be implemented and verified.

RabbitMQ is planned to use quorum queues with three members across separate AZs to maintain a majority after the loss of one AZ. DynamoDB stores cart data across multiple AZs and has point-in-time recovery enabled. Backups and restoration procedures complement replication.

## Container builds and delivery

Jenkins runs in containers on a dedicated EC2 host. The pipeline builds the five application images from their Dockerfiles, runs tests and security checks, and publishes the images to Docker Hub using the source Git commit SHA as the release identifier.

The delivery flow is:

1. Retrieve the application revision from Git.
2. Run tests and security checks.
3. Build and publish the images to Docker Hub.
4. Deploy the release using Kubernetes manifests.
5. Check rollout readiness and verify the live application.
6. Record the source revision, image digests, and deployment configuration.

AWS Secrets Manager and workload identity provide access to credentials and AWS resources.

## Scaling and releases

Metrics Server supplies current CPU and memory usage to Kubernetes. Horizontal Pod Autoscaler (HPA) uses these metrics to adjust application replica counts. Karpenter provisions worker capacity for pods that cannot be scheduled on existing nodes. Resource requests, placement constraints, and disruption controls govern workload placement across AZs.

Application Deployments use rolling updates. Rollback selects a previous release by Git SHA and restores its recorded images and configuration. Schema changes remain compatible with the release retained for recovery.

## Monitoring

Prometheus collects application and cluster metrics, and Grafana presents them in dashboards. Alerts cover application availability, service health, data services, and resource capacity, with notifications sent to Slack.

> [!NOTE]
> The infrastructure and architecture choices stated above, the alternatives considered, and the trade-offs behind all decisions taken regarding the architecture used for this solution are explained in: [DECISIONS.md](../DECISIONS.md)  

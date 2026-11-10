# Architecture

[Return to the solution overview](../README.md)

Detailed infrastructure, application dependencies and operating requirements for the single multi-AZ EKS design.

## Infrastructure

Terraform will provision one VPC spanning three availability zones. Each zone will have public and private subnets. An internet-facing Application Load Balancer will route merchant traffic to the UI; application workers and internal services will run in private subnets.

AWS manages the EKS control plane separately from the worker nodes in our VPC. The workers in all three zones belong to the same cluster.

| Component | Design |
| --- | --- |
| Region | `eu-west-1` — Ireland |
| VPC | One VPC spanning three availability zones |
| Kubernetes | One EKS cluster, with workers in all three zones |
| Environments | Separate `dev`, `staging-qa` and `production` namespaces |
| Public entry point | HTTPS through an Application Load Balancer |
| Internal access | Private service endpoints, namespace access controls and enforced NetworkPolicies |
| Outbound access | Private workers need access to Docker Hub and external dependencies; the egress design must account for an AZ failure |
| Infrastructure management | Terraform |
| Application scaling | Horizontal Pod Autoscaler (HPA) |
| Worker-node scaling | Karpenter |

The infrastructure configuration is in the [Terraform directory](../infra/terraform/).

Worker sizes and baseline capacity will be selected from the application, database and monitoring resource requirements. Three workers, one per zone, are a starting layout to assess rather than a capacity guarantee. The remaining workers must have enough capacity to support the required service after a failure.

## Application and data services

The developer-supplied application diagram and service relationships remain unchanged.

![Application services and dependencies](architecture.svg)

The UI calls catalog, carts, checkout and orders. Checkout submits requests to orders. Orders stores submitted requests in PostgreSQL and publishes events through RabbitMQ. Redis stores checkout state, including the information collected during the merchant journey.

The following names and images come from the supplied Compose configuration. They identify the application dependencies; the list does not establish their production replication or support status.

| Application service | Dependency name | Supplied image | Purpose |
| --- | --- | --- | --- |
| `catalog` | `catalog-db` | `mariadb:10.9` | Product catalog, accessed through the application's MySQL-compatible provider |
| `cart` — hostname `carts` | `carts-db` | `amazon/dynamodb-local:1.20.0` | Cart storage through the DynamoDB API |
| `checkout` | `checkout-redis` | `redis:6.0-alpine` | Checkout state |
| `orders` | `orders-db` | `postgres:16.1` | Submitted requests |
| `orders` | `rabbitmq` | `rabbitmq:3-management` | Order events |

The `carts-db` container is used for local verification. In AWS, the cart service will connect to managed DynamoDB instead. The other internal service endpoint names will be preserved. Image-version and compatibility changes will be reviewed and validated before deployment.

## Persistence and availability

MariaDB, PostgreSQL, Redis and RabbitMQ will run as self-managed containerized services. Their deployment requires persistent storage, replication, failover handling and backups. Each database or broker instance will have its own appropriate storage; increasing a replica count does not safely create a replicated database.

Database-specific controllers and replication mechanisms will be selected for compatibility with the supplied engines. The design must cover leader selection, client reconnection, recovery of failed replicas, upgrades and restoration from backup. Application autoscaling does not manage these database operations.

RabbitMQ will use replicated quorum queues. Three queue members placed in three separate AZs can retain a majority when one AZ is lost. The deployment must enforce that placement. The existing orders queue declaration also needs a reviewed change to support durable quorum queues; adding broker replicas alone is insufficient.

Cart storage will use managed AWS DynamoDB in `eu-west-1`. Terraform will create the table, and the cart workload will receive access through a scoped AWS role. Deployment configuration will supply the table name and region, omit the local endpoint override and dummy credentials, and disable application-managed table creation. DynamoDB provides replication across AZs; backup and recovery settings will be configured and tested separately.

Production data, credentials and access permissions will be separated from non-production environments. Backup restoration and application failover will be tested independently: replication does not replace backups.

## Container builds and delivery

Jenkins will build the five application images from their existing Dockerfiles, run the selected tests and security checks, and publish images to Docker Hub tagged with the source Git commit SHA. Each release will record the image digests and deployment configuration. Published release tags will not be overwritten.

The delivery flow will be:

1. Retrieve the application revision from Git.
2. Run the required tests and security checks.
3. Build and publish the application images to Docker Hub.
4. Deploy the release through ordinary Kubernetes manifests.
5. Wait for rollout readiness and verify the merchant journey.
6. Record the deployed source revision and image digests.

Jenkins will run from a container image. Its hosting arrangement and build-agent layout will be selected separately; the dedicated EC2 host in the preliminary network sketch is a proposal, not a provisioned resource.

Credentials will be supplied through the selected secret-management and workload-identity mechanisms, rather than committed to source control or embedded in images.

## Scaling and releases

Horizontal Pod Autoscaler (HPA) will adjust application replica counts. Karpenter will supply additional worker-node capacity when required. Placement constraints, resource requests and disruption controls will protect the required distribution across AZs.

Application Deployments will use rolling updates. The Jenkins rollback workflow will select a previous release by Git SHA and restore its recorded images and configuration. Kubernetes will replace the application pods through another rolling update. Rollback will reuse the published Docker Hub images rather than rebuild an old commit. Rolling updates alone do not detect every bad release or trigger an automatic rollback.

Release recovery must include functional verification and be timed against the five-minute rollback requirement. Application rollback does not reverse database migrations, so schema changes must remain compatible with the release retained for recovery.

## Monitoring

Prometheus will collect application and infrastructure metrics, and Grafana will provide dashboards. Alerting will cover actionable failures and include a tested notification destination. A healthy dashboard or a Running pod is not sufficient evidence that a merchant can complete a request.

## Infrastructure diagram

_Delineo infrastructure diagram._

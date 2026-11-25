# Infrastructure

The infrastructure runs in AWS Europe (Ireland). Terraform manages the network, EKS cluster, Jenkins host, DynamoDB table, and permissions for cluster controllers. Kubernetes manifests define the environment namespaces, storage classes, and platform components.

## Infrastructure directories

- [Shared Terraform configuration](shared/terraform/) contains the single Terraform working configuration for the cluster and its environment-specific AWS resources.
- [Shared Kubernetes configuration](shared/kubernetes/) contains the reusable application manifests, namespaces, storage classes, and platform controllers.
- [Development configuration](dev/) contains the dev application access, workload overlay, and data-service manifests.
- [Staging and QA configuration](staging-qa/) contains the staging application settings and data-service setup.
- [Production configuration](production/) contains the production workload overlay and data-service setup.
- [Infrastructure tests](tests/) contains the test manifests, scripts, and Terraform examples.

## Network and cluster

One VPC spans three Availability Zones. Each zone has a public subnet, a private subnet, and a NAT gateway for outbound traffic from the private subnet. An internet gateway connects the public subnets to the internet.

The EKS cluster runs Kubernetes 1.35. Three managed node groups provide one `m6i.xlarge` worker in each zone. The workers run in private subnets. The Kubernetes API has private access enabled, and its public endpoint is restricted to configured IP addresses.

The EBS CSI driver provides the cluster with access to Amazon EBS volumes. The EKS Pod Identity agent and an IAM role provide the driver with its AWS permissions.

The Amazon VPC CNI add-on provides pod networking and supports Kubernetes network policies. The AWS Secrets Store CSI provider gives workloads access to values stored in AWS Secrets Manager using workload-specific permissions.

The Metrics Server add-on supplies current pod and node CPU and memory usage to Kubernetes. Horizontal Pod Autoscalers use these readings to adjust application replica counts.

The [monitoring Helm values](shared/kubernetes/platform/monitoring/values.yaml) configure Prometheus, Grafana, Alertmanager, and cluster metrics collectors in the shared `monitoring` namespace. Prometheus and Grafana use private Services and demonstration storage volumes. The production overlay defines application and RabbitMQ ServiceMonitors and an application ingress policy. The [alert values](shared/kubernetes/platform/monitoring/alerts-values.yaml) route selected production and shared-cluster alerts to Slack `#loreon-pay-monitoring`.

> [!NOTE]
> Prometheus is configured for up to **32 days** of metric retention, with a **20 GiB retention size limit** and a **25 GiB gp3 EBS volume**. The size limit can shorten the retained history. At the AWS Ireland gp3 list price when last checked, the volume’s estimated storage cost was **$2.20 per month**. Charges depend on the time provisioned, current pricing, credits, discounts and taxes.

The [production dashboard configuration](shared/kubernetes/platform/monitoring/dashboards/) defines a Grafana dashboard for UI traffic and response times, pod readiness, worker resources, and RabbitMQ queue metrics. PostgreSQL, Redis, RDS, and DynamoDB internals are not included.

## Kubernetes environments and storage

The `dev`, `staging-qa`, and `production` namespaces organize workloads by environment. The [namespace manifest](shared/kubernetes/platform/namespaces.yaml) defines all three.

The [StorageClass manifest](shared/kubernetes/platform/storage-class.yaml) defines two encrypted `gp3` storage classes:

| StorageClass | Purpose | Reclaim policy |
| --- | --- | --- |
| `loreon-gp3-database` | Database volumes | `Retain` preserves the volume for manual handling when its claim is deleted. |
| `loreon-gp3-test` | Temporary test volumes | `Delete` removes the volume when its claim is deleted. |

Both use `WaitForFirstConsumer`, allowing Kubernetes to provision the volume in a suitable Availability Zone when a pod is scheduled. `loreon-gp3-database` is the default for claims that do not specify a storage class; its retained volumes require manual cleanup when no longer needed.

The production catalog configuration defines a separate Multi-AZ RDS instance with seven days of automated backups and deletion protection. Removal requires disabling that protection and retaining a final snapshot. The PostgreSQL and Redis manifests each use one replica; their recovery and failover have not been verified.

## Jenkins host

Jenkins runs on a dedicated `t3.medium` EC2 instance in a private subnet. The host has an encrypted root volume and an IAM role for AWS Systems Manager access. The instance has no public IP address; Session Manager provides access to the host.

## Cart storage

Separate DynamoDB tables store cart items for `dev`, `staging-qa`, and `production`. Each table uses on-demand billing, an index for customer lookups, and point-in-time recovery. Each environment has its own IAM role and EKS Pod Identity association, granting its `carts` service account access to that environment's table.

## Terraform files

| File | Purpose |
| --- | --- |
| [versions.tf](shared/terraform/versions.tf) | Terraform and AWS provider configuration |
| [variables.tf](shared/terraform/variables.tf) | Region, cluster, network, API access, and worker settings |
| [network.tf](shared/terraform/network.tf) | VPC, subnets, gateways, IP addresses, and routing |
| [eks.tf](shared/terraform/eks.tf) | EKS cluster, managed node groups, and their IAM roles |
| [storage.tf](shared/terraform/storage.tf) | EBS CSI driver, Pod Identity agent, and storage permissions |
| [network-policy.tf](shared/terraform/network-policy.tf) | VPC CNI add-on and network-policy support |
| [secrets.tf](shared/terraform/secrets.tf) | AWS Secrets Store CSI provider add-on |
| [catalog-secrets.tf](shared/terraform/catalog-secrets.tf) | Secrets Manager entry for the development catalog database credentials |
| [catalog-staging-qa.tf](shared/terraform/catalog-staging-qa.tf) | Staging catalog secret and workload identity for the shared non-production RDS instance |
| [catalog-production.tf](shared/terraform/catalog-production.tf) | Separate Multi-AZ production catalog database, secret entry, and workload identity |
| [staging-qa-data.tf](shared/terraform/staging-qa-data.tf) | Staging data-service secret entries and workload identities |
| [production-data.tf](shared/terraform/production-data.tf) | Production data-service secret entries and workload identities |
| [catalog-rds.tf](shared/terraform/catalog-rds.tf) | Development catalog database, its private network access, and TLS settings |
| [orders-postgres.tf](shared/terraform/orders-postgres.tf) | Development orders database secrets and Pod Identity access |
| [checkout-redis.tf](shared/terraform/checkout-redis.tf) | Development checkout Redis secret and Pod Identity access |
| [orders-rabbitmq.tf](shared/terraform/orders-rabbitmq.tf) | Secrets Manager entry for the development RabbitMQ administrator |
| [application-secrets-dev.tf](shared/terraform/application-secrets-dev.tf) | Development RabbitMQ application secret entry and application Pod Identity permissions |
| [metrics-server.tf](shared/terraform/metrics-server.tf) | Metrics Server add-on for Kubernetes resource metrics and HPA |
| [dynamodb.tf](shared/terraform/dynamodb.tf) | Cart table, customer index, recovery settings, and workload access |
| [dynamodb-nonproduction.tf](shared/terraform/dynamodb-nonproduction.tf) | Separate development and staging cart tables and workload access |
| [jenkins.tf](shared/terraform/jenkins.tf) | Jenkins EC2 host, security group, and Systems Manager access |
| [load-balancer-controller.tf](shared/terraform/load-balancer-controller.tf) | IAM permissions and Pod Identity for the AWS Load Balancer Controller |
| [karpenter.tf](shared/terraform/karpenter.tf) | Karpenter AWS resources, controller permissions, Pod Identity, and node access |
| [outputs.tf](shared/terraform/outputs.tf) | Cluster, VPC, and subnet outputs |
| [.terraform.lock.hcl](shared/terraform/.terraform.lock.hcl) | Locked provider version and checksums |

The [architecture document](../docs/ARCHITECTURE.md) describes the wider system and its application dependencies.

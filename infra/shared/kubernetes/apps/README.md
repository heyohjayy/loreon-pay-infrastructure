# Application configuration

The [deployments](deployments/) directory contains the five application
Deployments, their internal Services, and the UI service account. The
[dev workloads overlay](../../../dev/kubernetes/apps/workloads/) selects the development namespace,
configuration, network policies, and published image digests. Render an
environment overlay rather than applying the shared manifests directly:
their image names are placeholders.

| Workload file | Purpose |
| --- | --- |
| [ui.yaml](deployments/ui.yaml) | Runs the UI and connects it to the four internal application Services. |
| [catalog.yaml](deployments/catalog.yaml) | Connects catalog to RDS with a mounted password and CA bundle. |
| [carts.yaml](deployments/carts.yaml) | Connects carts to the environment's DynamoDB table using Pod Identity. |
| [checkout.yaml](deployments/checkout.yaml) | Connects checkout to Redis and orders. |
| [orders.yaml](deployments/orders.yaml) | Connects orders to PostgreSQL and RabbitMQ using mounted passwords. |
| [Shared kustomization](deployments/kustomization.yaml) | Groups the application manifests for an environment overlay. |
| [Dev kustomization](../../../dev/kubernetes/apps/workloads/kustomization.yaml) | Pins the dev images and supplies the region and dev carts table name. |
| [Staging kustomization](../../../staging-qa/kubernetes/apps/workloads/kustomization.yaml) | Reuses the verified images with the staging catalog and carts settings. |
| [Production kustomization](../../../production/kubernetes/apps/workloads/kustomization.yaml) | Reuses the verified images with the production catalog and carts settings. |
| [Production application metrics](../../../production/kubernetes/apps/workloads/application-metrics.yaml) | Discovers the five application metrics endpoints and permits the monitoring Prometheus pod to reach the backends. |
| [network-policies.yaml](../../../dev/kubernetes/apps/workloads/network-policies.yaml) | Defines the permitted UI-to-backend and checkout-to-orders ingress paths. |

Each Deployment starts with one replica and the resource requests and limits
from the supplied charts. Startup, readiness, and liveness probes use the
applications' health endpoints. Rolling updates allow one new pod before the
old pod is removed.

For this portfolio demonstration, the production overlay includes an
[HPA configuration](../../../production/kubernetes/apps/workloads/horizontal-pod-autoscalers.yaml)
for each application. It starts with one to three replicas and a 70% CPU
utilization target; these values require load testing. Dev and staging-QA retain
their fixed replica settings to keep the demonstration within the project scope.
One replica does not provide high availability, and HPA alone does not ensure
replicas are distributed across Availability Zones. The production overlay
prefers spreading each application's replicas across zones when scheduling;
this preference does not guarantee placement or create extra replicas.

The production metrics configuration excludes the catalog HTTP request counter
because its `url` label contains the full request URL, including query strings.
Normalize that label before collecting the counter. Other exposed catalog metrics
remain available to scrape.

The production overlay also defines a RabbitMQ ServiceMonitor for broker health,
per-queue message counts, and consumer counts.

## Application credential access

The [dev credential configuration](../../../dev/kubernetes/apps/) defines the application service
accounts and Secrets Store CSI mounts. [Terraform](../../terraform/application-secrets-dev.tf)
defines an EKS Pod Identity role for each application that reads Secrets
Manager. The `carts` account uses its existing DynamoDB role instead. No
password is stored in these manifests or Terraform.

| Dev file | Purpose |
| --- | --- |
| [secret-access.yaml](../../../dev/kubernetes/apps/secret-access.yaml) | Defines the service accounts and the Secrets Manager values each workload can mount as files. |
| [initialize-rabbitmq-app-secret.py](../../../dev/kubernetes/apps/initialize-rabbitmq-app-secret.py) | Initializes the orders RabbitMQ application password in an empty Secrets Manager entry and preserves an existing password. |
| [configure-rabbitmq-user.py](../../../dev/kubernetes/apps/configure-rabbitmq-user.py) | Creates or checks the orders RabbitMQ login and sets its queue and exchange permissions. The setup Job runs this script. |
| [rabbitmq-user-job.yaml](../../../dev/kubernetes/apps/rabbitmq-user-job.yaml) | Defines the Kubernetes Job that runs the setup script with the administrator and application passwords mounted separately. |
| [kustomization.yaml](../../../dev/kubernetes/apps/kustomization.yaml) | Groups the access resources and Job, and packages the setup script in a ConfigMap. |

| Workload | Service account | Secret access |
| --- | --- | --- |
| Catalog | `catalog` | Catalog application credentials |
| Checkout | `checkout` | Redis password |
| Orders | `orders` | PostgreSQL and RabbitMQ application passwords |
| RabbitMQ account setup Job | `orders-rabbitmq-setup` | RabbitMQ application password |

The RabbitMQ setup Job also mounts the existing Kubernetes administrator
Secret. It creates the `orders-app` account without an administrator tag and
restricts it to the orders exchange and queue. On a repeat run it checks an
existing account's password instead of silently rotating it. Its management
connection uses HTTP through the internal dev service.

For a fresh dev setup, create the Terraform secret entry and Pod Identity
associations first, initialize the application password with
`initialize-rabbitmq-app-secret.py`, and then apply the dev configuration.
The Job needs the existing RabbitMQ administrator Kubernetes Secret and a
running broker. It does not rotate an existing application account password.
Applying the Kustomization also creates the Job, which starts the account setup;
it is not only a collection of secret-mount definitions.

For application Deployments, mount the matching `SecretProviderClass` as a
read-only CSI volume. Catalog reads the `catalogpassword` file through
`LOREONPAY_CATALOG_PERSISTENCE_PASSWORD_FILE` and reads the RDS CA bundle through
`LOREONPAY_CATALOG_PERSISTENCE_TLS_CA_FILE`. Checkout reads the `redispassword`
file through `LOREONPAY_CHECKOUT_PERSISTENCE_REDIS_PASSWORD_FILE`. Orders can
import the two mounted files with Spring Boot's `SPRING_CONFIG_IMPORT` setting,
using `configtree:` and the mounted directory. The deployments also supply the
appropriate service endpoints and non-secret provider settings.

The RDS CA bundle is public trust material. Supply the AWS `eu-west-1` bundle
to the catalog deployment and use the RDS endpoint hostname, so TLS can verify
the server's identity. In dev, the separate `catalog-rds-config` ConfigMap
must contain an `endpoint` key with the Terraform `catalog_dev_endpoint`
output, including port `3306`, and a `ca.pem` key containing the
[AWS regional RDS CA bundle](https://truststore.pki.rds.amazonaws.com/eu-west-1/eu-west-1-bundle.pem).
It contains no passwords. Create it before deploying catalog; after changing
the endpoint or CA bundle, restart catalog so it reads the new settings.

Initialize the orders RabbitMQ application secret and complete the existing
account-setup Job before starting the orders Deployment. The workload overlay
is separate from the credential Kustomization so applying one does not
implicitly start the other. Staging and production can reuse the shared
deployment manifests and image digests with their own environment-specific
data connections and credentials.

## Networking and health checks

The dev policies select the four backend application pods and allow ingress
from UI pods in the same namespace; a second policy allows checkout to call
orders. Network policies are additive, so other policies can allow additional
traffic. The UI, data-service pods, and outbound traffic are not restricted by
these policies. DNS, the AWS Pod Identity agent, DynamoDB, and database
connections must also be checked against any other policies present in the
cluster. The UI's external ALB access is configured separately. The production
overlay adds an ingress policy for Prometheus in the monitoring namespace;
dev and staging application metrics do not have that policy.

The UI includes `/utility` endpoints that can stress or shut down the service.
Restrict access to those endpoints before exposing the UI publicly.

The health endpoints indicate application availability; they do not prove the
full merchant journey or every data-service connection. Verify those during
the dev deployment. Dev Redis and RabbitMQ use unencrypted connections, and
the PostgreSQL connection is not configured for certificate verification.
Production requires reviewed credentials, encrypted connections, environment
isolation, and its own configuration.

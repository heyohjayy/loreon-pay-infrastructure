# Application credential access

The [dev](dev/) configuration defines the application service accounts and
Secrets Store CSI mounts. [Terraform](../../terraform/application-secrets-dev.tf)
defines an EKS Pod Identity role for each application that reads Secrets
Manager. The `carts` account uses its existing DynamoDB role instead. No
password is stored in these manifests or Terraform.

| Dev file | Purpose |
| --- | --- |
| [secret-access.yaml](dev/secret-access.yaml) | Defines the service accounts and the Secrets Manager values each workload can mount as files. |
| [initialize-rabbitmq-app-secret.py](dev/initialize-rabbitmq-app-secret.py) | Initializes the orders RabbitMQ application password in an empty Secrets Manager entry and preserves an existing password. |
| [configure-rabbitmq-user.py](dev/configure-rabbitmq-user.py) | Creates or checks the orders RabbitMQ login and sets its queue and exchange permissions. The setup Job runs this script. |
| [rabbitmq-user-job.yaml](dev/rabbitmq-user-job.yaml) | Defines the Kubernetes Job that runs the setup script with the administrator and application passwords mounted separately. |
| [kustomization.yaml](dev/kustomization.yaml) | Groups the access resources and Job, and packages the setup script in a ConfigMap. |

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
the server's identity. Production requires its own reviewed credentials,
network encryption, and environment configuration.

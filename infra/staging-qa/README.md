# Staging and QA environment

The staging catalog uses the existing non-production RDS instance with its own
database, `catalogdb_staging_qa`, and application login, `catalog_staging`.
It uses the same catalog image digest verified in dev and verifies the RDS
certificate and hostname. Dev and staging share the RDS instance's capacity and
availability; production uses a separate Multi-AZ catalog instance, data resources and workload access.

| File | Purpose |
| --- | --- |
| [catalog-staging-qa.tf](../shared/terraform/catalog-staging-qa.tf) | Defines the staging catalog secret, IAM access, and Pod Identity association. |
| [staging-qa-data.tf](../shared/terraform/staging-qa-data.tf) | Defines the staging data-service secret entries and workload identities. |
| [catalog-secret-access.yaml](kubernetes/apps/catalog-secret-access.yaml) | Defines the staging catalog service account and secret mount. |
| [application-secret-access.yaml](kubernetes/apps/application-secret-access.yaml) | Defines the other application service accounts and secret mounts. |
| [application kustomization](kubernetes/apps/kustomization.yaml) | Groups application access resources and starts the RabbitMQ account setup Job when applied. |
| [rabbitmq-user-job.yaml](kubernetes/apps/rabbitmq-user-job.yaml) | Runs the staging orders RabbitMQ account setup. |
| [configure-rabbitmq-user.py](kubernetes/apps/configure-rabbitmq-user.py) | Creates or checks the staging orders RabbitMQ login and permissions. |
| [catalog-rds-client.yaml](kubernetes/data/catalog-rds-client.yaml) | Runs a temporary MariaDB client for catalog setup. |
| [initialize-catalog.py](kubernetes/data/initialize-catalog.py) | Initializes the staging secret and configures its database and login without printing passwords. |
| [orders-db.yaml](kubernetes/data/orders-db.yaml) | Defines staging PostgreSQL, its storage, and secret mounts. |
| [checkout-redis.yaml](kubernetes/data/checkout-redis.yaml) | Defines staging Redis 6.0, its storage, and secret mount. |
| [orders-rabbitmq.yaml](kubernetes/data/orders-rabbitmq.yaml) | Defines the three staging RabbitMQ brokers and their storage. |
| [initialize-data-secrets.py](kubernetes/data/initialize-data-secrets.py) | Initializes staging PostgreSQL, Redis, and RabbitMQ application passwords while preserving existing values. |
| [initialize-rabbitmq-admin-secret.py](kubernetes/data/initialize-rabbitmq-admin-secret.py) | Prepares the RabbitMQ administrator secret for the staging broker. |
| [workloads](kubernetes/apps/workloads/) | Reuses the shared application Deployments and verified image digests with staging settings. |

Review the Terraform plan before creating the staging secret entries and Pod
Identity associations. Initialize the staging passwords and RabbitMQ
administrator secret before deploying the staging data services. The separate
PostgreSQL and Redis instances each request one 5 GiB volume; the three
RabbitMQ brokers request one 5 GiB volume each. These workloads consume additional
storage and cluster capacity.

Wait for RabbitMQ to be ready before applying the application kustomization:
it also starts the RabbitMQ application-user setup Job. Before applying the
workload overlay, complete that Job and create the `catalog-rds-config` ConfigMap.
The overlay includes all five applications, so they need their staging
dependencies before it is deployed. The catalog ConfigMap requires the existing
RDS endpoint and the AWS regional CA bundle, as described in the
[application configuration](../shared/kubernetes/apps/README.md).

The catalog setup script requires a ready client pod with the AWS `eu-west-1`
RDS CA bundle at `/tmp/rds-ca.pem`, the Terraform-created staging secret entry,
and an AWS profile with access to the RDS administrator secret. The client pod
mounts the CA from the staging `catalog-rds-config` ConfigMap. It initializes
an empty staging secret once and preserves an existing password. It grants the
staging account access to the staging database without changing the dev login.
If the staging account already exists, review its existing grants: the script
does not remove privileges that were granted previously.
If setup fails, the staging secret, database, or login may already exist; review
the failure before retrying. The script checks the Kubernetes context before
sending credentials to the client pod and uses verified TLS to connect to RDS.

# Infrastructure tests

These files provide repeatable checks for cluster capabilities and data service connectivity. The catalog script also configures the development database login.

## Kubernetes

The [k8s](k8s/) directory contains test manifests and the catalog setup and test script:

| File | Purpose |
| --- | --- |
| [storage-test.yaml](k8s/storage-test.yaml) | Creates a pod and claim to check EBS provisioning and data persistence after a pod is replaced. |
| [identity-test.yaml](k8s/identity-test.yaml) | Runs an AWS CLI pod with a test service account to check its Pod Identity role. |
| [secrets-test.yaml](k8s/secrets-test.yaml) | Checks that a pod can mount a test value from AWS Secrets Manager. |
| [network-policy-test.yaml](k8s/network-policy-test.yaml) | Creates a client and server for a connectivity test. |
| [network-policy-deny.yaml](k8s/network-policy-deny.yaml) | Blocks ingress to the test server to check that network policies are enforced. |
| [karpenter-scale-test.yaml](k8s/karpenter-scale-test.yaml) | Requests a Karpenter-managed node to check node provisioning and cleanup. |
| [monitoring-alert-test.yaml](k8s/monitoring-alert-test.yaml) | Creates a short-lived production test pod that exits with an error to check failed-pod alerts and Slack notifications. |
| [catalog-rds-client.yaml](k8s/catalog-rds-client.yaml) | Provides a temporary MariaDB client pod for checking the dev catalog database. |
| [catalog-rds-test.ps1](k8s/catalog-rds-test.ps1) | Configures the dev catalog application's database login and runs a temporary read/write test over TLS. |
| [catalog-rds-test.py](k8s/catalog-rds-test.py) | Provides the same catalog setup and TLS test for a Python-based workflow. |
| [rabbitmq-quorum-test.yaml](k8s/rabbitmq-quorum-test.yaml) | Runs a temporary dev check of a three-member quorum queue and message delivery. |

## Terraform

The [terraform](terraform/) directory contains example configurations for the temporary IAM roles and Pod Identity associations used by the identity and secrets tests. The secrets example also creates a test secret. Copy an example into the [Terraform root](../shared/terraform/) when running its test, review the plan, and remove it when cleaning up.

## Controlled UI load test

The [UI load generator](python/hpa_ui_load_test.py) sends bounded synthetic GET requests through a local port-forward. Its baseline profile targets up to five requests per second; the `ramp-50` profile increases from 10 to 25 and then 50 requests per second. It stops on a failed request or sustained slow responses and saves its result locally in `.local-notes/`. A port-forward selects one pod, so this does not measure load-balanced service capacity. Obtain approval for production load and any possible additional worker cost before running it.

## Local script checks

[test_staging_catalog_setup.py](python/test_staging_catalog_setup.py) and
[test_staging_data_secrets.py](python/test_staging_data_secrets.py) check the
staging setup scripts' credential handling and safeguards. The
[production setup checks](python/test_production_setup.py) cover production
credential isolation. From the repository root, run them without contacting AWS
or Kubernetes:

```shell
python -B -m unittest discover -s infra/tests/python -p 'test_*' -v
```


# Infrastructure tests

These files create temporary resources to check that the cluster's storage, workload identity, secrets access, and network policies work as expected.

## Kubernetes

The [k8s](k8s/) directory contains the test workloads:

| Manifest | Purpose |
| --- | --- |
| [storage-test.yaml](k8s/storage-test.yaml) | Creates a pod and claim to check EBS provisioning and data persistence after a pod is replaced. |
| [identity-test.yaml](k8s/identity-test.yaml) | Runs an AWS CLI pod with a test service account to check its Pod Identity role. |
| [secrets-test.yaml](k8s/secrets-test.yaml) | Checks that a pod can mount a test value from AWS Secrets Manager. |
| [network-policy-test.yaml](k8s/network-policy-test.yaml) | Creates a client and server for a connectivity test. |
| [network-policy-deny.yaml](k8s/network-policy-deny.yaml) | Blocks ingress to the test server to check that network policies are enforced. |
| [karpenter-scale-test.yaml](k8s/karpenter-scale-test.yaml) | Requests a Karpenter-managed node to check node provisioning and cleanup. |

## Terraform

The [terraform](terraform/) directory contains example configurations for the temporary IAM roles and Pod Identity associations used by the identity and secrets tests. The secrets example also creates a test secret. Copy an example into the Terraform root when running its test, review the plan, and remove it when cleaning up.


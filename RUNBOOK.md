# Loreon Pay operations runbook

Use this guide to release one service, check a merchant activation, restore service during an incident, or retire **Solution A**. The five services share one Amazon EKS cluster. A namespace scopes most application commands. **Destroying the Terraform stack removes all three environments and the Jenkins host.**

| What you need to do | Start here |
|---|---|
| Deliver a change or promote an existing image | [Deployment](#deployment) |
| Prove the intended release works | [Release verification](#release-verification) |
| Reverse a bad application release | [Rollback](#rollback) |
| Investigate an alert, failed build or unavailable application | [Diagnosis](#diagnosis) |
| Restore a workload, data service or lost cluster | [Recovery](#recovery) |
| Retire the entire AWS installation | [Teardown](#teardown) |
| Check what has actually been exercised | [Validation record](#validation-record) |

## Before you start

**Assign responsibility.** The release engineer coordinates changes and records results. The application owner checks compatibility and security findings. The platform operator handles EKS, Jenkins and incident response. The data owner decides which recovery point and data loss are acceptable. The AWS account owner authorizes retirement and reviews retained costs. One person may cover several roles. Record names and an escalation contact in the change or incident ticket.

**Use the right access.** Start in PowerShell at the root of the `single-EKS-cluster` checkout. Use AWS CLI v2 and `kubectl` for cluster checks, Jenkins build/artifact access for releases, and Helm and Terraform for platform work. Inspect with read access first. Deployment changes require namespace-scoped patch rights. Database checks require pod exec and database access. Teardown requires the original Terraform state, cluster administration and AWS deletion rights. Keep credentials, state, plans, merchant details and unredacted logs out of tickets and Git.

For a new installation, follow the [PowerShell step guide](STEP_GUIDE.md) or [Bash guide](docs/step-guides/STEP_GUIDE_BASH.md). The release procedures below assume the namespaces, data services, credentials and five Deployments already exist.

### Confirm the account and cluster

Run one block at a time. Stop on errors or unexpected output. PowerShell can continue after a native command fails. Use your assigned profile and sign-in method. The example uses IAM Identity Center.

```powershell
$env:AWS_PROFILE = 'loreon-pay'
$env:AWS_REGION = 'eu-west-1'
aws sso login --profile $env:AWS_PROFILE
aws sts get-caller-identity
aws eks describe-cluster --name loreon-pay --query 'cluster.[arn,status]' --output table
```

Compare the account with the approved account ID and check for `ACTIVE`. The next command selects this cluster in your local kubeconfig.

```powershell
aws eks update-kubeconfig --name loreon-pay --region eu-west-1 --profile $env:AWS_PROFILE
kubectl config current-context
kubectl get namespaces
```

The context should identify the same account, region and cluster. Select **one** namespace and service. Repeat these checks after switching terminals or contexts.

```powershell
$ns = 'dev'
$svc = 'ui'
kubectl auth can-i get deployments -n $ns
kubectl get deployments -n $ns -o wide
kubectl get pods -n $ns
```

| Namespace | Release path | UI access |
|---|---|---|
| `dev` | Five independent Jenkins jobs | Demo load balancer or local port-forward |
| `staging-qa` | Manual promotion of tested digests | Local port-forward |
| `production` | Manual promotion after security and readiness checks | Local port-forward during this project |

**Before any change**, record UTC time, operator, namespace, service, current image and revision, candidate commit and build, and expected outcome. Pause competing releases, including queued Jenkins builds. Keep the previous digest available in Docker Hub. If the baseline is unhealthy, investigate before releasing.

```powershell
kubectl rollout history deployment/$svc -n $ns
kubectl describe deployment/$svc -n $ns
```

## Deployment

### 1. Release to dev through Jenkins

1. On `single-EKS-cluster`, review the application change, tests and target workload configuration. If a Jenkinsfile changed, [validate it](docs/JENKINSFILE_LINTER.md) before pushing. The linter checks pipeline syntax, not runtime access or rollout health.
2. Push the reviewed change. GitHub sends the event through Webhook Relay to private Jenkins. Open the affected jobs and confirm the checkout commit. A push can start several jobs. Check the queue before manually starting a missing build.
3. Follow the selected build in Stage View through checkout, tool and security checks, application tests, image build, Trivy scan, publication and **Deploy and verify**. Jenkins patches the selected dev Deployment's pod template and waits up to 300 seconds for rollout.
4. Open the **numbered build**, then its `release-images.txt` and `trivy-image-report.json`. Record the commit and complete `repository@sha256:…` reference. Check the same job and build number in Slack `#build-notifications`. Continue to [release verification](#release-verification).

| Deployment and container | Pipeline definition |
|---|---|
| `ui` | [UI](src/ui/Jenkinsfile) |
| `catalog` | [Catalog](src/catalog/Jenkinsfile) |
| `carts` | [Cart](src/cart/Jenkinsfile) |
| `checkout` | [Checkout](src/checkout/Jenkinsfile) |
| `orders` | [Orders](src/orders/Jenkinsfile) |

**Interpret the result.** A completed Trivy scan with HIGH or CRITICAL findings makes the build `UNSTABLE` and permits dev delivery. A failed scan or unreadable report stops publication. Inspect the actual failed or unstable stage. A Slack message or Docker Hub push alone cannot confirm deployment. See the [pipeline walkthrough](docs/JENKINS_PIPELINE.md) for each check.

> [!WARNING]
> The [dev workload overlay](infra/dev/kubernetes/apps/workloads/kustomization.yaml) can contain older digests. Applying the entire overlay can reverse Jenkins releases across all five services.

### 2. Promote one image manually

Use this procedure for an **image-only** change to an existing Deployment. For new workloads or changes to configuration, policies or credentials, review the environment manifests and follow [Phase 4 of the step guide](STEP_GUIDE.md#phase-4-manual-application-delivery). Never copy dev database settings into production.

1. Verify the dev release. Select `staging-qa` first. Recheck the target's current image, revision and readiness. For a coordinated release, record one digest per service and agree on a compatible update and reversal order.
2. Copy the image reference **after** the service's equals sign in the numbered build's release record. Compare its owner and service with the target. The example checks the project's Docker Hub namespace.

```powershell
$ns = 'staging-qa'
$svc = 'ui'
kubectl get deployment/$svc -n $ns -o wide
kubectl rollout history deployment/$svc -n $ns
kubectl auth can-i patch deployments -n $ns
$image = (Read-Host 'Paste the complete release image reference').Trim()
if ($image -cnotmatch "^ohjayy/loreon-pay-$svc@sha256:[0-9a-f]{64}$") {
    throw 'Check the service, repository and digest'
}
kubectl set image deployment/$svc "$svc=$image" -n $ns --dry-run=server -o name
```

3. Expect `yes` for patch access and the intended Deployment from the dry run. If the image already matches, verify it without changing it. Otherwise apply once and watch the rollout.

```powershell
kubectl set image deployment/$svc "$svc=$image" -n $ns
kubectl rollout status deployment/$svc -n $ns --timeout=300s
```

4. Verify staging, then record the tested digest in the target [staging](infra/staging-qa/kubernetes/apps/workloads/kustomization.yaml) or [production](infra/production/kubernetes/apps/workloads/kustomization.yaml) overlay through normal review. A live image patch does not update Git.
5. **Production gate.** Require a completed, readable scan tied to this exact release, no unresolved HIGH or CRITICAL findings, passing tests, a verified staging journey and a viable rollback. If any condition fails, stop. Remediate dependencies or the runtime, rebuild, rescan and repeat staging with the new digest.
6. Once cleared, repeat steps 2–4 with `$ns = 'production'` and the **same tested digest**. A manual patch has no automatic rollback or security gate. If verification fails, stop further promotions and follow [Rollback](#rollback).

The [staging and production Jenkins examples](docs/jenkins-deployment-examples/README.md) are inactive. Their automatic promotion and production safeguards need separate validation before adoption.

## Release verification

### 1. Match the release to the cluster

Set `$ns` and `$svc` to the release under review. Repeat the rollout check for each changed service.

```powershell
kubectl rollout status deployment/$svc -n $ns --timeout=300s
kubectl get deployments -n $ns -o wide
kubectl get pods -n $ns -o wide
```

Expect `successfully rolled out`, ready and available replicas equal to the desired count, and application pods `Running` without increasing restarts. A completed RabbitMQ setup Job is expected. Compare the full `IMAGES` reference for each changed service with its own build artifact. Deployment age can predate the release. For a specific pod, inspect `Image` and `Image ID` with `kubectl describe pod POD_NAME -n $ns`. A multi-platform image may resolve to a platform-specific digest.

<details>
<summary>Example of five verified dev rollouts</summary>

[![Five dev Deployments, pod readiness and rollout checks](docs/screenshots/121-jenkins-dev-kubernetes-rollouts.png)](docs/screenshots/121-jenkins-dev-kubernetes-rollouts.png)

</details>

### 2. Check the merchant journey

1. In dev, run `kubectl get ingress -n dev` and open the `ADDRESS` for `loreon-pay-ui` using HTTP. Use fictional details only. For staging, production or an internal UI check, run the following in a separate terminal with the same context and namespace. Open `http://127.0.0.1:18080`. A port-forward bypasses the public load balancer.

```powershell
kubectl port-forward -n $ns --address 127.0.0.1 service/ui 18080:8080
```

2. Open **Payment Products**, select a product, add it to activation and check the quantity and total. In an approved test environment, submit one fictional activation and copy the **Go-Live request ID**. In production, obtain authorization for a synthetic write or verify an existing authorized request. If submission times out, check for persistence before retrying.
3. In the original terminal, open the orders database pod in that same namespace.

```powershell
kubectl exec -it -n $ns orders-db-0 -c postgres -- sh
```

Inside the pod, open PostgreSQL without printing the password.

```sh
PGPASSWORD="$(cat /mnt/orders-secrets/app-password)" psql -h 127.0.0.1 -U orders_user -d orders -w
```

At `orders=>`, run this line **on its own**. Paste the actual ID when prompted and press Enter.

```sql
\prompt 'Go-Live request ID: ' request_id
```

Then run the read-only query.

```sql
SELECT o.id, o.created_date, i.product_id, i.quantity, i.unit_cost, i.total_cost
FROM public.orders AS o
LEFT JOIN public.order_items AS i ON i.order_id = o.id
WHERE o.id = :'request_id'
ORDER BY i.item_index;
```

4. Expect the matching order and one populated row per item. Compare quantities and totals with the UI. Zero rows means no match in this database. Check the ID, namespace and orders logs. A stored order alone does not prove downstream message consumption.
5. Enter `\q`, then `exit`. Stop any port-forward with Ctrl+C. Record the outcome, digest, time, alerts and any exceptions. If a required check fails, keep the release open and investigate or roll back.

## Rollback

**Use when** a release breaks readiness or the merchant journey. Freeze further changes. Record the start time. Confirm that the previous version can read the current data. A Deployment rollback restores its pod template. It cannot reverse database writes, schema changes, external configuration or messages.

1. For a Jenkins dev failure, read the end of **Deploy and verify** first. Jenkins attempts undo only when this run changed the template and the current Deployment identity and template still match its update. If it already restored the expected release, verify it and stop. If another operator or build changed the workload, coordinate before touching it.
2. Select the namespace and service. Find the last **verified** revision from the change record and inspect its template.

```powershell
kubectl rollout history deployment/$svc -n $ns
$rev = Read-Host 'Verified revision number'
if ($rev -notmatch '^[1-9][0-9]*$') { throw 'A positive revision is required' }
kubectl rollout history deployment/$svc -n $ns --revision=$rev
```

3. Compare the image and configuration with the known-good record. If they match and no newer change is in progress, restore that revision.

```powershell
kubectl rollout undo deployment/$svc -n $ns --to-revision=$rev
kubectl rollout status deployment/$svc -n $ns --timeout=300s
```

4. If history was pruned and only the image changed, use the image-only procedure above with the recorded previous digest and the affected namespace. If configuration also changed, recover the reviewed template from Git with the platform owner. Never guess a tag or repeatedly undo.
5. Repeat release verification. Record elapsed time through functional recovery and reconcile Git before resuming builds. Escalate immediately if readiness or data checks fail. **Under five minutes is the project target.** The 300-second rollout timeout is a wait limit. A timed rollback has not been demonstrated.

## Diagnosis

Start with impact. Which namespace, service and request failed? When did it last work? Check the latest release and the other namespaces. If several environments fail together, involve the platform operator immediately. If data is missing or duplicated, involve the data owner and stop retries.

### Collect read-only evidence

```powershell
kubectl get deployments,pods,services -n $ns -o wide
kubectl get events -n $ns --sort-by=.metadata.creationTimestamp
kubectl get nodes -L topology.kubernetes.io/zone
kubectl get pvc -n $ns
```

Choose the affected pod from the output. Inspect its **Events**, container **Last State**, exit code and readiness. Use `--previous` only after a container restart. For a multi-container pod, add `-c CONTAINER_NAME`.

```powershell
$pod = Read-Host 'Affected pod name'
kubectl describe pod $pod -n $ns
kubectl logs $pod -n $ns --since=15m --tail=100
kubectl logs $pod -n $ns --previous --tail=100
```

### Follow the symptom

| Symptom | Check next | Action or escalation |
|---|---|---|
| `no such host` or API timeout | Resolve the hostname in the error with `Resolve-DnsName`. Retry `aws eks describe-cluster --name loreon-pay` and `kubectl get nodes` separately. | DNS failure can affect SSO, the AWS API or the cluster endpoint. Restore connectivity first. If only the cluster times out, compare your current public IP with the EKS allowlist. Follow [Phase 1](STEP_GUIDE.md#phase-1-aws-and-cluster-foundations), preserve other approved CIDRs and review the plan. |
| `Unauthorized` or `Forbidden` | Check STS identity, kubeconfig and `kubectl auth can-i get pods -n $ns`. | Renew an expired session. Ask the platform owner to check the EKS access entry and namespace role binding. Avoid broadening permissions. |
| No build, queued build or missing Slack result | Check GitHub delivery, Relay subscription, job branch and script path, agent availability, then the build's post actions. | Use the [Jenkins guide](docs/JENKINS_PIPELINE.md). If deployment completed, troubleshoot notification delivery without rerunning the release. |
| `ImagePullBackOff` or `CrashLoopBackOff` | Compare digest, registry availability, previous logs, exit code, memory limits, probes and mounted configuration. | Revert a bad release. For mount errors check Pod Identity, Secrets Store CSI, secret name and namespace. Never print secret values. |
| `Pending` or `FailedAttachVolume` | Read scheduling events. Compare node zones, PVC binding, resource requests and `kubectl get nodeclaims`. | Restore capacity in the volume's zone. Check Karpenter events, EC2 quotas and the EBS CSI driver. Never force-detach a live writer. |
| Load balancer error or empty catalog | Compare dev ingress with a UI port-forward. Run `kubectl get endpointslices,networkpolicies -n $ns`. | If internal access works, check the ALB listener, target health and UI ingress policy. Otherwise check ready endpoints, UI-to-catalog traffic, catalog logs and RDS TLS/login. Keep isolation policies in place. |
| Cart disappears or checkout fails | Check carts logs and its namespace-specific DynamoDB table and Pod Identity. Check `checkout-redis-0` and its claim. | Correct the failing dependency before submitting another activation. |
| Missing order or growing queue | Check orders logs, PostgreSQL readiness and the request ID. Inspect queue depth and consumers below. | Separate a missing database write from an unconsumed message. Escalate backlog to the consumer owner. Do not purge or replay blindly. |

### Respond to monitoring alerts

1. In `#loreon-pay-monitoring`, read the alert name, namespace, pod, timestamps and **firing/resolved** state for each entry. This channel is separate from Jenkins build notifications.
2. For `LoreonPodFailed` or `KubePodCrashLooping`, inspect the exact pod and its owner before restarting anything. For capacity warnings, compare requested resources with remaining allocatable capacity after a worker loss. Check actual use and autoscaler status separately.

```powershell
kubectl top nodes
kubectl top pods -n $ns
kubectl get hpa -n $ns
kubectl exec -n $ns rabbitmq-server-0 -- rabbitmqctl list_queues name type messages_ready consumers
```

3. For production trends, run `kubectl port-forward -n monitoring svc/monitoring-grafana 3000:80`. Open `http://127.0.0.1:3000` and **Loreon Pay - Production**. Compare request errors, latency, replicas and queue depth before and after the event. If metrics disappear, check Prometheus targets and monitoring pods.
4. Verify service health and alert resolution independently. Record impact, action, recovery time and follow-up owner. If symptoms persist, escalate with sanitized events, build number, timestamps and affected resource names.

## Recovery

### Workload or worker failure

1. Check the Deployment's desired and ready replicas, pod events and node status. Kubernetes normally replaces a lost application pod. Watch `kubectl rollout status deployment/$svc -n $ns --timeout=300s`.
2. If replacement stalls, resolve the scheduling, image or mount error from [Diagnosis](#diagnosis). For a bad template, use [Rollback](#rollback). Avoid restarting healthy replicas during capacity loss.
3. Verify the image and merchant journey. Record the time until service returned. The dev UI replacement test measured about **14.4 seconds to pod readiness**. It did not measure a full outage or zone recovery.

### Suspected data loss or corruption

> [!WARNING]
> Preserve the original volumes, tables, logs and credentials. Restore into a separate target first. Stop if there is no usable backup, the encryption key is unavailable or the acceptable data-loss window is unknown.

1. Record the last known-good UTC time, first bad request and affected stores. Stop writes and background consumers with the service owner. Pause Jenkins and autoscalers that could restart writers. Record previous replica counts and policies.
2. Identify a backup from before the incident. Confirm its account, region, timestamp, encryption key and restore permissions. The data owner must accept the gap between that point and the last write.
3. Use the matching path below. Keep the restored copy isolated from live traffic and message consumers until validated.

<details>
<summary>Catalog and carts — managed AWS databases</summary>

**Catalog (MariaDB).** In RDS → Databases, inspect events, connectivity and the latest restorable time. Production has a Multi-AZ standby. For a failover, check the existing endpoint and reconnect before considering a restore. A standby can replicate unwanted writes.

For corruption, choose **Restore to point in time** or restore a verified snapshot to a new private instance. Match the subnet group, security group, TLS parameter group and encryption settings. Verify database contents and the application login. Dev and staging share `loreon-pay-dev-catalog` with separate databases. Coordinate both owners before changing that endpoint. Production uses `loreon-pay-production-catalog`. Configured automated backup retention is one day and seven days respectively. Check the actual restore window.

**Carts (DynamoDB).** Select the affected environment's table in DynamoDB → Backups. Check the available point-in-time recovery window or on-demand backup. Restore to a new table, validate keys and sample cart contents, and review indexes, TTL, backup settings and the workload role's allowed table ARN before switching the table name.

For either store, review endpoint or table changes in the environment configuration and reconcile Terraform ownership before the next apply. Keep the original target until the data owner signs off.

</details>

<details>
<summary>Orders, checkout and RabbitMQ — persistent Kubernetes workloads</summary>

**PostgreSQL and Redis.** Each uses a single writer and zone-bound EBS storage. If the original volume is intact, restore a schedulable worker in its zone and allow the StatefulSet to reattach the existing claim. Confirm that the former writer has stopped. A new empty claim can make a pod ready while losing the expected records.

If the volume is unusable, have the platform owner create an encrypted volume from a verified snapshot in a healthy worker zone. In an isolated recovery namespace, bind a static EBS CSI PV and PVC to that volume with matching zone affinity, size, filesystem and `Retain` policy. Use the original engine version, data path and compatible credentials. Alternatively, restore a PostgreSQL logical backup into an empty compatible database. Validate order IDs and item totals, and check Redis persistence and session expiry. Do not initialize over the original data.

**RabbitMQ.** Check `kubectl get rabbitmqcluster -n $ns` and, in production, `kubectl exec -n production rabbitmq-server-0 -- rabbitmq-queues quorum_status orders-orders-queue`. If one broker is down and a majority remains, restore that broker's capacity and existing volume, then verify quorum and queue depth. If quorum is lost, stop and involve the broker owner. Do not reset the cluster or assume independent disk snapshots form a consistent queue backup.

</details>

4. Reconcile orders, cart/session state and queued messages around the recovery point. Agree how to handle missing or duplicate events. Switch the application to the validated target under change control. Restore replica counts, autoscalers and consumers in stages.
5. Repeat release verification and check alerts. Record the actual recovery time, lost-data interval and residual issues. If validation fails, keep writes paused and preserve both copies.

### Lost cluster or Jenkins host

Recover the protected state and inventory first. Compare live AWS resources with Terraform before rebuilding. If state is missing, stop and reconcile ownership with the platform owner. Follow the [step guide](STEP_GUIDE.md) in dependency order. Restore cluster access, controllers, identities, secrets and data before starting applications. Rebind retained storage deliberately. Restore Jenkins configuration and credentials from an authorized backup or recreate the jobs using the [pipeline guide](docs/JENKINS_PIPELINE.md). Verify pinned releases and monitoring before re-enabling triggers.

## Teardown

> [!CAUTION]
> This is a permanent shutdown of **dev, staging-qa, production, monitoring and Jenkins**. The AWS account owner should run it after review, from the workstation holding the original Terraform state. Do not run it for a failed release. It has not been rehearsed against the live installation.

**Order matters.** Inventory first. Stop incoming work and secure backups. Remove Kubernetes-managed AWS resources while their controllers still run. Then remove Terraform resources and reconcile the billable remainder.

Work through the checkpoints in order. Keep an off-repository log of IDs, owners, completed steps and timestamps. If interrupted, repeat identity and inventory checks and resume from the first incomplete checkpoint. An access error, timeout or empty state never proves a resource was deleted.

### 1. Confirm scope and save the inventory

<details>
<summary>Identify the live installation, state and resources to keep</summary>

1. Repeat [account and cluster checks](#confirm-the-account-and-cluster). Confirm no other teams use this cluster or VPC. Agree a shutdown window, notify users and stop new Jenkins builds. Wait for running jobs to finish. Disable this project's triggers and Relay forwarding.
2. From the repository root, enter the Terraform directory. Use the **original initialized working directory and workspace**. The checked-in configuration has no remote backend. A fresh clone alone cannot destroy the existing installation.

```powershell
Set-Location .\infra\shared\terraform
terraform workspace show
terraform state list
aws eks describe-cluster --name loreon-pay --query 'cluster.[arn,resourcesVpcConfig.vpcId]' --output table
terraform state show aws_eks_cluster.main | Select-String 'arn\s+=|vpc_id\s+='
```

3. Compare account, cluster ARN and VPC ID. Check for both catalog instances, carts tables, Jenkins and the network in state. Stop for a mismatch or missing state. Secure a copy of the current workspace state and backups in encrypted storage outside Git. Do not migrate the backend or remove state entries to bypass errors.
4. Record the VPC ID, node/instance IDs, Jenkins root volume, load balancer ARN, target groups, NAT gateways and Elastic IP allocation IDs in the AWS console. Save the following inventory **before deleting any claim or namespace**.

```powershell
kubectl get ingress,svc -A -o wide
kubectl get nodes -o wide
kubectl get nodepools,nodeclaims,ec2nodeclasses
kubectl get statefulsets,hpa,pvc -A
kubectl get pv -o 'custom-columns=PV:.metadata.name,NS:.spec.claimRef.namespace,CLAIM:.spec.claimRef.name,POLICY:.spec.persistentVolumeReclaimPolicy,EBS:.spec.csi.volumeHandle'
helm list -A
```

5. Match each disk ID to its claim, zone and encryption key in EC2 → Volumes. Investigate blank IDs or unexpected workloads. For every store, record **retain or discard**, backup ID, expiry, owner and restore requirements. Save evidence and billing exports before losing access.

**Continue only when** the account owner confirms full retirement and every dataset has a disposition. Remain in `infra/shared/terraform` for the remaining steps.

</details>

### 2. Stop traffic and protect data

<details>
<summary>Remove the public entry point, quiesce writers and verify backups</summary>

1. Close port-forwards, stop test clients and background writers, let in-flight orders finish and reconcile outstanding queue messages. Capture required dashboards, Jenkins build artifacts, job configuration and a protected Jenkins backup. Its root volume is deleted on termination.
2. Confirm the AWS Load Balancer Controller is healthy. Delete the project's dev ingress and wait for its finalizer to complete.

```powershell
kubectl get deployment aws-load-balancer-controller -n kube-system
kubectl get ingress loreon-pay-ui -n dev
kubectl delete ingress loreon-pay-ui -n dev --timeout=10m
kubectl get ingress,svc -A
```

3. In EC2 → Load Balancers and Target Groups, confirm the recorded ALB and its targets have been removed. For any other project-owned Ingress or `LoadBalancer` Service, remove its owning Kubernetes resource and confirm AWS cleanup. If deletion stalls, check controller logs, IAM and deletion protection. Leave the controller running. Never strip finalizers to force progress.
4. Record replica counts. In production, check the five HPA names against the [manifest](infra/production/kubernetes/apps/workloads/horizontal-pod-autoscalers.yaml), then remove those autoscalers. Stop the five application Deployments in **each** namespace. Run the second block three times, changing `$ns` to `dev`, `staging-qa` and `production` in turn.

```powershell
kubectl get hpa -n production
kubectl delete hpa ui catalog carts checkout orders -n production
```

```powershell
$ns = 'dev'
kubectl scale deployment ui catalog carts checkout orders -n $ns --replicas=0
kubectl get deployments,pods -n $ns
```

5. Wait until all application pods have exited. Keep data services available for any required logical exports. Use the retention decisions from checkpoint 1.

| Resource | Required decision before deletion |
|---|---|
| Non-production RDS | `loreon-pay-dev-catalog` also holds staging data. Terraform skips its final snapshot. If needed, use RDS → Databases → Actions → Take snapshot and wait for `Available`. |
| Production RDS | Keep the configured final snapshot and retained automated backups. For required data, verify a usable pre-deletion backup as well. See checkpoint 4. |
| DynamoDB | For each carts table to preserve, create an on-demand backup and wait for `Available`. Record the backup ARN outside Terraform. |
| PostgreSQL and Redis | Take required logical exports before stopping the pods. For disk backups, shut down cleanly and snapshot the detached EBS volumes at checkpoint 3. Preserve passwords needed to reopen restored data. |
| RabbitMQ | Record outstanding messages and consumers. Drain through an authorized consumer or arrange broker-specific recovery before shutdown. A definitions export alone excludes messages. |
| Secrets and Jenkins | Secure necessary credentials and recovery material in the team's approved vault. Several dev secrets have a zero-day recovery window. A Terraform state backup cannot recreate externally initialized passwords. |
| Monitoring | Export required history now. Monitoring uses the `Delete` storage class, so deleting its claims can permanently remove that history. |

**Stop** if required backups cannot be read or the team cannot restore the data it needs. For critical data, test the restore in isolation before deleting the original.

</details>

### 3. Release cluster-managed resources

<details>
<summary>Shut down stateful workloads, reconcile disks and retire Karpenter</summary>

1. Check the actual PV policies and StatefulSet claim retention settings before scaling down. If a required volume could be deleted on scale-down, secure its backup first. For each of the three namespaces, after completing the broker and database checks above, run the following with the correct `$ns`.

```powershell
kubectl get statefulsets -n $ns -o 'custom-columns=NAME:.metadata.name,ON_SCALE:.spec.persistentVolumeClaimRetentionPolicy.whenScaled,ON_DELETE:.spec.persistentVolumeClaimRetentionPolicy.whenDeleted'
```

An unset StatefulSet policy defaults to retaining claims. Check the PV policy separately in the inventory. Once safe to stop these services, run the following.

```powershell
kubectl scale statefulset orders-db checkout-redis -n $ns --replicas=0
kubectl get rabbitmqcluster -n $ns
kubectl delete rabbitmqcluster rabbitmq -n $ns --timeout=10m
kubectl get pods,pvc -n $ns
```

2. Wait for the database and broker pods to terminate and their volumes to detach. Keep the RabbitMQ operator and EBS CSI driver available. For each required disk, use EC2 → Volumes → Actions → Create snapshot. Record its snapshot ID, wait for `Completed` and confirm access to the encryption key. Keep the original if restore readiness is uncertain.
3. After exporting monitoring data, uninstall the confirmed Helm release. Check for remaining claims.

```powershell
helm uninstall monitoring -n monitoring --wait --timeout 10m
kubectl get pvc -A
kubectl get pv
```

4. For each remaining project claim, check that no pod uses it and its data disposition is complete. Delete one named claim at a time. Do not delete unrelated claims or entire namespaces to expedite cleanup.

```powershell
$claimNs = Read-Host 'Namespace from the inventory'
$claim = Read-Host 'Claim name from the inventory'
kubectl describe pvc $claim -n $claimNs
```

After checking **Used By**, the volume ID and the policy, delete the claim.

```powershell
kubectl delete pvc $claim -n $claimNs --timeout=5m
kubectl get pv
```

- **Delete** (`loreon-gp3-test` by default). Wait for both PV and disk to disappear. Investigate lingering attachments before uninstalling CSI.
- **Retain** (`loreon-gp3-database` by default). Expect a released PV and an EBS disk that remains billable. Keep the inventory even after the cluster disappears. Reconcile each retained disk at checkpoint 6.

5. Check Karpenter's resources. Ensure system controllers are healthy on managed nodes and no application still needs Karpenter capacity. If present, delete the project NodePool while Karpenter is running. This can terminate its nodes.

```powershell
kubectl get nodepools,nodeclaims,ec2nodeclasses
kubectl delete nodepool loreon-pay --timeout=15m
kubectl get nodeclaims
```

6. Wait for project NodeClaims and their EC2 instances to disappear. Resolve blocked drains or finalizers before continuing. Then delete the matching class and uninstall the confirmed release.

```powershell
kubectl delete ec2nodeclass loreon-pay --timeout=10m
helm uninstall karpenter -n kube-system --wait --timeout 10m
```

**Continue only when** project load balancers and dynamic nodes are gone and every volume is accounted for. Leave managed nodes, Terraform add-ons and the `loreon-pay-karpenter` CloudFormation stack to Terraform.

</details>

### 4. Prepare protected production RDS for deletion

<details>
<summary>Verify the final snapshot name and disable protection only for retirement</summary>

1. Compare [production configuration](infra/shared/terraform/catalog-production.tf) with the values Terraform holds for deletion.

```powershell
terraform state show aws_db_instance.catalog_production |
    Select-String 'identifier\s+=|skip_final_snapshot|delete_automated_backups|deletion_protection'
aws rds describe-db-snapshots --snapshot-type manual --query 'DBSnapshots[].DBSnapshotIdentifier' --output table
```

2. Require `skip_final_snapshot = false`, `delete_automated_backups = false` and an unused final snapshot identifier, normally `loreon-pay-production-catalog-final`. If the name already exists or state differs, stop. Set a unique identifier in a reviewed local Terraform change, plan and apply **only the intended in-place settings change**, then check state again. Never remove an existing backup to free a name.
3. In the AWS console, confirm account and Ireland region. Open **RDS → Databases → loreon-pay-production-catalog → Modify**. Review pending modifications first. Clear **Enable deletion protection**, continue and apply immediately only if no unrelated changes will take effect. Wait for `Available`.

```powershell
aws rds describe-db-instances --db-instance-identifier loreon-pay-production-catalog --query 'DBInstances[0].[DBInstanceStatus,DeletionProtection]' --output table
```

4. Expect `available` and `False`. This is a deliberate temporary difference from Terraform for retirement. Keep the repository's protection enabled. Go directly to a fresh destroy plan. If retirement is postponed or deletion fails and the instance remains, re-enable protection and verify it.

</details>

### 5. Review and apply the full destroy plan

<details>
<summary>Plan first, inspect every deletion, then apply the saved plan</summary>

1. From `infra/shared/terraform`, reconfirm identity, workspace and the original variable inputs. The required allowlist can be read from the live cluster. Save the input securely in case a partial teardown removes the cluster before a retry.

```powershell
aws sts get-caller-identity
terraform workspace show
$cidrs = aws eks describe-cluster --name loreon-pay --query 'cluster.resourcesVpcConfig.publicAccessCidrs' --output json
if ($LASTEXITCODE -ne 0 -or !$cidrs) { throw 'Cannot read the cluster allowlist' }
$env:TF_VAR_api_public_access_cidrs = $cidrs -join ' '
terraform validate
```

2. Use a new filename and protect it like state. If the installation used a variable file, pass the same `-var-file` to the plan. Do not use `-target`.

```powershell
$plan = 'retire-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.tfplan'
terraform plan -destroy "-out=$plan"
if ($LASTEXITCODE -ne 0) { throw 'Stop. No approved destroy plan.' }
terraform show $plan
```

3. Expect **0 to add, 0 to change** and deletions matching the inventory. Check the VPC, EKS, managed workers, Jenkins, both RDS instances, carts tables, secrets, roles, NAT, IPs and CloudFormation stack. Verify the production snapshot settings. Stop for unexpected resources, missing items or a stale plan.
4. **Point of no return.** Applying a saved plan starts deletion without a second Terraform confirmation. Only the account owner or authorized operator should run this command after reviewing that exact plan.

```powershell
if ((Read-Host "Type RETIRE loreon-pay to apply $plan") -ceq 'RETIRE loreon-pay') {
    terraform apply $plan
} else {
    throw 'Retirement cancelled. Re-enable RDS protection if postponing.'
}
```

5. Wait for completion. If deletion fails, record the failed resource and error, then run `terraform state list`. Check AWS for remaining dependencies such as a load balancer network interface, protected database or failed CloudFormation deletion. Fix the owning resource first. Preserve state, renew access if necessary and generate a **new** destroy plan for the remainder. Reuse the recorded inputs if EKS has already gone. Never replay a stale plan or run an ordinary apply to recover a partial teardown.

</details>

### 6. Verify cleanup and account for ongoing costs

<details>
<summary>Check AWS independently of Terraform and close the retirement record</summary>

1. In the same account and region, confirm no managed project resources remain in state. Check AWS separately.

```powershell
terraform state list
aws eks list-clusters
aws rds describe-db-instances --query 'DBInstances[].DBInstanceIdentifier' --output table
aws dynamodb list-tables
aws rds describe-db-snapshots --db-instance-identifier loreon-pay-production-catalog --query 'DBSnapshots[].[DBSnapshotIdentifier,Status]' --output table
```

2. Match IDs from checkpoint 1 in the AWS console. Other projects may remain. Verify the production final snapshot is `Available` and inspect **RDS → Automated backups → Retained**. Check the following even if Terraform reports zero resources.

| Where to look | What to verify |
|---|---|
| EC2 → Volumes and Snapshots | Reconcile each recorded disk. For a disk approved for disposal, confirm its ID, detached `Available` state and required backup, then use **Actions → Delete volume**. Verify removal. Keep approved snapshots and keys. |
| EC2, VPC and CloudFormation | Check Jenkins and worker instances, load balancers, target groups, network interfaces, NAT gateways, allocated public addresses, project VPC and Karpenter stack. Investigate dependencies through their owning service. |
| RDS, DynamoDB, AWS Backup and Secrets Manager | Account for final/manual snapshots, retained backups, recovery points and secrets pending deletion. Record expiry dates. Avoid force-deleting secrets or keys needed for recovery. |
| CloudWatch, IAM and integrations | Check project log groups and leftover IAM roles or instance profiles. Revoke project-only GitHub, Relay, Docker Hub and Slack credentials and integrations when no longer needed. Preserve shared accounts and agreed release images. |

3. In Billing and Cost Explorer, review charges by service and region after usage has posted. Compare with the inventory, including untagged resources. Recheck after the next billing update. Retained volumes, snapshots and backups can continue to incur charges.
4. Archive the final state, sanitized outcome, retained IDs, costs, owners and deletion dates securely. Remove temporary plans according to the team's retention policy. Update [HANDOVER.md](HANDOVER.md) with actual charges and any remaining obligations.

**Done means** all intended resources are gone, each exception has an owner and expiry, and the account owner has reviewed the result.

</details>

## Validation record

The project operator performed the demonstrations linked in [Evidence](docs/EVIDENCE.md). An independent receiving engineer has yet to verify this runbook. Historical results describe the installation at test time.

| Procedure | Observed result or limit |
|---|---|
| Manual delivery | An earlier five-image release was promoted across all three namespaces and checked with fictional merchant journeys. |
| Jenkins dev delivery | Five build #6 notifications reported `UNSTABLE`. The UI scan stage was unstable, publication and deployment completed, and all five dev rollouts were ready. Check each build's own release record for digest attribution. |
| Monitoring and scaling | Slack received capacity and failed-pod alerts. The production UI scaled from one replica to two and back during controlled load. No Karpenter NodeClaim was needed. |
| Recovery | Dev UI pod readiness returned in about 14.4 seconds. Zone loss, database restore, broker recovery and timed rollback remain unverified. |
| Retirement | The sequence follows the repository configuration. Live deletion, residual resources and final charges require account-owner verification. |

After a drill, incident or infrastructure change, the platform owner should update the affected procedure. Record the operator, date, environment, release, elapsed time, expected and actual result, issues and evidence link. Have a second engineer follow the revised instructions before relying on an untested recovery target.

## Operational references

- [AWS Well-Architected guidance on runbooks](https://docs.aws.amazon.com/wellarchitected/2024-06-27/framework/ops_ready_to_support_use_runbooks.html)
- [Amazon EKS cluster deletion prerequisites](https://docs.aws.amazon.com/eks/latest/userguide/delete-cluster.html)
- [Kubernetes volume reclaim policies](https://kubernetes.io/docs/tasks/administer-cluster/change-pv-reclaim-policy/)
- [Amazon RDS deletion protection and final snapshots](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_DeleteInstance.html)
- [Terraform destroy planning and execution](https://developer.hashicorp.com/terraform/cli/commands/destroy)

# Handover

This handover brings together the operating guidance, security findings, responsibilities and next steps for the Loreon Pay infrastructure and application pipelines. Use it alongside the [runbook](RUNBOOK.md) when operating the system or preparing a release. The [Jenkins pipeline guide](docs/JENKINS_PIPELINE.md) explains the CI/CD flow, Jenkinsfile stages and deployment checks.

Use the table below to go directly to a section.

| Section | What you will find |
| --- | --- |
| [Cost estimate](#cost-estimate) | Estimated infrastructure costs. |
| [Actual cost](#actual-cost) | Actual infrastructure spending. |
| [Operating responsibilities](#operating-responsibilities) | Guidance for the team operating and extending the system. |
| [Enabling Jenkins deployments to staging and production](#enabling-jenkins-deployments-to-staging-and-production) | Cluster access, namespace permissions and pipeline preparation. |
| [Deploying an application through Jenkins](#deploying-an-application-through-jenkins) | How to use the staging and production deployment examples and verify a release. |
| [Network ingress and access settings](#network-ingress-and-access-settings) | Load balancer routes, listener, health checks and pod traffic permissions. |
| [Managing UI ingress in staging and production](#managing-ui-ingress-in-staging-and-production) | How to review and apply UI traffic policies for each environment. |
| [Observed pipeline stage timings](#observed-pipeline-stage-timings) | Recorded test and publication times for the five applications. |
| [Application image size](#application-image-size) | Existing image-size practices and an improvement to consider. |
| [Risk register](#risk-register) | Risks and actions that need an owner. |
| [Application image vulnerabilities](#application-image-vulnerabilities) | HIGH and CRITICAL findings and the production requirements. |
| [Demonstration pipeline policy](#demonstration-pipeline-policy) | How the demonstration pipelines handle Trivy results. |
| [Detailed findings by application](#detailed-findings-by-application) | Expandable dependency and advisory details for each image. |
| [Next phase](#next-phase) | Follow-on work after the handover. |

## Cost estimate

**Budget about $792 per month before usage-based charges** to keep all three environments running as demonstrated in Ireland (`eu-west-1`). This is a steady-state estimate in USD using 730 hours, Linux On-Demand rates and standard EKS support. It assumes no discounts, credits, taxes or extra Karpenter workers.

| Resource | Quantity × Ireland rate | USD/month |
|---|---|---:|
| EKS control plane | 1 × $0.10/hour | 73.00 |
| Managed workers | 3 × m6i.xlarge × $0.214/hour | 468.66 |
| Private Jenkins host | 1 × t3.medium × $0.0456/hour | 33.29 |
| Zonal NAT gateways | 3 × $0.048/hour | 105.12 |
| Public IPv4 addresses | Assume 3 NAT and 3 load balancer addresses × $0.005/hour | 21.90 |
| Dev Application Load Balancer | 1 × $0.0252/hour, base fee | 18.40 |
| MariaDB compute | Single-AZ $0.017/hour + Multi-AZ $0.035/hour | 37.96 |
| MariaDB gp3 storage | 20 × $0.127 + 20 × $0.254 per GB-month, standby included | 7.62 |
| EC2 and Kubernetes gp3 disks | 202 × $0.088 per GB-month | 17.78 |
| Secrets Manager | 18 project secrets + 2 RDS-managed secrets × $0.40/month | 8.00 |
| **Baseline, rounded after summing** | **About $26 per 24 hours** | **791.72** |

The worker fleet and NAT gateways account for about 72% of the baseline. Measure peak requests and capacity after a worker loss before downsizing. An additional identical worker running all month adds $156.22 in compute alone. Reducing application replicas does not remove the three baseline workers.

**Outside this subtotal** are NAT processing, inter-zone and internet transfer, load balancer capacity units, DynamoDB requests, storage and recovery, excess database backups, snapshots, burst credits, secret API calls, logs and external subscriptions. Extra public addresses and EKS extended support increase the baseline. Reprice before adoption.

<details>
<summary>Storage assumptions and price sources</summary>

Worker roots use 3 × 20 GiB and Jenkins uses 40 GiB. Each namespace has five 5 GiB data disks for PostgreSQL, Redis and three RabbitMQ brokers. Grafana uses 2 GiB and Prometheus 25 GiB. Total provisioned capacity is 100 + 75 + 27 = 202 GiB. RDS storage is billed separately.

[Prometheus](infra/shared/kubernetes/platform/monitoring/values.yaml) keeps up to 32 days of metrics with a 20 GiB retention limit on a 25 GiB disk. High ingestion can shorten the history. The disk costs about $2.20/month versus $0.44 for the original 5 GiB, an increase of $1.76 already included above. Check `helm status monitoring -n monitoring`, `kubectl get pvc -n monitoring` and the oldest available samples before relying on a full 30-day window.

> [!NOTE]
> Rates use the [AWS Price List](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/price-changes.html) for Ireland, [EKS support pricing](https://aws.amazon.com/eks/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/) and [Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/). Check the [Terraform defaults](infra/shared/terraform/variables.tf) and actual resource inventory when revising quantities.

</details>

## Actual cost

**Actual project cost requires billing reconciliation.** The `Project` cost allocation tag was inactive when billing was checked, so Cost Explorer could not allocate charges to `Project=loreon-pay`. The regional usage below provides a partial reference for the account owner.

The following is a **regional cross-check**, covering 11 November through 1 December 2026 UTC, from cluster creation through the last complete day queried. It uses Ireland `Usage` records and unblended charges before credits. December figures are provisional. These usage types match the installation, but may include other resources in the same account.

| Matching regional usage | USD |
|---|---:|
| EKS cluster hours | 49.51 |
| m6i.xlarge worker-class hours | 320.04 |
| t3.medium Jenkins-class hours | 22.45 |
| NAT gateway hours | 71.42 |
| Single-AZ and Multi-AZ db.t4g.micro hours | 17.01 |
| Load balancer hours | 8.77 |
| **Selected usage subtotal, rounded after summing** | **489.21** |

This excludes storage, addresses, traffic, requests, earlier setup and subsequent operation or retirement. **Attributable gross spend, credits and net project cost remain unconfirmed.** Do not use this subtotal as an invoice or a project total.

<details>
<summary>How the account owner closes the cost record</summary>

1. Save the project inventory before teardown. In Billing → Cost allocation tags, review activation of `Project` and request [historical backfill](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/cost-allocation-backfill.html) where available. Backfill cannot identify resources that never carried the tag.
2. In Cost Explorer select the project account, all regions, daily unblended cost and the complete setup-to-retirement period. Filter by the project tag, group by service and export. Match untagged worker, volume, load balancer and shared charges to resource IDs using billing exports where available. Document allocation assumptions and leave unmatched amounts separate.
3. Report gross attributable usage, attributable discounts, credits and refunds, tax treatment and resulting net cost. Do not allocate account-wide credits without evidence. Reconcile with the finalized invoice and record the period, currency and reviewer.
4. Follow [teardown](RUNBOOK.md#teardown). Track retained snapshots, backups and disks separately with owners, monthly charges and expiry dates. Keep raw billing exports private.

</details>

## Operating responsibilities

**What the team receives.** [Solution A](README.md) runs five services across three namespaces in one cluster. An earlier release was promoted manually through staging and production. Five independent Jenkins jobs subsequently deployed to dev. The [evidence](docs/EVIDENCE.md) records those separate runs. Automated promotion beyond dev remains disabled. The public HTTP demo is for fictional merchant data only.

**Transfer access before transferring responsibility.** The demonstration runs in the project owner's AWS account. The receiving team should provision its own installation from the [step guide](STEP_GUIDE.md) unless an explicit transfer is agreed. Source code alone does not transfer cloud resources, state, passwords, billing or third-party accounts.

| Responsible role | What to receive and verify |
|---|---|
| AWS account owner | Confirm account, region, cost alerts, retention decisions and teardown authority. Keep encrypted state backups and a recovery contact. |
| Platform engineer | Test assigned AWS sign-in, EKS context, namespace permissions and Session Manager access to Jenkins. Protect Terraform state and Jenkins backups. Agree one state writer until a locked shared backend is in place. |
| Release and application owners | Assign a maintainer to each service. Verify GitHub, Docker Hub, Jenkins artifacts, Relay delivery and Slack routing. Record the last working digest and inspect the current scan before promotion. |
| Data owner | Verify backup access, encryption keys, restore credentials, queue ownership and acceptable data loss. Rehearse recovery on isolated targets. |
| On-call engineer | Test dashboard access, acknowledgements in `#loreon-pay-monitoring` and escalation to platform, application and data owners. Build results go to `#build-notifications`. |

Record named owners, deputies and contacts privately. Reissue project credentials in the receiving team's vault, test least-privilege access and revoke temporary access after acceptance. Keep tokens, state, webhook URLs and merchant records out of Git. Jenkins links using a loopback address require a local tunnel on the matching port.

### Enabling Jenkins deployments to staging and production

Dev, staging-QA and production use separate namespaces in the same EKS cluster. The Jenkins host's private connection to the Kubernetes API and its permission to describe the cluster can be reused when the same host and AWS role are used. Access to each namespace must be granted and verified separately. The existing connection is defined in the [Jenkins Terraform configuration](infra/shared/terraform/jenkins.tf).

The dev deployment configuration does not automatically enable staging or production deployments. Open the guide below to configure an environment, verify its permissions and prepare its pipeline.

> [!WARNING]
> Before enabling production deployment, remediate HIGH or CRITICAL findings. The production pipeline must verify the scan against the exact image digest and stop when a scan is missing or fails. See [Application image vulnerabilities](#application-image-vulnerabilities).

<details>
<summary>Step-by-step guide: enable a Jenkins deployment environment</summary>

1. **Prepare access.** Use an AWS identity authorized to manage the cluster's Terraform resources and Kubernetes permissions. Sign in to the correct AWS account, check the cluster with `kubectl config current-context`, and use the project's Terraform state and variable values. Run the repository commands below from the repository root. The examples use the existing Jenkins role and `staging-qa`; repeat the steps for production only after its safeguards are ready.

2. **Add the staging group to the Jenkins access entry.** In [jenkins.tf](infra/shared/terraform/jenkins.tf), add the staging group to the `kubernetes_groups` list of `aws_eks_access_entry.jenkins_dev`. Keep any existing groups that are still required. For example, if dev is the only existing group, the list becomes:

   ```hcl
   kubernetes_groups = [
     "loreon-pay-jenkins-dev",
     "loreon-pay-jenkins-staging-qa",
   ]
   ```

   For production, add `loreon-pay-jenkins-production` to the existing list when the production pipeline and its safeguards are ready. An IAM role has one access entry per cluster: update that entry rather than creating a duplicate for the same role. A separate production role and access entry can be used if the team chooses to isolate identities.

3. **Review and apply the Terraform change.** Supply the same project variables used to manage the cluster, including `api_public_access_cidrs`, and run:

   ```powershell
   terraform -chdir=infra/shared/terraform validate
   terraform -chdir=infra/shared/terraform plan -out=jenkins-environment.tfplan
   ```

   Review the entire plan. For an existing Jenkins access entry, expect its group list to be updated; investigate unrelated changes before proceeding. Apply the reviewed plan:

   ```powershell
   terraform -chdir=infra/shared/terraform apply jenkins-environment.tfplan
   ```

4. **Grant permissions in the target namespace.** The Role grants access to the five named application Deployments; its RoleBinding connects those permissions to the environment's Jenkins group. For staging-QA, review the [permissions file](infra/staging-qa/kubernetes/jenkins/deployment-access.yaml), then run:

   ```powershell
   kubectl apply --dry-run=server -f infra/staging-qa/kubernetes/jenkins/deployment-access.yaml
   ```

   If the dry run succeeds, apply the permissions:

   ```powershell
   kubectl apply -f infra/staging-qa/kubernetes/jenkins/deployment-access.yaml
   ```

   For production, use the same two commands with the [production permissions file](infra/production/kubernetes/jenkins/deployment-access.yaml) path: `infra/production/kubernetes/jenkins/deployment-access.yaml`.

5. **Verify access as the Jenkins role.** On the Jenkins host, open a shell in the running agent with `sudo docker exec -it jenkins-agent sh`. Run the following, changing `namespace` to `production` when testing that environment:

   ```sh
   namespace=staging-qa
   export KUBECONFIG="$(mktemp)"
   aws sts get-caller-identity --region eu-west-1 --query Arn --output text
   aws eks update-kubeconfig --region eu-west-1 --name loreon-pay --kubeconfig "$KUBECONFIG"

   for service in ui catalog carts checkout orders; do
     for action in get list watch patch; do
       printf '%s/%s %s: ' "$namespace" "$service" "$action"
       kubectl auth can-i "$action" "deployment/$service" -n "$namespace"
     done
   done
   kubectl auth can-i list replicasets -n "$namespace"
   ```

   Confirm the identity is the intended Jenkins role and each required answer is `yes`. Check another namespace with `kubectl auth can-i patch deployment/ui -n <namespace>` while still in the agent shell; an environment not granted to that identity should return `no`. For name-restricted Deployment permissions, list and watch requests must use the matching `metadata.name` field selector. These checks confirm authorization, not an application rollout. Remove the temporary connection file and leave the agent shell:

   ```sh
   rm -f "$KUBECONFIG"
   exit
   ```

6. **Configure the target pipeline.** Use the [UI Jenkinsfile](src/ui/Jenkinsfile) as the example for the five application jobs. Update the manifest scan and deployment stages to use the intended namespace and its workload and secret-access configuration: [staging-QA](infra/staging-qa/kubernetes/apps/) or [production](infra/production/kubernetes/apps/). Have the deployment use the exact published image digest recorded for the release, and test rollout and recovery. The existing dev-specific commands and demonstration Trivy policy do not provide a production gate; implement and test that gate before enabling production.

7. **Verify the release.** Test the configured pipeline in the target environment. Check the Jenkins report and recorded digest, confirm each Deployment rolls out with the intended image and pod settings, and test the application journey. A ready Deployment alone does not prove the complete application flow works. Follow the [production release guidance](RUNBOOK.md#2-promote-one-image-manually) when preparing a production release.

</details>

### Deploying an application through Jenkins

Each application has its own Jenkins job. The [staging-QA stage example](docs/jenkins-deployment-examples/staging-qa-stage.groovy) and [production stage example](docs/jenkins-deployment-examples/production-stage.groovy) are separate from the active jobs. When adopted, they use the image digest published in the same run and deploy automatically after the preceding stages succeed.

The production example rescans that exact registry digest and blocks HIGH or CRITICAL findings, a failed or missing scan, and report-processing errors. It does not implement a manual approval or vulnerability exception.

> [!WARNING]
> Copying an example into an application Jenkinsfile enables that stage for subsequent builds. Committing and pushing the change can trigger its Jenkins job. Review and test the stages and configure the required access before enabling each environment.

<details>
<summary>Step-by-step guide: adopt and use the deployment examples</summary>

1. **Prepare the target environment.** Complete the checks in [Enabling Jenkins deployments to staging and production](#enabling-jenkins-deployments-to-staging-and-production). The Jenkins identity needs the target namespace's Deployment permissions. Production also needs staging access because the example confirms the staging image before deployment. Check the application's data services, secrets, ingress and pod settings.

2. **Add the stages to the application Jenkinsfile.** For each application, copy the complete staging-QA example into the existing `stages` block after **Deploy and verify**. Copy the production example immediately after the staging stage only when production is ready to be enabled. Both examples use the job's existing `SERVICE`, `IMAGE_OWNER`, `SOURCE_SHA`, scan status and `release-images.txt`.

   Add `disableRestartFromStage()` inside the existing top-level `options` block, immediately after `disableConcurrentBuilds()` and before `buildDiscarder(...)`. In the [UI Jenkinsfile](src/ui/Jenkinsfile#L10), those lines are currently 10 and 11. Line numbers shift as files change, so use the surrounding commands to find the position. Keep the existing environment settings and stages.

   ```groovy
   options {
       skipDefaultCheckout(true)
       disableConcurrentBuilds()
       disableRestartFromStage() // Add here, inside options.
       buildDiscarder(logRotator(numToKeepStr: '20'))
   }
   ```

   This disables **Restart from Stage** for the whole job so a restart cannot skip the earlier release and staging checks. The examples need no environment-selection parameters or human confirmation; after adoption, each stage runs automatically.

   To prevent a webhook from starting the job while its Jenkinsfile is being changed, open that job's **Configure → Triggers**, clear **GitHub hook trigger for GITScm polling**, and save. Check for other triggers and queued builds. Restore the trigger when the reviewed job is ready to run automatically. Manual starts and other configured triggers are separate from the GitHub trigger.

3. **Review the automated production checks.** The production stage requires the same digest to have completed the staging rollout in that build. It validates the production manifests, rescans the registry digest, archives `trivy-production-image-report.json` and deploys only if the scan and report are valid and contain no HIGH or CRITICAL findings. A failed scan or report check stops the job. The example has no exception override.

   The example scans `linux/amd64`, matching the application's configured node architecture. If other architectures are used, scan and verify each deployed platform. Review Trivy configuration, environment variables and ignore settings so findings cannot be silently excluded.

   The example verifies each application's Kubernetes rollout and readiness; it does not automatically test the complete merchant journey. Add and test an automated staging journey check before production if that acceptance check is required. The existing [end-to-end test suite](src/e2e/README.md) is a starting point; validate its access and behaviour in the target environment before using it as a gate.

4. **Test before adoption.** Follow [Validate a Jenkinsfile](docs/JENKINSFILE_LINTER.md) to check each edited file before committing it; a successful lint checks syntax, not deployment behaviour. Use a separate non-production test job, branch and environment, with no production deployment permissions. The production example names the `production` namespace and overlay: adapt a test-only copy to a prepared non-production namespace and its configuration. Do not run the unchanged production stage against the live namespace during these tests.

   | Test | Expected result |
   | --- | --- |
   | Dev or staging deployment fails | The job stops before production. |
   | Staging image does not match the release digest | Production stops before deployment. |
   | Known HIGH or CRITICAL finding, failed scan or invalid report | Production stops before deployment. |
   | Clean scan and successful staging checks | The test environment receives the same digest automatically and its rollout is checked. |
   | Failed rollout after a change | The job attempts to restore the previous Deployment revision when its checks still match, then reports the stage as failed. |

   Use controlled test images. In a test-only copy, simulate a scanner failure with a command that exits nonzero and separately corrupt the generated report before validation; confirm each case stops, then restore the original stage. Do not carry test changes into the release Jenkinsfile. A server dry run validates a Kubernetes request but does not prove rollout or application behaviour. Test rollback with a deliberately failing test release and confirm the previous revision becomes ready. Coordinate other changes to the same Deployment: the checks reduce the risk of undoing another change but are not an atomic rollback lock. Rollback does not restore databases or other resources.

5. **Enable staging-QA.** After testing and configuring staging access, commit the reviewed staging stage to the application's configured branch. The GitHub webhook starts its job, which builds, scans and publishes an image, deploys to dev, then deploys the same recorded digest to staging-QA. Review `release-images.txt`, the Trivy report and the stage result.

6. **Enable production.** After resolving the HIGH and CRITICAL findings and testing the production checks in a non-production environment, configure production access and add the reviewed production stage. Once the change is committed and the job is triggered, it proceeds from dev to staging-QA and then production automatically when all configured checks pass. If a required scan fails or finds HIGH or CRITICAL issues, production is blocked.

7. **Verify the release.** Check each job's result, archived reports and `release-images.txt`. Confirm the intended digest and rollout in the target namespace; for the UI in staging-QA, for example:

   ```powershell
   kubectl -n staging-qa rollout status deployment/ui --timeout=300s
   kubectl -n staging-qa get deployment/ui -o jsonpath='{.spec.template.spec.containers[*].image}'
   ```

   Repeat for each application and environment, and check the application journey. These examples promote within one run; they do not select an image from a completed earlier build. See the [production release runbook](RUNBOOK.md#2-promote-one-image-manually) for release and recovery guidance.

</details>

### Network ingress and access settings

Ingress has two meanings here. The Kubernetes Ingress resource configures the load balancer's HTTP routing. A NetworkPolicy ingress rule controls connections allowed into selected pods. Both must allow the intended traffic path.

| Setting | Current configuration and operational purpose |
|---|---|
| Public entry point | The [dev Ingress](infra/dev/kubernetes/apps/workloads/ingress.yaml), named `loreon-pay-ui`, selects the ALB controller with `kubernetes.io/ingress.class: alb`. |
| Exposure and targets | `internet-facing` exposes the demo through public subnets. `target-type: ip` sends traffic to UI pod IPs. |
| Listener | HTTP port 80. The manifest defines no HTTPS listener, certificate or TLS redirect. Use fictional information in the demo. |
| Routing | Exact paths `/` and `/home`, and prefix paths `/catalog`, `/cart`, `/checkout` and `/assets` reach Service `ui` on port 8080. There is no default backend or hostname restriction. |
| Health checks | The ALB checks `/actuator/health/readiness`. Allow the probe path to the pod and inspect target health after changing routing or policy. |
| UI pod access | The [dev policy](infra/dev/kubernetes/apps/workloads/network-policies.yaml) allows any reachable source on TCP 8080. It preserves ALB access but also admits other sources that can reach the pod. |
| Backend access | Namespace-local selectors allow UI calls to the four backends, plus checkout calls to orders. Read the remaining environment policies for data-service traffic. These ingress rules do not create a blanket egress deny. |
| Staging and production | Recorded UI checks use local port-forwards. Review each environment's UI and monitoring policy before introducing a load balancer. |
| Administration | Jenkins is private. Workstation EKS API access uses approved public IP CIDRs, while Jenkins uses private API access and namespace-scoped permissions. |

For a public production entry point, agree the hostname, certificate and TLS routing, then test application routes, target health and denied traffic with the intended policies. Record these changes in the target overlay and follow [release verification](RUNBOOK.md#release-verification).

### Managing UI ingress in staging and production

The UI NetworkPolicy controls traffic reaching UI pods; it is separate from Jenkins access to the Kubernetes API. The [staging UI policy](infra/staging-qa/kubernetes/apps/workloads/network-policies.yaml) allows TCP 8080 from any source that can reach a UI pod. Review the approved traffic paths and security requirements for each environment before applying a policy. A policy with this rule does not by itself limit traffic to a load balancer.

<details>
<summary>Step-by-step guide: review and apply UI ingress</summary>

1. **Inspect the target environment.** Set `$namespace` to `staging-qa` or `production` and examine the UI labels and existing policies:

   ```powershell
   $namespace = "staging-qa"
   kubectl get pods -n $namespace -l app.kubernetes.io/name=ui --show-labels
   kubectl get networkpolicy -n $namespace -o yaml
   ```

   Identify the intended application entry point, health checks and any monitoring or internal clients. Check that the cluster's network plugin enforces NetworkPolicies; the EKS VPC CNI setting is managed in [network-policy.tf](infra/shared/terraform/network-policy.tf).

2. **Review the policy.** Use the `ui-ingress` document in the [staging policy file](infra/staging-qa/kubernetes/apps/workloads/network-policies.yaml) as a starting point. Confirm its labels match the UI pods and decide which sources and ports should be allowed in the target environment. If limiting sources, verify the addresses seen by the pods and retain required health-check and monitoring access. For production, review the [Prometheus policy](infra/production/kubernetes/apps/workloads/application-metrics.yaml) too: a policy selecting the UI can restrict its ingress, and a monitoring rule alone does not grant application traffic access.

3. **Apply the reviewed UI policy.** Copy only the reviewed `ui-ingress` document to a temporary `ui-ingress.yaml`, with no namespace in the document or with the selected namespace. From the directory containing that file, validate and apply it:

   ```powershell
   kubectl apply --dry-run=server -n $namespace -f ui-ingress.yaml
   ```

   If the dry run succeeds, apply the policy and inspect it:

   ```powershell
   kubectl apply -n $namespace -f ui-ingress.yaml
   kubectl get networkpolicy ui-ingress -n $namespace -o yaml
   ```

   Applying only the UI policy avoids changing unrelated policies or restoring image references from a complete workload overlay.

4. **Test access.** Confirm the intended UI entry point, health checks and application journey work. If the rule restricts sources, also test that an unwanted source is blocked. Verify monitoring where applicable. Repeat the manifest scans when changing a policy used by the pipeline.

</details>

### Observed pipeline stage timings

The following timings are from build #5 of each application at source commit `d359601b3f5b761bab7a923aa258d2ac409b22fb`. The application-test stage includes preparing its test image as well as running the selected tests. The final column adds the displayed stage durations from checkout through image publication; the deployment stage was disabled.

| Application | Application-test stage | Sum of displayed stages through publication |
| --- | ---: | ---: |
| UI | 25 seconds | About 1 minute 14 seconds |
| Catalog | 2 minutes 27 seconds | About 3 minutes 14 seconds |
| Carts | 24 seconds | About 57 seconds |
| Checkout | 2 minutes 34 seconds | About 3 minutes 57 seconds |
| Orders | 16 seconds | About 48 seconds |

These are observations from one set of builds, not performance targets. The stage sums are estimates because Jenkins rounds displayed times and work outside the named stages is not included. The dashboard's **Last Duration** may include time waiting for the shared agent. The screenshots do not establish exact active-agent start and finish times.

### Application image size

The five application Dockerfiles already use multi-stage builds, and their Amazon Linux stages clean the package-manager cache. These practices keep build tools and temporary package files out of the final images where they are not needed.

> [!TIP]
> For further improvement, review the contents and sizes of the published images. In particular, the checkout image copies the build-stage `node_modules` directory, which includes development tooling. An application owner can assess whether a smaller runtime dependency set is suitable, then rebuild and test the application before adopting it. A smaller image can reduce storage and transfer; it does not necessarily make the application-test stage faster.

## Risk register

Priorities describe when to act. Assign a named owner and evidence of closure for each row.

| When | Exposure | Owner and acceptance check |
|---|---|---|
| Before a production release | Unresolved image findings or an unverified promotion gate | Application and security owners rebuild, rescan and prove that missing, invalid and failing reports block the exact candidate digest. |
| Before real traffic | HTTP demo ingress, shared cluster and privileged build infrastructure | Platform owner configures TLS and controlled exposure, tests cross-namespace denials and isolates production credentials from untrusted builds. |
| Before relying on recovery | One PostgreSQL and one Redis writer per environment, each tied to a disk in one zone | Data owner tests restore and measures recovery time and data loss. Include RDS failover and RabbitMQ quorum loss in separate drills. |
| Before relying on order processing | A stored order can coexist with a queue backlog and zero consumers | Orders owner identifies the intended consumer, verifies delivery and duplicate handling, and alerts on growing backlog. |
| Before promising capacity or availability | One baseline replica per service, shared workers and incomplete activation metrics | On-call team tests worker loss, additional node provisioning, end-to-end success and alert delivery under representative load. |
| Before retirement | Jenkins root disk is disposable, some secrets delete immediately and data disks survive claim deletion | Account owner exports required artifacts, tests required backups and reconciles retained resources and billing. |

### Application image vulnerabilities

The following results are a snapshot from Jenkins build #4 for each application at source commit `c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7`. HIGH and CRITICAL are the severity levels reported by Trivy. These findings require review to determine their impact; the same advisory may appear in more than one image, and later scans may report different results.

| Application | HIGH | CRITICAL | Total |
| --- | ---: | ---: | ---: |
| UI | 36 | 9 | 45 |
| Catalog | 26 | 1 | 27 |
| Carts | 38 | 10 | 48 |
| Checkout | 109 | 5 | 114 |
| Orders | 46 | 10 | 56 |

**Required action:** Assign an application owner for each service to review the findings, update the affected dependencies as appropriate, check runtime and toolchain compatibility, and test the application. Rebuild and rescan each release image, then record its source commit, scan results and registry digest.

> [!WARNING]
> **Before production:** Keep production deployment disabled until the deployment process verifies that the scan applies to the exact published image digest and enforces the required checks. A missing or failed scan must fail the job and block deployment; it cannot be waived.
>
> Unresolved HIGH or CRITICAL findings must block production. Update the affected dependencies, rebuild and rescan the release image before deploying it.

### Demonstration pipeline policy

A completed Trivy scan with HIGH or CRITICAL findings marks the build **`UNSTABLE`.** Jenkins archives the report, publishes the image and can deploy that digest to dev. In build #6 all five jobs reported `UNSTABLE` in Slack and all five dev rollouts completed. The build #4 counts and build #5 timings above describe earlier runs. Use the numbered release build’s artifacts for current decisions.

The pipelines are configured to fail the job if the scan or report processing cannot complete. This failure path still requires separate verification in Jenkins.

### Detailed findings by application

The complete findings and affected versions are also available in each build's **Scan release image** console output. Jenkins is configured to retain 20 builds per job, so save any reports needed for the handover before the corresponding builds are removed.

Open each application below for its image, scan results, affected dependencies and advisory identifiers.

<details>
<summary>UI image: open Java dependency findings</summary>

The UI pipeline's image scan reported **45 findings: 36 HIGH and 9 CRITICAL**. These are scanner results; whether each vulnerable code path is reachable in this application still requires review.

| Item | Recorded result |
| --- | --- |
| Jenkins evidence | `loreon-pay-UI` build 4, **Scan release image** console output. |
| Source commit | `c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Scanned image | `ohjayy/loreon-pay-ui:c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Publication | That build stopped at Trivy and skipped publication. No registry digest was recorded for that build. |
| Scanner | Trivy 0.76.2, filtering for HIGH and CRITICAL vulnerabilities. |
| Remediation owner | Application owner, to be assigned. |

The affected dependencies, detected versions and advisory identifiers displayed in that build were:

| Dependency and detected version | Findings |
| --- | --- |
| `com.fasterxml.jackson.core:jackson-core` `2.19.2` | CVE-2026-68494, CVE-2026-89407, CVE-2026-89425 |
| `com.fasterxml.jackson.core:jackson-databind` `2.19.2` | CVE-2026-54512, CVE-2026-54513, CVE-2026-68497, CVE-2026-91776, CVE-2026-91777 |
| `com.microsoft.kiota:microsoft-kiota-abstractions` `1.8.10` | CVE-2026-44503 |
| `io.micrometer:micrometer-core` `1.15.3` | CVE-2026-40983, CVE-2026-40984 |
| `io.netty:netty-codec` `4.1.124.Final` | CVE-2026-42583, CVE-2026-59901 |
| `io.netty:netty-codec-dns` `4.1.124.Final` | CVE-2026-42579 |
| `io.netty:netty-codec-http` `4.1.124.Final` | CVE-2026-33870, CVE-2026-42584, CVE-2026-42587, CVE-2026-55831, CVE-2026-55833, CVE-2026-56745 |
| `io.netty:netty-codec-http2` `4.1.124.Final` | CVE-2026-33871, CVE-2026-42587, CVE-2026-56819 |
| `io.netty:netty-handler` `4.1.124.Final` | **CRITICAL:** CVE-2026-75595; **HIGH:** CVE-2026-44249, CVE-2026-45416, CVE-2026-50010 |
| `io.netty:netty-resolver-dns` `4.1.124.Final` | CVE-2026-45674, CVE-2026-47691 |
| `org.springframework.ai:spring-ai-bedrock-converse` `1.0.0` | CVE-2026-22742 |
| `org.springframework.ai:spring-ai-client-chat` `1.0.0` | CVE-2026-41712, CVE-2026-41713 |
| `org.springframework.ai:spring-ai-model` `1.0.0` | CVE-2026-41712 |
| `org.springframework.boot:spring-boot` `3.5.5` | CVE-2026-40973 |
| `org.springframework:spring-core` `6.2.10` | CVE-2025-41249 |
| `org.springframework:spring-expression` `6.2.10` | CVE-2026-41850 |
| `org.springframework:spring-webflux` `6.2.10` | **CRITICAL:** CVE-2026-47890, CVE-2026-47892; **HIGH:** CVE-2026-41842 |
| `org.thymeleaf:thymeleaf` `3.1.3.RELEASE` | **CRITICAL:** CVE-2026-40477, CVE-2026-40478, CVE-2026-41901 |
| `org.thymeleaf:thymeleaf-spring6` `3.1.3.RELEASE` | **CRITICAL:** CVE-2026-40477, CVE-2026-40478, CVE-2026-41901 |

Assign an application owner to review the findings, select compatible dependency updates, and test the service after updating it.

</details>

<details>
<summary>Catalog image: open Go dependency findings</summary>

The catalog pipeline's image scan reported **27 findings: 26 HIGH and 1 CRITICAL**. The scan found no HIGH or CRITICAL findings in the Amazon Linux packages. These are scanner results; whether each vulnerable code path is reachable in this application still requires review.

| Item | Recorded result |
| --- | --- |
| Jenkins evidence | `loreon-pay-catalog` build 4, **Scan release image** console output. |
| Source commit | `c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Scanned image | `ohjayy/loreon-pay-catalog:c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Publication | That build stopped at Trivy and skipped publication. No registry digest was recorded for that build. |
| Scanner | Trivy 0.76.2, filtering for HIGH and CRITICAL vulnerabilities. |
| Remediation owner | Application owner, to be assigned. |

The affected Go dependencies and advisory identifiers reported in that build were:

| Dependency and detected version | Findings |
| --- | --- |
| `github.com/klauspost/compress` `v1.17.11` | CVE-2026-63209 |
| `go.opentelemetry.io/otel` `v1.37.0` | CVE-2026-29181 |
| `go.opentelemetry.io/otel/sdk` `v1.37.0` | CVE-2026-24051, CVE-2026-39883 |
| `golang.org/x/crypto` `v0.39.0` | CVE-2025-47913, CVE-2026-39828, CVE-2026-39829, CVE-2026-39830, CVE-2026-39831, CVE-2026-39832, CVE-2026-39835, CVE-2026-42508, CVE-2026-46597, CVE-2026-56854 |
| `golang.org/x/net` `v0.41.0` | CVE-2026-25681, CVE-2026-27136, CVE-2026-33814, CVE-2026-39821, CVE-2026-46600, CVE-2026-78661, CVE-2026-78669 |
| `golang.org/x/text` `v0.26.0` | CVE-2026-56851, CVE-2026-56852 |
| `google.golang.org/grpc` `v1.73.0` | **CRITICAL:** CVE-2026-33186; **HIGH:** CVE-2026-84304, CVE-2026-84445, GHSA-hrxh-6v49-42gf |

The [gRPC authorization-bypass advisory](https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3) describes the conditions for the critical finding. Review the other gRPC advisories as well when choosing an update; fixing that one advisory alone does not resolve the full report.

</details>

<details>
<summary>Carts image: open Java dependency findings</summary>

The Carts pipeline's image scan reported **48 findings: 38 HIGH and 10 CRITICAL**. These are scanner results; whether each vulnerable code path is reachable in this application still requires review.

| Item | Recorded result |
| --- | --- |
| Jenkins evidence | `loreon-pay-carts` build 4, **Scan release image** console output. |
| Source commit | `c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Scanned image | `ohjayy/loreon-pay-carts:c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Publication | That build stopped at Trivy and skipped publication. No registry digest was recorded for that build. |
| Scanner | Trivy 0.76.2, filtering for HIGH and CRITICAL vulnerabilities. |
| Remediation owner | Application owner, to be assigned. |

The affected dependencies, detected versions and advisory identifiers displayed in that build were:

| Dependency and detected version | Findings |
| --- | --- |
| `com.fasterxml.jackson.core:jackson-core` `2.19.2` | CVE-2026-68494, CVE-2026-89407, CVE-2026-89425 |
| `com.fasterxml.jackson.core:jackson-databind` `2.19.2` | CVE-2026-54512, CVE-2026-54513, CVE-2026-68497, CVE-2026-91776, CVE-2026-91777 |
| `io.micrometer:micrometer-core` `1.15.3` | CVE-2026-40983, CVE-2026-40984 |
| `io.netty:netty-codec` `4.1.124.Final` | CVE-2026-42583, CVE-2026-59901 |
| `io.netty:netty-codec-http` `4.1.124.Final` | CVE-2026-33870, CVE-2026-42584, CVE-2026-42587, CVE-2026-55831, CVE-2026-55833, CVE-2026-56745 |
| `io.netty:netty-codec-http2` `4.1.124.Final` | CVE-2026-33871, CVE-2026-42587, CVE-2026-56819 |
| `io.netty:netty-handler` `4.1.124.Final` | **CRITICAL:** CVE-2026-75595; **HIGH:** CVE-2026-44249, CVE-2026-45416, CVE-2026-50010 |
| `org.apache.tomcat.embed:tomcat-embed-core` `10.1.44` | **CRITICAL:** CVE-2026-41293, CVE-2026-43512, CVE-2026-43515, CVE-2026-55276, CVE-2026-65182, CVE-2026-65905, CVE-2026-68525; **HIGH:** CVE-2025-55752, CVE-2026-24734, CVE-2026-24880, CVE-2026-34483, CVE-2026-34487, CVE-2026-41284, CVE-2026-42498, CVE-2026-43513, CVE-2026-53404 |
| `org.springframework.boot:spring-boot` `3.5.5` | CVE-2026-40973 |
| `org.springframework:spring-core` `6.2.10` | CVE-2025-41249 |
| `org.springframework:spring-expression` `6.2.10` | CVE-2026-41850 |
| `org.springframework:spring-webmvc` `6.2.10` | **CRITICAL:** CVE-2026-47884, CVE-2026-47890; **HIGH:** CVE-2026-41842, CVE-2026-41845 |

Assign an application owner to review the findings, select compatible dependency updates, and test the service after updating it.

</details>

<details>
<summary>Checkout image: open Node.js dependency findings</summary>

The Checkout pipeline's image scan reported **114 findings: 109 HIGH and 5 CRITICAL**. These are scanner results; whether each vulnerable code path is reachable in this application still requires review.

| Item | Recorded result |
| --- | --- |
| Jenkins evidence | `loreon-pay-checkout` build 4, **Scan release image** console output. |
| Source commit | `c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Scanned image | `ohjayy/loreon-pay-checkout:c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Publication | That build stopped at Trivy and skipped publication. No registry digest was recorded for that build. |
| Scanner | Trivy 0.76.2, filtering for HIGH and CRITICAL vulnerabilities. |
| Remediation owner | Application owner, to be assigned. |

Trivy reported 114 findings across 43 affected package locations. The console's consolidated dependency table displays 98 advisory rows. Retain and review the JSON report from the next scan to inspect the package paths and understand the difference.

The affected dependencies, detected versions and advisory identifiers displayed in that build were:

| Dependency and detected version | Findings |
| --- | --- |
| `@grpc/grpc-js` `1.12.5` | CVE-2026-101916, CVE-2026-48068, CVE-2026-48069 |
| `@grpc/grpc-js` `1.13.4` | CVE-2026-101916, CVE-2026-48068, CVE-2026-48069 |
| `@opentelemetry/auto-instrumentations-node` `0.60.1` | CVE-2026-44902 |
| `@opentelemetry/propagator-jaeger` `2.0.1` | CVE-2026-59892 |
| `@opentelemetry/sdk-node` `0.202.0` | CVE-2026-44902 |
| `body-parser` `2.2.0` | CVE-2026-111181 |
| `brace-expansion` `1.1.12` | CVE-2026-102276, CVE-2026-102278, CVE-2026-13149, CVE-2026-14257, CVE-2026-69152 |
| `brace-expansion` `2.0.2` | CVE-2026-102276, CVE-2026-102278, CVE-2026-13149, CVE-2026-14257, CVE-2026-69152 |
| `browserslist` `4.24.4` | CVE-2026-73088, CVE-2026-73089 |
| `fast-uri` `3.0.5` | CVE-2026-13676, CVE-2026-16221, CVE-2026-18446, CVE-2026-6321, CVE-2026-6322, CVE-2026-75975, CVE-2026-76172, CVE-2026-84292 |
| `flatted` `3.3.3` | CVE-2026-32141, CVE-2026-33228 |
| `form-data` `2.3.3` | **CRITICAL:** CVE-2025-7783; **HIGH:** CVE-2026-12143 |
| `form-data` `4.0.3` | **CRITICAL:** CVE-2025-7783; **HIGH:** CVE-2026-12143 |
| `glob` `10.4.5` | CVE-2025-64756 |
| `js-yaml` `3.14.1` | CVE-2026-59869, CVE-2026-84375, GHSA-5p4m-2wfm-xmqj |
| `js-yaml` `4.1.0` | CVE-2026-59869, CVE-2026-84375, GHSA-5p4m-2wfm-xmqj |
| `lodash` `4.17.21` | CVE-2026-4800 |
| `minimatch` `10.0.1` | CVE-2026-26996, CVE-2026-27903, CVE-2026-27904 |
| `minimatch` `3.1.2` | CVE-2026-26996, CVE-2026-27903, CVE-2026-27904 |
| `minimatch` `5.1.6` | CVE-2026-26996, CVE-2026-27903, CVE-2026-27904 |
| `minimatch` `9.0.5` | CVE-2026-26996, CVE-2026-27903, CVE-2026-27904 |
| `multer` `2.0.1` | CVE-2025-7338, CVE-2026-113872, CVE-2026-2359, CVE-2026-3304, CVE-2026-3520, CVE-2026-5079, CVE-2026-77078, CVE-2026-82333 |
| `path-to-regexp` `8.2.0` | CVE-2026-4926 |
| `picomatch` `2.3.1` | CVE-2026-33671 |
| `protobufjs` `7.4.0` | **CRITICAL:** CVE-2026-41242; **HIGH:** CVE-2026-44289, CVE-2026-44290, CVE-2026-44291, CVE-2026-44293, CVE-2026-48712 |
| `protobufjs` `7.5.3` | **CRITICAL:** CVE-2026-41242; **HIGH:** CVE-2026-44289, CVE-2026-44290, CVE-2026-44291, CVE-2026-44293, CVE-2026-48712 |
| `proxy-addr` `2.0.7` | **CRITICAL:** CVE-2026-90711 |
| `serialize-javascript` `6.0.2` | GHSA-5c6j-r48x-rmvq |
| `systeminformation` `5.23.8` | CVE-2025-68154, CVE-2026-116576, CVE-2026-26280, CVE-2026-26318, CVE-2026-44724, CVE-2026-50289 |
| `tar-fs` `2.1.3` | CVE-2025-59343 |
| `tmp` `0.0.33` | CVE-2026-44705 |
| `undici` `7.12.0` | CVE-2026-109383, CVE-2026-109829, CVE-2026-12151, CVE-2026-13697, CVE-2026-1526, CVE-2026-1528, CVE-2026-19534, CVE-2026-2229, CVE-2026-87018 |
| `validator` `13.12.0` | CVE-2025-12758 |

Assign an application owner to review the findings, select compatible dependency updates, and test the service after updating it.

The checkout release image also contains development tooling copied from the build stage; its report includes findings under the NestJS CLI's dependencies. Review whether those packages are needed in the runtime image, and test any change to the image before using it. This review will not necessarily resolve the other findings.

</details>

<details>
<summary>Orders image: open Java dependency findings</summary>

The Orders pipeline's image scan reported **56 findings: 46 HIGH and 10 CRITICAL**. These are scanner results; whether each vulnerable code path is reachable in this application still requires review.

| Item | Recorded result |
| --- | --- |
| Jenkins evidence | `loreon-pay-orders` build 4, **Scan release image** console output. |
| Source commit | `c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Scanned image | `ohjayy/loreon-pay-orders:c94d2496a3b8dd0cc3ca1a6dd39d99885602b5b7` |
| Publication | That build stopped at Trivy and skipped publication. No registry digest was recorded for that build. |
| Scanner | Trivy 0.76.2, filtering for HIGH and CRITICAL vulnerabilities. |
| Remediation owner | Application owner, to be assigned. |

The affected dependencies, detected versions and advisory identifiers displayed in that build were:

| Dependency and detected version | Findings |
| --- | --- |
| `com.fasterxml.jackson.core:jackson-core` `2.19.2` | CVE-2026-68494, CVE-2026-89407, CVE-2026-89425 |
| `com.fasterxml.jackson.core:jackson-databind` `2.19.2` | CVE-2026-54512, CVE-2026-54513, CVE-2026-68497, CVE-2026-91776, CVE-2026-91777 |
| `com.rabbitmq:amqp-client` `5.25.0` | CVE-2026-63337, CVE-2026-69219, CVE-2026-69220, CVE-2026-75516 |
| `io.micrometer:micrometer-core` `1.15.3` | CVE-2026-40983, CVE-2026-40984 |
| `io.netty:netty-codec` `4.1.124.Final` | CVE-2026-42583, CVE-2026-59901 |
| `io.netty:netty-codec-http` `4.1.124.Final` | CVE-2026-33870, CVE-2026-42584, CVE-2026-42587, CVE-2026-55831, CVE-2026-55833, CVE-2026-56745 |
| `io.netty:netty-codec-http2` `4.1.124.Final` | CVE-2026-33871, CVE-2026-42587, CVE-2026-56819 |
| `io.netty:netty-handler` `4.1.124.Final` | **CRITICAL:** CVE-2026-75595; **HIGH:** CVE-2026-44249, CVE-2026-45416, CVE-2026-50010 |
| `org.apache.tomcat.embed:tomcat-embed-core` `10.1.44` | **CRITICAL:** CVE-2026-41293, CVE-2026-43512, CVE-2026-43515, CVE-2026-55276, CVE-2026-65182, CVE-2026-65905, CVE-2026-68525; **HIGH:** CVE-2025-55752, CVE-2026-24734, CVE-2026-24880, CVE-2026-34483, CVE-2026-34487, CVE-2026-41284, CVE-2026-42498, CVE-2026-43513, CVE-2026-53404 |
| `org.postgresql:postgresql` `42.7.7` | CVE-2026-42198, CVE-2026-54291 |
| `org.springframework.boot:spring-boot` `3.5.5` | CVE-2026-40973 |
| `org.springframework.data:spring-data-commons` `3.5.3` | CVE-2026-41695, CVE-2026-41716 |
| `org.springframework:spring-core` `6.2.10` | CVE-2025-41249 |
| `org.springframework:spring-expression` `6.2.10` | CVE-2026-41850 |
| `org.springframework:spring-webmvc` `6.2.10` | **CRITICAL:** CVE-2026-47884, CVE-2026-47890; **HIGH:** CVE-2026-41842, CVE-2026-41845 |

Assign an application owner to review the findings, select compatible dependency updates, and test the service after updating it.

</details>

## Next phase

1. **Close the demonstration.** The account owner and receiving engineer review the [evidence](docs/EVIDENCE.md), identify what to keep and sign off on access and backups. If the demo is no longer needed, follow the [retirement checkpoints](RUNBOOK.md#teardown) and finish the cost reconciliation. The remaining work can use a separate client installation.
2. **Establish release and recovery readiness.** Resolve image findings and test blocked releases in isolation. Time a rollback through functional recovery against the under-five-minute target. Restore sample data and verify order totals and queue state. Record the actual results before enabling the [optional stages](docs/jenkins-deployment-examples/README.md).
3. **Measure merchant outcomes.** UI request counters include page views and probes. Order events alone cannot prove the merchant received confirmation. Define an eligible activation, its completion deadline and one stable request ID across retries. Correlate confirmation with the persisted order in a restricted event store. Export aggregate success, failure and unknown counts without IDs or personal data as metric labels. Separate synthetic tests from real traffic.
4. **Validate the measurement.** Exercise success, rejection, timeout after persistence, duplicate submission and missing telemetry. Reconcile counts with PostgreSQL. Report unknowns and coverage separately, and never count unknowns as successes. Agree the denominator, target and escalation thresholds before enabling alerts or promising a service level.
5. **Revisit resilience and cost.** Test workload and zone failure, scaling and restoration. Use the observed limits and costs to decide whether a second cluster is justified. See [design decisions](DECISIONS.md).

**Acceptance record.** Keep the reviewer, date, environment, evidence, exceptions, named owners and deadlines in the team's change system. Acknowledging this handover does not certify production readiness.

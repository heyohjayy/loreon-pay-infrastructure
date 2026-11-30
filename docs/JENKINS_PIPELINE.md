# Jenkins pipeline and CI/CD

This guide explains how Loreon Pay builds, checks, publishes, and deploys its five applications with Jenkins. It is intended for engineers who need to understand the delivery flow, review the security checks, or maintain a pipeline after handover.

**Continuous integration (CI)** brings code changes into a repeatable build and runs checks on them. **Continuous delivery and deployment (CD)** prepares and releases the resulting application. Here, the configured Jenkins jobs automatically publish the image and deploy it to the development namespace after their required checks complete.

The [UI Jenkinsfile](../src/ui/Jenkinsfile) is the main example. The other applications follow the same overall design, with different paths and tests. The active jobs deploy to `dev`. Staging-QA and production use separate, inactive examples that the team must adapt and test before enabling.

| Section | What it explains |
| --- | --- |
| [Delivery at a glance](#delivery-at-a-glance) | The path from a source change to a running application. |
| [Components and access](#components-and-access) | The controller, build agent, Webhook Relay, registry, cluster, and Slack. |
| [Jobs and triggers](#jobs-and-triggers) | The five service jobs, path filters, and their tests. |
| [Upstream and downstream jobs](#upstream-and-downstream-jobs) | How those terms relate to this design. |
| [Webhook Relay setup](#webhook-relay-setup) | How GitHub events reach the private Jenkins controller. |
| [Slack notification setup](#slack-notification-setup) | How Jenkins sends build results to the team. |
| [UI Jenkinsfile walkthrough](#ui-jenkinsfile-walkthrough) | Each stage, its commands, and why it is present. |
| [Results, release records, and recovery](#results-release-records-and-recovery) | Build outcomes, artifacts, verification, and rollback limits. |
| [Staging-QA and production](#staging-qa-and-production) | What is prepared and what remains before automatic promotion. |

## Delivery at a glance

Follow one application change through the delivery pipeline:

```text
1. GitHub: a developer pushes a change
       |
       |  signed push event
       v
2. Webhook Relay: verifies and forwards the event
       |
       v
3. Jenkins controller: identifies and queues the matching job
       |
       v
4. Jenkins build agent:
       checkout → security checks → tests → build → image scan → push to container registry (Docker Hub)
       |
       v
5. Docker Hub: stores the image and returns its digest
       |
       |  the agent uses that digest in the deployment request
       v
6. EKS Kubernetes API: updates the application's dev Deployment
       |
       v
7. EKS worker: pulls the image from Docker Hub and starts the pod

Jenkins also sends the final job result to Slack.
```

For example, a change to `src/ui` can schedule the UI job. Jenkins' **controller** receives the event and assigns the work; the **agent** checks out that source and runs the stages. After publishing, the agent records the registry image's **digest**—a content-derived identifier such as `sha256:...`—and sends Kubernetes a request to update the UI Deployment with that image. A worker starts the resulting pod and pulls the image from Docker Hub.

The Jenkins job uses a private connection to the EKS Kubernetes API. It does not send the application's user requests through Jenkins. Once the application is running, those requests take this path:

```text
Merchant's browser
       |
       |  HTTP port 80
       v
Development Application Load Balancer
       |
       |  TCP port 8080
       v
UI pod  ←  UI NetworkPolicy controls permitted ingress
       |
       v
Internal application Services → catalog / carts / checkout / orders pods
                                                        |
                                                        v
                                           respective data services
```

The development Ingress configures the internet-facing Application Load Balancer (ALB), which routes permitted application paths to UI pod targets. The UI calls the internal catalog, carts, checkout, and orders services; checkout also calls orders. Catalog uses MariaDB, carts uses DynamoDB, checkout uses Redis, and orders uses PostgreSQL and RabbitMQ. The load balancer is the public entry point, while the UI and backend pods use private addresses. See the [development Ingress](../infra/dev/kubernetes/apps/workloads/ingress.yaml) and [UI Deployment and Service](../infra/shared/kubernetes/apps/deployments/ui.yaml).

The [dev NetworkPolicies](../infra/dev/kubernetes/apps/workloads/network-policies.yaml) control traffic to selected pods when enforced by the cluster network plugin. The UI rule allows TCP port 8080 from any source that can reach the pod: it does not itself make a pod public, but it also does not restrict that port to the ALB. The backend rules allow UI-to-backend traffic and checkout-to-orders traffic on port 8080. NetworkPolicy rules are additive, and the actual path also depends on routes and security groups. The VPC CNI is configured with network-policy support in [network-policy.tf](../infra/shared/terraform/network-policy.tf).

Jenkins scans the relevant policy configuration as part of the manifest check, but the deployment stage updates an existing application's pod template only. It does not apply the NetworkPolicies, Services, or Ingress; those resources must be managed separately.

## Components and access

| Component | Responsibility |
| --- | --- |
| GitHub repository | Stores the source, the five Jenkinsfiles, Dockerfiles, and Kubernetes configuration. |
| [Webhook Relay](https://webhookrelay.com/) | Receives GitHub webhook events and forwards them to the private controller over the plugin's outbound connection. ([See how to set it up](../STEP_GUIDE.md#65-install-the-webhook-relay-plugin-and-create-the-jenkins-credentials).) |
| Jenkins controller | Receives the webhook, evaluates job configuration, schedules builds, and stores build results and artifacts. |
| Jenkins build agent | Runs the checkout, scanners, tests, Docker commands, and Kubernetes deployment. The jobs request the `docker-builder` label. |
| Docker Hub | Stores the five application images and their commit-SHA tags and digests. |
| EKS and Kubernetes | Authenticate and authorize the Jenkins role, then roll out the requested application image in `dev`. |
| Slack | Receives the job-result messages Jenkins attempts to send to `#build-notifications`. ([See how to set it up](#slack-notification-setup).) |

The Jenkins host runs on an EC2 instance in a private subnet without a public IP. Administrators access it through AWS Systems Manager. The [Jenkins Terraform configuration](../infra/shared/terraform/jenkins.tf) defines the host, instance role, EKS access entry, and the security-group rule for private Kubernetes API access.

The host role can describe the EKS cluster. Its EKS access entry maps the role to `loreon-pay-jenkins-dev`, and the [dev Role and RoleBinding](../infra/dev/kubernetes/jenkins/deployment-access.yaml) allow that group to inspect and patch the five named application Deployments. The role can also list dev ReplicaSets for rollback. The agent uses the host's AWS identity, creates a temporary kubeconfig, and connects to the Kubernetes API through the VPC's private path. The cluster also has a separately controlled public API endpoint for authorized external administration.

There are two related connections: the AWS CLI calls the **AWS EKS management API** to obtain the cluster's endpoint and certificate, then `kubectl` calls the **cluster's Kubernetes API** to read and update the Deployment. AWS identity permissions, network access, and Kubernetes authorization each have a role in making that second connection usable.

Jenkins stores the GitHub read credential, Docker Hub publishing credential, and Slack token in its credentials configuration. The Docker Hub token is supplied to the publishing step at runtime. The agent has Docker daemon access, which is powerful access to the host and should be restricted to trusted jobs and administrators.

### Jenkins plugins used in the flow

Jenkins plugins supply integrations and views used by the jobs:

| Plugin | Its role in this project |
| --- | --- |
| [GitHub](https://plugins.jenkins.io/github/) | Provides the GitHub hook trigger used to request Git SCM polling after a push event. |
| [Webhook Relay](https://plugins.jenkins.io/webhook-relay/) | Subscribes to the Relay bucket and forwards incoming events to Jenkins without a public controller IP. |
| [Pipeline: Stage View](https://plugins.jenkins.io/pipeline-stage-view/) | Displays the stages and their results for each build, so an engineer can see where a run passed, became unstable, or failed. |
| [Slack Notification](https://plugins.jenkins.io/slack/) | Provides `slackSend`, the step used to post each build result to `#build-notifications`. |

The Stage View is a display of the pipeline's progress; the Jenkinsfile defines the stages themselves. Slack notifications are configured with a bot token stored as a Jenkins credential. The `post` block in each Jenkinsfile sends the job result after the pipeline runs.

| Webhook Relay subscribed | GitHub trigger selected |
| :---: | :---: |
| [![Webhook Relay subscribed in Jenkins](screenshots/75-jenkins-relay-subscribed.png)](screenshots/75-jenkins-relay-subscribed.png) | [![GitHub hook trigger and Pipeline script from SCM](screenshots/82-jenkins-ui-job-trigger.png)](screenshots/82-jenkins-ui-job-trigger.png) |

> [!NOTE]
> The images show the project's configured Jenkins instance. Use your own repository, Relay bucket, credentials, and Slack workspace when reproducing the setup.

## Jobs and triggers

A Jenkins **Pipeline job** reads a version-controlled Jenkinsfile. This keeps the delivery steps with the application source and lets reviewers see pipeline changes alongside application changes. The controller has one job for each service; every job uses its own source path and deploys only its corresponding application.

### Job configuration

Each job is created as a **Pipeline** and configured using the same pattern:

| Jenkins setting | Project configuration | Purpose |
| --- | --- | --- |
| Build trigger | **GitHub hook trigger for GITScm polling** | A forwarded GitHub event asks Jenkins to check the job's configured Git repository for relevant changes. |
| Definition | **Pipeline script from SCM** | Jenkins loads the pipeline definition from source control. SCM means source control management. |
| Git repository and credentials | The project's GitHub repository and the read-only `github-loreon-pay-read` credential. | Jenkins can retrieve the source and Jenkinsfile without using a write token. |
| Branch specifier | `*/single-EKS-cluster` | Selects the solution branch; use the branch that contains your own Jenkinsfiles. |
| Included Regions | The service's source directory and shared base Deployment manifest from the table below. | Limits Git polling to paths relevant to that job. |
| Script Path | The service's Jenkinsfile from the table below. | Tells Jenkins which pipeline to run. |
| Lightweight checkout | Unchecked; shallow cloning is not enabled. | The secret-scanning stages require a full Git history, which the agent checks before scanning. |
| Agent | `build-agent`, with the `docker-builder` label and one executor. | Runs the pipeline tools and Docker builds. The Jenkinsfile selects the label. |

The GitHub trigger, repository, branch, path filters, and script path are saved in each Jenkins job. The Jenkinsfile defines what happens once the job runs.

| Jenkins job | Jenkinsfile | Included Git paths | Test run by the pipeline |
| --- | --- | --- | --- |
| `loreon-pay-UI` | [UI](../src/ui/Jenkinsfile) | `src/ui/.*` and `infra/shared/kubernetes/apps/deployments/ui[.]yaml` | UI application context and Kubernetes metadata tests. |
| `loreon-pay-catalog` | [Catalog](../src/catalog/Jenkinsfile) | `src/catalog/.*` and `infra/shared/kubernetes/apps/deployments/catalog[.]yaml` | Go repository tests. |
| `loreon-pay-carts` | [Carts](../src/cart/Jenkinsfile) | `src/cart/.*` and `infra/shared/kubernetes/apps/deployments/carts[.]yaml` | Carts controller tests using a mocked service. |
| `loreon-pay-checkout` | [Checkout](../src/checkout/Jenkinsfile) | `src/checkout/.*` and `infra/shared/kubernetes/apps/deployments/checkout[.]yaml` | Jest tests. |
| `loreon-pay-orders` | [Orders](../src/orders/Jenkinsfile) | `src/orders/.*` and `infra/shared/kubernetes/apps/deployments/orders[.]yaml` | RabbitMQ queue-definition test. |

The source directory is `src/cart`, while the running service and Deployment are named `carts`. The tests listed above are the specific tests selected by these Jenkinsfiles; they are not a claim that every application test or the complete merchant journey runs in every pipeline.

### How a push reaches a job

1. GitHub sends a signed push webhook to the Webhook Relay bucket's public input.
2. A configured Relay function checks the GitHub SHA-256 signature against the shared webhook secret before forwarding the request.
3. The [Webhook Relay Jenkins plugin](https://plugins.jenkins.io/webhook-relay/) maintains an outbound subscription and forwards the event to Jenkins' GitHub webhook endpoint.
4. Jenkins evaluates the configured Git branch and the job's included paths. A matching change can schedule that service's job.

The webhook, Relay function, branch, and path filters are configured in GitHub, Webhook Relay, and Jenkins; the Jenkinsfiles themselves do not create those settings. A change only to the shared scan helper or an environment overlay is not covered by the included paths above. Update the filters or start the affected jobs explicitly when those files change. A job can also be started manually from Jenkins.

Each job prevents overlapping runs of **that same job**. Different jobs can be queued together; the demonstrated agent has one executor, so only one of those builds runs on that agent at a time.

### Upstream and downstream jobs

In Jenkins, an **upstream job** is a job configured to start another job; the job it starts is its **downstream job**. That relationship is separate from the order of stages inside a single Pipeline job.

The five Loreon Pay application jobs are independent: a GitHub change can schedule any job whose configured paths match, and none of the five Jenkinsfiles starts another application job. For example, a UI job failure does not automatically fail or prevent the catalog job. Jobs can wait in the same queue because they share one agent executor; waiting for an executor does not make one job the downstream job of another.

Inside each job, the stages still have an order. Checkout supplies the source to later checks; a successful build supplies an image to the scan and publication stages; publication supplies the recorded digest to the dev deployment. If a required stage fails, the later release stages do not run. The demonstration's Trivy findings are a defined exception: a completed scan with HIGH or CRITICAL findings marks the build unstable and still permits the dev release.

| Five separate application jobs | Stages within the UI job |
| :---: | :---: |
| [![Jenkins dashboard showing five application jobs](screenshots/117-jenkins-five-dev-deployment-builds.png)](screenshots/117-jenkins-five-dev-deployment-builds.png) | [![UI pipeline stage view](screenshots/118-jenkins-ui-dev-deployment-stages.png)](screenshots/118-jenkins-ui-dev-deployment-stages.png) |

The recorded UI build shows a yellow Trivy review and a completed deployment stage. The dashboard shows the five jobs' results; open a specific build to inspect its own stages and artifacts.

> [!TIP]
> An unstable build needs its report reviewed. Green deployment in Stage View confirms that stage completed; it does not make vulnerability findings disappear.

## Webhook Relay setup

<details>
<summary>View Webhook Relay setup steps</summary>

This is the project's step-by-step setup for forwarding signed GitHub push events to the private Jenkins controller. The Relay bucket has a public input; Jenkins subscribes to it using an outbound connection.

1. **Install the plugin and create a Relay token.** In Jenkins, open **Manage Jenkins → Plugins → Available plugins**, install **Webhook Relay**, then sign in to [Webhook Relay](https://my.webhookrelay.com/). Under **Access Tokens**, create a standalone token for the bucket you will use, such as `loreon-pay-jenkins`. The demonstrated configuration used the **Member** role, **All APIs**, that bucket as its bucket subscription, and `!none` for tunnel subscriptions. Copy its API key and secret securely.

   > [!NOTE]
   > The bucket subscription limits which events the token receives; it does not narrow the token's API access to that bucket. A Member token with All APIs can manage ordinary resources in the Relay account.

2. **Connect Jenkins to the bucket.** Open **Manage Jenkins → System → Webhook Relay**. Enable **Connect to Webhook Relay and forward webhooks to Jenkins**, enter the API key, API secret, and bucket name, and choose **GitHub (github-webhook/)** as the SCM preset. Select **Test Connection**, then **Apply**. Confirm **Connection Status** shows **Subscribed**, and use **Get Webhook URL** to copy your bucket's public input address.

3. **Create the signature-verification function.** In Webhook Relay, open **Functions → Create Function → JavaScript → Scratch**. Create a function such as `loreon-pay-github-signature` and save this code:

   ```javascript
   const secure = require("secure");

   const secret = cfg.get("WEBHOOK_SECRET");
   const signature = r.headers["X-Hub-Signature-256"];

   const valid = secret && signature && secure.verifyHMAC(
     "sha256",
     secret,
     r.body,
     signature,
     { prefix: "sha256=" }
   );

   if (!valid) {
     r.setResponseStatus(401);
     r.setResponseBody("Invalid webhook signature");
     r.stopForwarding();
   }
   ```

   The function verifies the signature against a shared secret and stops a request that is missing a valid signature.

4. **Set a shared secret and attach the function.** Generate a new secret without printing it. For example, in PowerShell:

   ```powershell
   $relayBytes = New-Object byte[] 32
   $relayRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
   try {
       $relayRng.GetBytes($relayBytes)
   }
   finally {
       $relayRng.Dispose()
   }
   $relaySecret = [Convert]::ToBase64String($relayBytes)
   Set-Clipboard -Value $relaySecret
   ```

   In the function's **Config variables**, create `WEBHOOK_SECRET` and paste the value. Then open **Buckets → your bucket → Routing → Inputs** and attach the signature function to the public input. Keep the PowerShell window open so you can copy the same secret for GitHub using `Set-Clipboard -Value $relaySecret`.

5. **Configure GitHub.** In the repository, open **Settings → Webhooks → Add webhook**. Set the payload URL to your Relay bucket's public input, choose `application/json`, paste the same secret into **Secret**, keep SSL verification enabled, select **Just the push event**, and leave the webhook active.

6. **Verify delivery.** Check **Recent Deliveries** in GitHub and the bucket logs in Webhook Relay: the signed GitHub ping should receive HTTP `200`. To check that an unsigned request is rejected, replace `<your-relay-input-url>` and run this in PowerShell:

   ```powershell
   curl.exe -i -X POST -H "Content-Type: application/json" --data "{}" "<your-relay-input-url>"
   ```

   The unsigned request should receive HTTP `401`. After the application jobs are configured, make an intentional change in an included service path and verify that the corresponding job is scheduled.

> [!WARNING]
> Keep the Relay API secret, webhook secret, and other credentials out of Git, screenshots, and shared messages. The Relay input URL and Jenkins access settings belong to your own environment.

</details>

## Slack notification setup

<details>
<summary>View Slack notification setup steps</summary>

The [Slack Notification plugin](https://plugins.jenkins.io/slack/) uses a Slack app's bot token to send Jenkins results to a channel. In this project, the setup is:

1. Create a Slack channel such as `#build-notifications`. In Jenkins, open **Manage Jenkins → Plugins → Available plugins** and install **Slack Notification**.
2. In [Slack API](https://api.slack.com/apps), create a Slack app for your workspace. Under **OAuth & Permissions**, add the bot scopes `channels:read` and `chat:write`, install the app to the workspace, and copy its **Bot User OAuth Token**. Add the app to the notification channel.
3. In Jenkins, open **Manage Jenkins → Credentials → System → Global credentials → Add Credentials**. Select **Secret text**, paste the bot token, and give it an ID such as `slack-jenkins-bot` and a description such as `Slack bot for Jenkins build notifications`.
4. Open **Manage Jenkins → System → Slack** and enter your workspace name—the part before `.slack.com`—as well as the channel name. Select the credential by its description, check **Custom slack app bot user**, and save the settings.
5. Select **Test Connection** and confirm that Jenkins reports success and the channel receives the test message. The application Jenkinsfiles' `post` block then sends the build result, job name, build number, and link after a run.

| Slack connection configured | Application build notifications |
| :---: | :---: |
| [![Slack connection test in Jenkins](screenshots/113-jenkins-slack-test-connection.png)](screenshots/113-jenkins-slack-test-connection.png) | [![Application build notifications in Slack](screenshots/120-slack-dev-pipeline-notifications.png)](screenshots/120-slack-dev-pipeline-notifications.png) |

The example messages show **UNSTABLE** results from the demonstration builds. The notification reports a result; it does not replace reviewing the Jenkins console and archived scan report.

</details>

## UI Jenkinsfile walkthrough

The following snippets come from the [UI Jenkinsfile](../src/ui/Jenkinsfile). Groovy blocks describe Jenkins Pipeline configuration; Bash blocks show commands executed on the Linux build agent inside `sh` steps. They are excerpts for explanation, so read them in the context of the complete file rather than treating each excerpt as a standalone pipeline.

The table follows the stage order shown in Jenkins. Open each section below it to see the commands and explanation.

| Order | Stage | Purpose |
| --- | --- | --- |
| 1 | Checkout | Obtain the configured source and identify its commit. |
| 2 | Check agent tools | Verify the required scanners, Docker access, and Git history. |
| 3 | Check for secrets | Examine the selected paths in Git history. |
| 4 | Check Dockerfile and source | Check the image recipe and application code. |
| 5 | Check Kubernetes manifest | Render and scan the service's dev configuration. |
| 6 | Run application tests | Run the tests selected for the service. |
| 7 | Build release image | Build the image tagged with the source commit. |
| 8 | Scan release image | Scan the image for HIGH and CRITICAL vulnerabilities. |
| 9 | Publish and record release | Push the image and archive its commit and digest. |
| 10 | Deploy and verify | Update the matching dev Deployment and check its rollout. |
| After the stages | Post action | Send the final job result to Slack. |

### Pipeline, agent, and options

<details>
<summary>View commands and explanation</summary>

```groovy
pipeline {
    agent { label 'docker-builder' }

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }
    // environment, stages, and post follow
}
```

`pipeline` defines the Declarative Pipeline. The `agent` label selects a suitable Jenkins worker and reserves its executor for the run. `skipDefaultCheckout(true)` lets the file perform an explicit checkout as a visible stage. `disableConcurrentBuilds()` avoids overlapping releases from the same job. `buildDiscarder` keeps the latest 20 builds for that job, so reports needed longer must be saved elsewhere.

```groovy
environment {
    IMAGE_OWNER = 'ohjayy'
    SERVICE = 'ui'
    SERVICE_DIR = 'src/ui'
    SERVICE_MANIFEST = 'infra/shared/kubernetes/apps/deployments/ui.yaml'
}
```

These values identify the Docker Hub owner, the Kubernetes service, its source directory, and its base manifest. Change the owner and environment-specific settings when using a different registry account or cluster.

</details>

### 1. Checkout

<details>
<summary>View commands and explanation</summary>

```groovy
deleteDir()
checkout scm
script {
    env.TRIVY_SCAN_STATUS = 'NOT_RUN'
    env.SOURCE_SHA = sh(
        script: 'git rev-parse HEAD',
        returnStdout: true
    ).trim()
    env.IMAGE_REF = env.IMAGE_OWNER + '/loreon-pay-' + env.SERVICE + ':' + env.SOURCE_SHA
    env.TEST_IMAGE = 'loreon-pay-' + env.SERVICE + '-test:' + env.BUILD_NUMBER
    currentBuild.description = env.SERVICE + ' | Commit ' + env.SOURCE_SHA.take(12)
}
```

`deleteDir()` clears the job workspace so old outputs do not become this build's results. `checkout scm` uses the repository, branch, and credentials configured in the job. The pipeline initializes the Trivy status to `NOT_RUN` and reads the full checked-out Git commit SHA.

`IMAGE_REF` tags the release image with that SHA, for example `ohjayy/loreon-pay-ui:<commit-sha>`. `TEST_IMAGE` is a local image used for tests and named with the Jenkins build number. The build description shows a shortened commit for quick identification.

</details>

### 2. Check agent tools

<details>
<summary>View commands and explanation</summary>

```bash
for tool in git docker trufflehog gitleaks hadolint trivy semgrep checkov kube-linter kubectl; do
    command -v "$tool" >/dev/null || {
        echo "Required tool is missing: $tool"
        exit 1
    }
done
```

The stage checks that the listed programs are available before doing release work. It also checks the Checkov Python environment at `/opt/checkov/bin/python`, access to the Docker server, Docker Buildx, and that the Git checkout is not shallow. A full checkout is required for the history scans. AWS CLI is used in the later deployment stage, so it must also be installed even though this loop does not check for it.

</details>

### 3. Check for secrets

<details>
<summary>View commands and explanation</summary>

The UI job writes an include-path file for `src/ui`, its Deployment manifest, and the shared scan helper. [TruffleHog](https://github.com/trufflesecurity/trufflehog) scans the Git history for verified secrets in those paths:

```bash
trufflehog --no-update git file://. --branch HEAD \
    --include-paths secret-scan-paths.txt --results=verified \
    --fail --fail-on-scan-errors >/dev/null 2>&1
```

The pipeline stops when this command returns a finding or an error. Its output is suppressed to avoid printing secret values; investigate a failure securely. Because this command requests **verified** results, a pass does not prove that no unverified or unsupported secret exists.

[Gitleaks](https://github.com/gitleaks/gitleaks) also checks the selected paths in Git history:

```bash
gitleaks git --redact=100 --exit-code=2 \
    --log-opts="HEAD -- $SERVICE_DIR $SERVICE_MANIFEST infra/shared/kubernetes/apps/prepare_service_scan.py" .
```

The command redacts the secret value and uses exit code `2` for findings. The Jenkinsfile records **Gitleaks review** in the build description and continues when that code is returned. A different nonzero result stops the job. A Gitleaks review is therefore not an automatic publication block in this demonstration; a person still needs to investigate and rotate an exposed credential where appropriate.

</details>

### 4. Check Dockerfile and source

<details>
<summary>View commands and explanation</summary>

```bash
hadolint --failure-threshold error "$SERVICE_DIR/Dockerfile"
semgrep scan --config p/security-audit --error "$SERVICE_DIR" \
    infra/shared/kubernetes/apps/prepare_service_scan.py
```

[Hadolint](https://github.com/hadolint/hadolint) checks the service's Dockerfile. The configured threshold fails the command for error-level violations; lower-severity output still deserves review. [Semgrep](https://semgrep.dev/docs/) checks the service source and the shared Python helper against its security-audit rules. The `--error` option causes reported findings to fail this step. A scanner execution error also stops the shell step.

</details>

### 5. Check Kubernetes manifest

<details>
<summary>View commands and explanation</summary>

```bash
scan_dir="$(mktemp -d)"
trap 'rm -rf "$scan_dir"' EXIT
kubectl kustomize infra/dev/kubernetes/apps/workloads > "$scan_dir/workloads.yaml"
/opt/checkov/bin/python infra/shared/kubernetes/apps/prepare_service_scan.py \
    "$SERVICE" "$scan_dir/workloads.yaml" \
    infra/dev/kubernetes/apps/secret-access.yaml \
    > "$scan_dir/service.yaml"
checkov -f "$scan_dir/service.yaml" --framework kubernetes --quiet
kube-linter lint "$scan_dir/service.yaml"
```

`kubectl kustomize` renders the [dev workload overlay](../infra/dev/kubernetes/apps/workloads/kustomization.yaml) into a temporary YAML file. The [scan preparation script](../infra/shared/kubernetes/apps/prepare_service_scan.py) selects the current Deployment and relevant supplied resources, such as its Service, service account, referenced configuration, autoscaler, and matching NetworkPolicies. It also reads the supplied [dev secret-access configuration](../infra/dev/kubernetes/apps/secret-access.yaml).

[Checkov](https://www.checkov.io/7.Scan%20Examples/Kubernetes.html) and [KubeLinter](https://github.com/stackrox/kube-linter) examine the selected configuration for their respective security and configuration checks. Either command failing stops the stage. The temporary files are removed when the shell exits. Rendering and scanning do not create or update Kubernetes resources.

</details>

### 6. Run application tests

<details>
<summary>View commands and explanation</summary>

```bash
docker build --target build-env -t "$TEST_IMAGE" "$SERVICE_DIR"
docker run --rm "$TEST_IMAGE" ./mvnw -B \
    -Dtest=UiApplicationTests,KubernetesMetadataProviderTests test
```

The first command builds the `build-env` stage from the [UI Dockerfile](../src/ui/Dockerfile), which contains the tools and source needed for the tests. The second runs the selected Maven tests in a temporary container and removes the container afterwards. A failed test stops the release.

The other jobs use their own service-specific test commands:

| Application | Docker build target | Command run inside the test container |
| --- | --- | --- |
| UI | `build-env` | `./mvnw -B -Dtest=UiApplicationTests,KubernetesMetadataProviderTests test` |
| Catalog | `build-env` | `go test ./repository` |
| Carts | `build-env` | `./mvnw -B -Dtest=CartsControllerTests test` |
| Checkout | `build` | `yarn jest --runInBand` |
| Orders | `build-env` | `./mvnw -B -Dtest=RabbitMQMessagingConfigTests test` |

Checkout invokes Jest directly because its package's default test script is not the test command used by the pipeline. The catalog tests do not require a live database, and the orders test checks the queue configuration without contacting a broker.

</details>

### 7. Build release image

<details>
<summary>View commands and explanation</summary>

```bash
docker build -t "$IMAGE_REF" "$SERVICE_DIR"
```

Docker builds the service's release image and tags it with the source commit SHA recorded during checkout. The test image and release image serve different purposes: the former runs tests, and the latter is the image scanned and published.

</details>

### 8. Scan release image

<details>
<summary>View commands and explanation</summary>

```bash
trivy image --image-src docker --scanners vuln \
    --severity HIGH,CRITICAL --exit-code 0 \
    --format json --output trivy-image-report.json "$IMAGE_REF"
```

[Trivy](https://trivy.dev/docs/latest/target/container_image/) scans the local Docker image for HIGH and CRITICAL vulnerability findings and writes a JSON report. `--exit-code 0` allows the scan to produce the report even when it finds vulnerabilities; it does not mean an execution error is acceptable. Jenkins archives `trivy-image-report.json` before evaluating it:

```groovy
archiveArtifacts artifacts: 'trivy-image-report.json', fingerprint: true
```

The pipeline then converts the report to a table and reserves exit code `42` for findings:

```bash
trivy convert --format table --scanners vuln \
    --severity HIGH,CRITICAL --exit-code 42 trivy-image-report.json
```

Jenkins uses the command's return status to select the result:

```groovy
if (reportStatus == 42) {
    env.TRIVY_SCAN_STATUS = 'FINDINGS'
    currentBuild.description += ' | Trivy review'
    unstable('Trivy found HIGH or CRITICAL vulnerabilities. Review the archived report before production.')
} else if (reportStatus == 0) {
    env.TRIVY_SCAN_STATUS = 'CLEAR'
    echo 'Trivy found no HIGH or CRITICAL image vulnerabilities.'
} else {
    error('Trivy could not evaluate the image report (exit ' + reportStatus + ').')
}
```

| Report outcome | Jenkins behavior in the dev demonstration |
| --- | --- |
| No HIGH or CRITICAL findings | Set `TRIVY_SCAN_STATUS` to `CLEAR` and continue. |
| HIGH or CRITICAL findings | Set it to `FINDINGS`, mark the build **UNSTABLE**, and continue to publication and dev deployment. |
| Scan, report conversion, or other evaluation error | Fail the job and stop before publication or deployment. |

An unstable result does not mean the vulnerabilities are fixed or acceptable for production. The team must inspect the archived report and remediate the findings. This stage scans the local image before publication; the separate production example rescans the published image by digest.

</details>

### 9. Publish and record release

<details>
<summary>View commands and explanation</summary>

Jenkins supplies the Docker Hub credential to this stage using `withCredentials`. The shell uses a temporary Docker configuration and passes the token through standard input:

```bash
DOCKER_CONFIG="$(mktemp -d)"
export DOCKER_CONFIG
trap 'rm -rf "$DOCKER_CONFIG"' EXIT
printf '%s' "$HUB_TOKEN" |
    docker login --username "$HUB_USER" --password-stdin

docker push "$IMAGE_REF"
docker buildx imagetools inspect "$IMAGE_REF" > registry-image.txt
digest=$(awk '$1 == "Digest:" {print $2; exit}' registry-image.txt)
printf '%s\n' "$digest" | grep -Eq '^sha256:[0-9a-f]{64}$'
```

The temporary Docker configuration prevents the registry login from being left in the normal Docker configuration after this shell step. The push publishes the commit-tagged image. Buildx then looks up the registry digest, and the pipeline checks that it has the expected SHA-256 format.

The job writes `release-images.txt` with the source commit and the service's registry digest:

```bash
printf 'commit=%s\n' "$SOURCE_SHA" > release-images.txt
printf '%s=%s/loreon-pay-%s@%s\n' \
    "$SERVICE" "$IMAGE_OWNER" "$SERVICE" "$digest" >> release-images.txt
```

For UI, the file has the following shape:

```text
commit=<full-source-commit>
ui=ohjayy/loreon-pay-ui@sha256:<published-image-digest>
```

Jenkins archives and fingerprints the record:

```groovy
archiveArtifacts artifacts: 'release-images.txt', fingerprint: true
```

The commit tag helps identify the source used for the build. The digest identifies the registry image used by deployment. A registry tag can be moved; the digest is the specific image reference to compare with Kubernetes.

</details>

### 10. Deploy and verify

<details>
<summary>View commands and explanation</summary>

The deployment stage runs only after a completed Trivy scan:

```groovy
if (!(env.TRIVY_SCAN_STATUS in ['CLEAR', 'FINDINGS'])) {
    error('Dev deployment blocked: the Trivy scan did not complete.')
}
```

`FINDINGS` is permitted for this **dev demonstration** and leaves the build unstable. An incomplete or failed scan does not satisfy the guard.

The shell then confirms that `release-images.txt` belongs to the checked-out source commit and extracts the current service's digest:

```bash
grep -Fx "commit=$SOURCE_SHA" release-images.txt >/dev/null
image=$(awk -F= -v name="$SERVICE" '$1 == name {print $2}' release-images.txt)
case "$image" in
    "$IMAGE_OWNER/loreon-pay-$SERVICE"@sha256:*) ;;
    *) echo "No recorded image digest for $SERVICE."; exit 1 ;;
esac
```

It renders the dev overlay and extracts exactly one Deployment with the current service's name:

```bash
kubectl kustomize infra/dev/kubernetes/apps/workloads > "$deploy_dir/workloads.yaml"
awk -v name="$SERVICE" '
    /^---[[:space:]]*$/ {
        if (deployment && service) {printf "%s", doc; count++}
        doc=""; deployment=0; service=0; next
    }
    {doc=doc $0 "\n"}
    /^kind: Deployment[[:space:]]*$/ {deployment=1}
    $0 == "  name: " name {service=1}
    END {if (deployment && service) {printf "%s", doc; count++}; if (count != 1) exit 1}
' "$deploy_dir/workloads.yaml" > "$deploy_dir/deployment.yaml"
```

The `awk` command collects YAML documents, selects the one with the matching Deployment kind and name, and fails unless exactly one is found. The expected Deployment must already exist in the cluster. The image and pod settings are prepared locally from that rendered Deployment; the job does not apply the entire overlay.

```bash
export KUBECONFIG="$deploy_dir/kubeconfig"
aws eks update-kubeconfig --region eu-west-1 --name loreon-pay \
    --kubeconfig "$KUBECONFIG"
```

This creates an isolated connection file in the temporary directory. The AWS CLI obtains the cluster connection details using the Jenkins host role; Kubernetes authorization is then evaluated using the EKS access entry and dev RoleBinding.

The job reads the existing Deployment's unique ID and pod template, then prepares the desired pod template with the recorded image digest:

```bash
uid=$(kubectl -n dev get "deployment/$SERVICE" -o jsonpath='{.metadata.uid}')
before=$(kubectl -n dev get "deployment/$SERVICE" -o jsonpath='{.spec.template}')
desired=$(kubectl set image --local -f "$deploy_dir/deployment.yaml" "$SERVICE=$image" \
    -o jsonpath='{.spec.template}')
```

The `--local` option prepares the desired template from the rendered file; it does not update the cluster. The job writes a JSON patch that tests that the Deployment ID and previous pod template still match before replacing the template:

```bash
printf '[{"op":"test","path":"/metadata/uid","value":"%s"},{"op":"test","path":"/spec/template","value":%s},{"op":"replace","path":"/spec/template","value":%s}]\n' \
    "$uid" "$before" "$desired" > "$deploy_dir/patch.json"
```

It first performs a server-side dry run, then submits the patch and saves the returned template:

```bash
kubectl -n dev patch "deployment/$SERVICE" --type=json \
    --dry-run=server --patch-file "$deploy_dir/patch.json"
if ! after=$(kubectl -n dev patch "deployment/$SERVICE" --type=json \
    --patch-file "$deploy_dir/patch.json" -o jsonpath='{.spec.template}'); then
    echo "Could not confirm the update; inspect the Deployment before retrying."
    exit 1
fi
```

The test operations help prevent overwriting a concurrent change between the read and the update. If the actual patch cannot be confirmed, the job stops and asks the operator to inspect the Deployment.

Finally, the job waits up to 300 seconds for the rollout, checks that the Deployment refers to the recorded image digest, and checks that its pod template matches the applied result:

```bash
if kubectl -n dev rollout status "deployment/$SERVICE" --timeout=300s &&
   [ "$(kubectl -n dev get "deployment/$SERVICE" -o jsonpath='{.spec.template.spec.containers[0].image}')" = "$image" ] &&
   [ "$(kubectl -n dev get "deployment/$SERVICE" -o jsonpath='{.spec.template}')" = "$after" ]; then
    echo "dev/$SERVICE is ready with the recorded image."
else
    echo "Deployment verification failed for dev/$SERVICE."
    current=$(kubectl -n dev get "deployment/$SERVICE" -o jsonpath='{.spec.template}') || {
        echo "Could not inspect the Deployment; check it before retrying."
        exit 1
    }
    current_uid=$(kubectl -n dev get "deployment/$SERVICE" -o jsonpath='{.metadata.uid}')
    if [ "$uid" = "$current_uid" ] && [ "$before" != "$after" ] && [ "$after" = "$current" ]; then
        kubectl -n dev rollout undo "deployment/$SERVICE" &&
            kubectl -n dev rollout status "deployment/$SERVICE" --timeout=300s || \
            echo "Rollback could not be verified; inspect the Deployment."
    else
        echo "No change to undo, or a separate change occurred; inspect the Deployment."
    fi
    exit 1
fi
```

If verification fails, the Jenkinsfile attempts `kubectl rollout undo` only when the Deployment is still the same object, this run changed the template, and no separate change has replaced its result. It then checks the rollback rollout. If those conditions are not met, or the current state cannot be inspected, the job stops for an operator to review. A rollback is therefore conditional, not a guaranteed recovery; database changes are outside this rollback.

A successful rollout check verifies Kubernetes deployment readiness and the image and template checks in the Jenkinsfile. It does not exercise the complete merchant journey or prove that every downstream dependency is healthy.

</details>

### 11. Send a Slack notification

<details>
<summary>View commands and explanation</summary>

The `post` block runs its `always` section after the pipeline completes:

```groovy
def result = currentBuild.currentResult
def colors = [SUCCESS: 'good', UNSTABLE: 'warning', FAILURE: 'danger']
def color = colors[result] ?: 'danger'

def buildLink = env.BUILD_URL.replace(
    'http://localhost:8080/',
    'http://127.0.0.1:18085/'
)

slackSend channel: '#build-notifications', color: color,
    message: "${env.JOB_NAME} #${env.BUILD_NUMBER}: ${result} (${buildLink})",
    failOnError: false
```

The job sends the result, job name, build number, and build link to `#build-notifications`. Success is green, unstable is yellow, failure is red, and other results use the fallback color. `failOnError: false` means a Slack delivery problem does not by itself fail the build, so check Slack separately if a notification is missing.

The current Jenkinsfile rewrites `http://localhost:8080/` in the message link to `http://127.0.0.1:18085/`. That address works only for a viewer with the corresponding local Systems Manager tunnel. If the controller URL or access method changes, update and test the message link for the team's chosen access path. The [Slack Notification plugin](https://plugins.jenkins.io/slack/) supplies the `slackSend` step.

</details>

## Results, release records, and recovery

| Result or artifact | Meaning and action |
| --- | --- |
| `SUCCESS` | Jenkins completed the configured steps without marking the build unstable. It is not a substitute for application-level verification. |
| `UNSTABLE` | The dev image scan can mark a completed run unstable for HIGH or CRITICAL findings. Inspect the report; dev publication and deployment can still complete. |
| `FAILURE` | A required step failed. Read the stage and console output; whether anything was deployed depends on where the failure occurred. |
| `trivy-image-report.json` | The vulnerability report for the locally built release image. Review and retain it while the build is still available. |
| `release-images.txt` | The checked-out source commit and published image digest for this service. Compare it with that build and the Kubernetes Deployment. |

Open the **specific build number** in Jenkins and view its archived artifacts; a job-level “last successful” link may refer to a different build than the one being investigated. To confirm a release, compare the service's digest in `release-images.txt` with the image shown for the corresponding `dev` Deployment, then check its rollout and exercise the application.

The pipeline checks the rollout of the Deployment it changes and may attempt the conditional rollback described above. Keep the earlier release record and image available for a deliberate recovery, inspect the live state before intervening, and verify the application afterwards. The [runbook](../RUNBOOK.md) and [handover](../HANDOVER.md) provide the operational context and known limitations.

Before changing a Jenkinsfile, use the [Jenkinsfile linter guide](JENKINSFILE_LINTER.md). The linter validates Declarative Pipeline structure; it does not run the commands or prove that a deployment will work.

## Staging-QA and production

All three environments are namespaces in the same EKS cluster. They can use the same private network path when using the same Jenkins host, but each namespace needs its own authorized identity or group, Role, and RoleBinding. The active Jenkinsfiles in this repository deploy only to `dev`; existing manual deployments in other namespaces do not make Jenkins promotion active there.

The repository includes separate examples for [staging-QA](jenkins-deployment-examples/staging-qa-stage.groovy) and [production](jenkins-deployment-examples/production-stage.groovy), plus [staging permissions](../infra/staging-qa/kubernetes/jenkins/deployment-access.yaml) and [production permissions](../infra/production/kubernetes/jenkins/deployment-access.yaml). These example stages are not executed merely because the files exist. Follow the instructions in the examples to grant and verify access, adapt and validate the Jenkinsfiles, and test the stages before enabling them.

The proposed production example is automated: after the staging checks, it scans the same published image digest and blocks production for HIGH or CRITICAL findings, a failed scan, or an invalid or incomplete report. It has no manual approval pause. The example and its safeguards must be implemented and tested before relying on them; the current dev demonstration policy is not a production security gate.

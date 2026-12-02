# Jenkins deployment examples

This directory contains optional Jenkins stages for promoting an application image from development to staging-QA and production. The files are examples for the engineers who take over the project: Jenkins does not run them simply because they are in this directory.

The active [application Jenkinsfiles](../../src/) build, scan and publish an image, then deploy it to `dev`. The staging and production stages below have not been added to those jobs or verified as automated deployments. Staging-QA and production were deployed manually during the demonstration.

| Example | Purpose |
| --- | --- |
| [staging-qa-stage.groovy](staging-qa-stage.groovy) | Deploy the image recorded by the current build to `staging-qa` and check its rollout. |
| [production-stage.groovy](production-stage.groovy) | Check the staging result, rescan that image digest and deploy to `production` only when its checks pass. |

## How the stages fit together

Each of the five applications has its own Jenkins job and Jenkinsfile. After the examples are adopted for a job, its intended flow is:

```text
Build, scan and publish -> deploy to dev -> deploy to staging-QA
                                             |
                                             v
                                  rescan the same image -> deploy to production
```

The stages promote **one application's image within the same build**. They do not wait for the other application jobs or select an image from an earlier build. The existing job records the source commit and immutable image digest in `release-images.txt`; the staging stage checks that record and uses the digest. The production stage requires that same digest to have passed the staging rollout in the current build, and checks the live staging Deployment again before updating production.

> [!WARNING]
> Once copied into an active Jenkinsfile, these stages can run automatically on subsequent builds. A commit and push can trigger a job through the configured webhook. Review and test the changes and grant the required access before enabling each environment.

There is no manual approval or per-build environment-selection switch in the examples. If staging succeeds and the production stage is present, production proceeds automatically when its checks pass.

## What each stage checks

### Staging-QA

1. Confirms the current build's image scan completed and the release record identifies the expected commit and application image digest. The example accepts both `CLEAR` and `FINDINGS` scan results, matching the development demonstration policy; an incomplete scan blocks staging.
2. Renders the staging workload and secret-access configuration, then checks the selected application's manifests with Checkov and KubeLinter.
3. Updates that application's existing Deployment with the recorded digest and the staging pod configuration. It checks that the rollout completes and the Deployment still contains the expected image and settings.
4. Records the verified digest for the production stage. If verification fails after a change, the stage attempts a guarded rollback when the Deployment still matches the change it made, then fails the build.

### Production

1. Requires the staging stage in the same build to have verified the same digest, and checks the production manifests with Checkov and KubeLinter.
2. Uses Trivy to scan the **published registry digest** for HIGH and CRITICAL vulnerabilities and archives `trivy-production-image-report.json`.
3. Blocks deployment if the scan fails, the report is missing or fails its validation, or the report contains HIGH or CRITICAL findings. This example provides no vulnerability exception.
4. Checks that staging still uses the verified digest, updates the existing production Deployment, and verifies the rollout. On a failed rollout it attempts the same guarded rollback, then fails the build.

The production example scans `linux/amd64`, as used by the demonstrated application nodes. Adapt and test the scan for every platform you intend to deploy. The checks confirm the application's Deployment rollout; they do not automatically exercise the complete merchant journey. Add and test that acceptance check if it is required before production.

## Before adopting the examples

- **Prepare the environments.** Create the target namespaces and application Deployments, and configure the corresponding data services, secrets, network access and workload overlays. The examples update existing Deployments; they do not create the environments.
- **Grant the Jenkins identity access.** The agent needs AWS credentials that can describe the EKS cluster, connectivity to its Kubernetes API, and namespace-scoped permissions for the application Deployments. Review the prepared [staging-QA](../../infra/staging-qa/kubernetes/jenkins/deployment-access.yaml) and [production](../../infra/production/kubernetes/jenkins/deployment-access.yaml) Role and RoleBinding examples. Production also needs permission to read the staging Deployment. Configure the corresponding EKS access entry and verify the effective permissions before use; the YAML files alone do not grant the AWS role cluster access.
- **Check the agent and registry.** The examples use AWS CLI, `kubectl`, Checkov, KubeLinter, Trivy and `/opt/checkov/bin/python`, along with the existing job's tools. The agent must be able to reach the registry and obtain Trivy's vulnerability data.
- **Adapt project-specific values.** Review the hard-coded cluster name `loreon-pay`, region `eu-west-1`, namespace names, overlay paths and registry naming convention in the examples. The current jobs supply `SERVICE`, `IMAGE_OWNER`, `SOURCE_SHA` and `TRIVY_SCAN_STATUS`, and produce `release-images.txt`. The digest in that file must match the job's service and image owner.
- **Protect the release sequence.** Add `disableRestartFromStage()` to the existing top-level `options` block so a restarted run cannot skip the earlier release and staging stages. For the current [UI Jenkinsfile](../../src/ui/Jenkinsfile), the surrounding block becomes:

  ```groovy
  options {
      skipDefaultCheckout(true)
      disableConcurrentBuilds()
      disableRestartFromStage()
      buildDiscarder(logRotator(numToKeepStr: '20'))
  }
  ```

  Add the line to the existing block; do not create a second `options` block. Review the equivalent block in each application's Jenkinsfile.

## Adopt and test

1. Choose an application and review its Jenkinsfile: [UI](../../src/ui/Jenkinsfile), [catalog](../../src/catalog/Jenkinsfile), [carts](../../src/cart/Jenkinsfile), [checkout](../../src/checkout/Jenkinsfile), or [orders](../../src/orders/Jenkinsfile). The carts Jenkinsfile is in `src/cart` and uses the service name `carts`.
2. In a test branch and separate Jenkins job, copy the staging stage inside the existing `stages` block immediately after `Deploy and verify`. When testing production, place a test-only adaptation of the production stage immediately after staging. Keep the existing checkout, scan, publication and dev stages.
3. Use isolated non-production namespaces, configuration and credentials for testing. The production example explicitly targets the `production` namespace and overlay: adapt the test-only copy and its staging check to prepared test environments, and ensure the test identity cannot deploy to live production.
4. Validate the complete edited Jenkinsfile using the [Declarative Pipeline linter guide](../JENKINSFILE_LINTER.md). A successful lint checks syntax and structure; it does not run a scan, deploy an image or verify permissions.
5. Run controlled builds in the test job and inspect the stage results, release record, scan report and target Deployments. Exercise at least the following cases:

   | Test | Expected result |
   | --- | --- |
   | Missing or unsuccessful earlier scan, or a release record for a different image or commit | Staging stops before deployment. |
   | Staging rollout fails or staging no longer uses the recorded digest | Production does not deploy. |
   | Production scan fails, its report is invalid, or it reports HIGH or CRITICAL findings | Production does not deploy. |
   | Staging succeeds and the production scan is clear | The same digest is deployed to the test production environment and its rollout is checked. |
   | A deliberately failing rollout after an update | The stage fails and attempts rollback only when its guard conditions match; verify the previous revision separately. |

6. After the test results and access are reviewed, add and enable staging for the intended application job. Add production only after its checks, permissions and test results are ready. Control the job's webhook and other triggers while making these changes; restoring automatic triggering allows future matching builds to run the enabled stages.
7. For each release, compare the Deployment image digest with `release-images.txt`, review the archived Trivy reports and Jenkins result, and verify the application journey in the target environment.

Coordinate concurrent changes to the same Deployment. The update and rollback guards reduce the risk of overwriting another change, but they are not an atomic rollback lock. A Deployment rollback does not restore databases, messages, secrets or other resources.

For the project's access and operating guidance, see [HANDOVER.md](../../HANDOVER.md), [RUNBOOK.md](../../RUNBOOK.md) and the [Jenkins pipeline guide](../JENKINS_PIPELINE.md).

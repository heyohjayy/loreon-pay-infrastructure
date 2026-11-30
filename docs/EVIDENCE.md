# Demonstration and evidence

This page brings together selected evidence of the Loreon Pay deployment and verification, following the setup from cluster foundations through application operation and Jenkins automation. The screenshots are snapshots taken during the project; they do not represent the current state of resources. Select an image to view it at full size. All merchant and order details shown are fictional test data.

## Full project demonstration

[![Watch the Loreon Pay end-to-end demonstration](assets/loreon-pay-video-thumbnail.png)](https://drive.google.com/file/d/1ZoXSrOATSH4NFuTV_FlcUqYZo_CKNyuQ/view?usp=sharing)

## Cluster foundation

[![Three ready EKS worker nodes across availability zones](screenshots/03-eks-workers-ready.png)](screenshots/03-eks-workers-ready.png)

Three worker nodes are ready across three AWS availability zones.

## Secrets and network access

| Secret mounted into a pod | Network policy test |
| --- | --- |
| [![Secret mount test output](screenshots/10-secrets-manager-pod-mount.png)](screenshots/10-secrets-manager-pod-mount.png) | [![Kubernetes network policy test output](screenshots/11-network-policy-enforcement.png)](screenshots/11-network-policy-enforcement.png) |
| A test pod successfully mounts a secret from AWS Secrets Manager. | A test request times out with a deny policy and succeeds again after that policy is removed. |

## Traffic and worker scaling foundations

| AWS load balancer controller | Karpenter controller |
| --- | --- |
| [![Load balancer controller replicas running](screenshots/13-load-balancer-controller-replicas.png)](screenshots/13-load-balancer-controller-replicas.png) | [![Karpenter controller replicas ready](screenshots/14-karpenter-controller-ready.png)](screenshots/14-karpenter-controller-ready.png) |
| Both load balancer controller replicas are running on separate workers. | Both Karpenter controller replicas are ready; node scaling remains to be demonstrated. |

## Data services

| Environment-specific carts tables | Development catalog database |
| --- | --- |
| [![Dev and staging DynamoDB tables and pod identities](screenshots/15-nonproduction-cart-tables.png)](screenshots/15-nonproduction-cart-tables.png) | [![Development catalog RDS database available](screenshots/16-rds-catalog-available.png)](screenshots/16-rds-catalog-available.png) |
| The `dev` and `staging-qa` DynamoDB carts tables are active, with their pod identity associations listed. | The development MariaDB instance is available, encrypted and not publicly accessible. |

| Redis functional test | RabbitMQ functional test |
| --- | --- |
| [![Redis functional test succeeds](screenshots/18-redis-functional-test.png)](screenshots/18-redis-functional-test.png) | [![RabbitMQ quorum queue test succeeds](screenshots/20-rabbitmq-quorum-test.png)](screenshots/20-rabbitmq-quorum-test.png) |
| The development Redis test writes, reads and removes a test key. | The development RabbitMQ test reports success for a quorum queue. |

## Development release and merchant journey

The application images were built and published manually to Docker Hub, then deployed manually by image digest. The public development demonstration used the temporary AWS load balancer address over HTTP and fictional data.

| Application image repositories | Public development homepage |
| --- | --- |
| [![Five Loreon Pay image repositories on Docker Hub](screenshots/24-docker-hub-repositories.png)](screenshots/24-docker-hub-repositories.png) | [![Development homepage at the load balancer address](screenshots/27-public-demo-home.png)](screenshots/27-public-demo-home.png) |
| Repositories for UI, catalog, carts, checkout and orders contain images. | The homepage is reachable through the AWS load balancer. The address is temporary and the demonstration uses HTTP. |

| Development request confirmed | Development order recorded |
| --- | --- |
| [![Development go-live request confirmation](screenshots/25f-merchant-confirmation.png)](screenshots/25f-merchant-confirmation.png) | [![Development order verified in PostgreSQL](screenshots/26-orders-record-verified.png)](screenshots/26-orders-record-verified.png) |
| A fictional merchant completes the request through the port-forwarded development UI. | PostgreSQL returns the matching order, fictional merchant details and item. |

The public demo keeps the internal documentation and infrastructure pages unavailable:

| Documentation route | Infrastructure route |
| --- | --- |
| [![Public documentation route returns 404](screenshots/28a-public-documentation-404.png)](screenshots/28a-public-documentation-404.png) | [![Public infrastructure route returns 404](screenshots/28b-public-infrastructure-404.png)](screenshots/28b-public-infrastructure-404.png) |
| `/info` returns HTTP 404 through the public load balancer. | `/topology` returns HTTP 404 through the public load balancer. |

## Staging and QA promotion

The same five application image digests used in development were deployed to the `staging-qa` namespace. The staging catalog has its own database and login on the existing non-production MariaDB server. PostgreSQL, Redis and RabbitMQ run separately in the namespace, while carts uses its own staging DynamoDB table.

| Staging data services | Staging applications |
| --- | --- |
| [![Staging data service pods and volumes ready](screenshots/30b-staging-data-ready.png)](screenshots/30b-staging-data-ready.png) | [![Five staging applications ready with their image digests](screenshots/32-staging-application-ready.png)](screenshots/32-staging-application-ready.png) |
| PostgreSQL and Redis are ready, all three RabbitMQ replicas are ready, and the five persistent volume claims are bound. | All five application deployments and pods are ready; the image digests and worker nodes are shown. |

| Staging request confirmed | Staging order recorded |
| --- | --- |
| [![Staging go-live request confirmation](screenshots/33b-staging-request-confirmation.png)](screenshots/33b-staging-request-confirmation.png) | [![Staging order verified in PostgreSQL](screenshots/34-staging-order-record-verified.png)](screenshots/34-staging-order-record-verified.png) |
| A fictional staging request is confirmed through the port-forwarded UI. | PostgreSQL returns the matching order and five item rows, with quantities totalling eight. |

## Production data services

| Production catalog and credentials | Production data-service readiness |
| --- | --- |
| [![Production catalog status and data-service password initialization](screenshots/35-production-catalog-available.png)](screenshots/35-production-catalog-available.png) | [![Production data-service pods ready and storage claims bound](screenshots/37-production-data-ready.png)](screenshots/37-production-data-ready.png) |
| The MariaDB instance is available with Multi-AZ enabled and public access disabled; production data-service passwords were initialized. | PostgreSQL and Redis are `1/1` ready, RabbitMQ is `3/3` ready, and five persistent volume claims are bound. |

## Production application deployment

All five production application Deployments and pods are `1/1` ready. The image digests match the release used in staging.

[![Production application pods ready with the promoted image digests](screenshots/38-production-application-ready.png)](screenshots/38-production-application-ready.png)

| Production request confirmation | Production PostgreSQL record |
| --- | --- |
| [![Production go-live request confirmation](screenshots/39d-production-request-confirmation.png)](screenshots/39d-production-request-confirmation.png) | [![Production order verified in PostgreSQL](screenshots/40-production-order-record-verified.png)](screenshots/40-production-order-record-verified.png) |
| The UI confirms a fictional request containing three products, five units each. | PostgreSQL returns the matching order and three item rows, with quantities and costs matching the UI. |

## Resource usage baseline

Metrics Server reported CPU and memory usage for the application's pods across dev, staging, and production. These screenshots show a single sample before the scaling tests.

| Dev and platform pods | Production and staging pods |
| --- | --- |
| [![Pod metrics for dev and platform services](screenshots/41a-pod-metrics-dev-system.png)](screenshots/41a-pod-metrics-dev-system.png) | [![Pod metrics for production and staging](screenshots/41b-pod-metrics-staging-production.png)](screenshots/41b-pod-metrics-staging-production.png) |

The three workers' scheduled pod requests accounted for `84%`, `80%`, and `89%` of their allocatable CPU, and `65%`, `62%`, and `66%` of their allocatable memory, respectively. These requests are separate from the usage shown by Metrics Server.

| Worker in Zone `a` | Worker in Zone `b` | Worker in Zone `c` |
| --- | --- | --- |
| [![Zone a worker-node allocation](screenshots/42-worker-node-allocated-resources.png)](screenshots/42-worker-node-allocated-resources.png) | [![Zone b worker-node allocation](screenshots/43-worker-az-b-allocated-resources.png)](screenshots/43-worker-az-b-allocated-resources.png) | [![Zone c worker-node allocation](screenshots/44-worker-az-c-allocated-resources.png)](screenshots/44-worker-az-c-allocated-resources.png) |

## Production autoscaling setup

Five production HPAs reported CPU readings, and the application Deployments initially had one ready replica.

[![Production HPAs reporting CPU and application Deployments ready](screenshots/46-production-hpas-reporting.png)](screenshots/46-production-hpas-reporting.png)

## Monitoring stack installation

Helm reported the monitoring release as deployed. The monitoring pods were ready and both storage claims were bound.

| Helm installation | Monitoring pods and storage |
| --- | --- |
| [![Monitoring Helm release deployed](screenshots/47-monitoring-helm-installed.png)](screenshots/47-monitoring-helm-installed.png) | [![Monitoring pods ready and storage bound](screenshots/48-monitoring-pods-storage-ready.png)](screenshots/48-monitoring-pods-storage-ready.png) |

Grafana was accessed through a local port-forward, and its cluster dashboard displayed CPU and memory metrics. Prometheus reported all five production application targets as **UP**. Both RabbitMQ metrics endpoints showed all three broker targets as **UP**. A UI request-counter query returned routes and response statuses, including health checks and metrics scrapes. The filtered five-minute rate showed `0` requests per second for statuses `200`, `303`, and `404` before browsing, and increased for all three afterwards.

| Grafana home | Cluster dashboard |
| --- | --- |
| [![Grafana home after signing in](screenshots/49-grafana-home.png)](screenshots/49-grafana-home.png) | [![Grafana cluster CPU and memory dashboard](screenshots/50-grafana-cluster-dashboard.png)](screenshots/50-grafana-cluster-dashboard.png) |

| Application targets | RabbitMQ targets |
| --- | --- |
| [![Production application metrics targets up](screenshots/51-production-application-targets-up.png)](screenshots/51-production-application-targets-up.png) | [![Production RabbitMQ metrics targets up](screenshots/54-rabbitmq-metrics-targets-up.png)](screenshots/54-rabbitmq-metrics-targets-up.png) |

[![Production UI request rate after browsing](screenshots/57-production-ui-request-rate.png)](screenshots/57-production-ui-request-rate.png)

Grafana reports the **Loreon Pay - Production** dashboard as provisioned with 12 panels and a healthy Prometheus data source. Its panel queries were checked against Prometheus. After test traffic, the dashboard displayed a 28.8 ms average UI response time over the previous five minutes and an estimated one order event over the previous hour. It also showed three messages ready in the order queue and zero active consumers.

| Application and queue metrics after test traffic | Worker metrics |
| --- | --- |
| [![Production dashboard after test traffic](screenshots/60-grafana-production-after-traffic.png)](screenshots/60-grafana-production-after-traffic.png) | [![Production dashboard worker metrics](screenshots/59-grafana-production-workers.png)](screenshots/59-grafana-production-workers.png) |

Earlier, the production `orders-orders-queue` metric reported two messages at the time of the query. A subsequent check showed two messages ready for delivery and zero active consumers. This verifies the metrics and queue state; downstream message consumption remains unverified.

| Queue depth | Waiting messages and consumers |
| --- | --- |
| [![Production RabbitMQ queue depth](screenshots/55-rabbitmq-queue-depth.png)](screenshots/55-rabbitmq-queue-depth.png) | [![Production RabbitMQ waiting messages and consumers](screenshots/56-rabbitmq-ready-and-consumers.png)](screenshots/56-rabbitmq-ready-and-consumers.png) |

After the fictional go-live request `69460250-9106-4fcd-bd00-7dc436412057`, the production orders counter (`productId="*"`) increased from `0` to `1`. Three product-specific series each recorded one unit. These counters reset when the orders pod restarts.

| Before the request | After the request |
| --- | --- |
| [![Production orders counter before the test](screenshots/52-production-orders-counter-before.png)](screenshots/52-production-orders-counter-before.png) | [![Production orders counter after the test](screenshots/53-production-orders-counter-after.png)](screenshots/53-production-orders-counter-after.png) |

### Alert delivery and failed-pod test

The existing CPU and memory request-capacity alerts reached Slack in `#loreon-pay-monitoring`. These warnings compare pod requests with the allocatable capacity remaining after a worker-node loss; they do not show current resource usage.

[![Shared-cluster capacity alerts delivered to Slack](screenshots/61-monitoring-slack-capacity-alerts.png)](screenshots/61-monitoring-slack-capacity-alerts.png)

A deliberately failing production test pod triggered the `LoreonPodFailed` alert and a Slack notification. With the original one-minute notification check interval, the first notification and reminder were six minutes apart. After changing that interval to 15 seconds, a group update at 3:04:21 pm was followed by a reminder at 3:09:36 pm: **5 minutes 15 seconds** later. Times are in the Africa/Lagos timezone.

| Initial notification interval | Notification interval after adjustment |
| --- | --- |
| [![Failed-pod alert and initial reminder](screenshots/62-slack-pod-alert-initial-repeat.png)](screenshots/62-slack-pod-alert-initial-repeat.png) | [![Failed-pod alert and reminder after the interval adjustment](screenshots/63-slack-pod-alert-adjusted-repeat.png)](screenshots/63-slack-pod-alert-adjusted-repeat.png) |

An additional grouped notification contained both firing and resolved entries during the repeated test with a pod of the same name. After the test pod was removed, Slack reported the alert as resolved at 3:12:21 pm. This test exercises the failed-pod rule and Slack notification path; other alert conditions require separate checks.

[![Resolved failed-pod notification in Slack](screenshots/64-slack-pod-alert-resolved.png)](screenshots/64-slack-pod-alert-resolved.png)

## Controlled production UI load

A three-minute baseline sent 750 successful synthetic `GET /` requests through a local port-forward. The UI stayed at one replica. A second three-minute run ramped its request target from 10 to 25 and then 50 requests per second. It completed 4,735 successful requests; its highest measured completion rate was **33.3 requests per second over a 15-second interval**. The requested 50 requests per second was therefore not demonstrated.

During the ramp, the UI HPA reported CPU at 138% of its request against the 70% target, increased the Deployment from one replica to two, and both pods became ready on separate workers. After traffic stopped, the HPA returned the Deployment to one replica. No Karpenter NodeClaim was created. The separate Karpenter provisioning test was not run.

[![Production UI HPA scaling from one replica to two and back to one](screenshots/65-production-ui-hpa-scaling.png)](screenshots/65-production-ui-hpa-scaling.png)

The ramp's mean client-observed response time was 772.7 ms and its 95th percentile was 1,594 ms; these figures include the local port-forward and network path. The port-forward connected to one pod, so this is not a load-balanced capacity test or evidence of a particular concurrent-user capacity. These synthetic requests are included in the production UI request metrics; the current metrics do not identify them separately by user agent, so use the recorded test windows when interpreting the graphs.

## Development pod recovery and zone assessment

The development UI Deployment had one ready pod. After that pod was deleted, Kubernetes created a replacement on another worker. The replacement's Ready condition was recorded approximately **14.4 seconds** after the deletion request; a subsequent request to the development UI returned HTTP 200. This measures pod readiness recovery, not the duration of an end-to-end outage. Production UI readiness was checked separately.

The three baseline workers and RabbitMQ brokers were distributed across three Availability Zones. The production order queue reported a three-member quorum, with three messages ready and no active consumers at the time of inspection. A zone failure was not simulated, so message delivery and broker failover under that condition remain unverified.

The production PostgreSQL and Redis StatefulSets each had one replica. Their EBS volumes were in `eu-west-1b` and `eu-west-1a`, respectively, and an EBS volume cannot attach to a worker in another zone. The catalog's RDS MariaDB instance reported Multi-AZ enabled, with its primary in `eu-west-1b` and standby in `eu-west-1c`; an RDS failover was not exercised. A retained volume or standby is not a tested backup and restore.

## Jenkins image builds and publication

The Jenkins build agent was online before the application jobs were tested.

[![Jenkins build agent online](screenshots/09-jenkins-agent-online.png)](screenshots/09-jenkins-agent-online.png)

Jenkins build #5 for each application used source commit `d359601b3f5b761bab7a923aa258d2ac409b22fb` and reached the image-publication stage. Each build was marked **UNSTABLE** because its Trivy scan reported findings; publication does not mean those findings were resolved. The deployment stage was not enabled for these runs.

| Five pipeline results | Docker Hub repositories |
| --- | --- |
| [![Five Jenkins pipeline results](screenshots/92-jenkins-five-pipeline-results.png)](screenshots/92-jenkins-five-pipeline-results.png) | [![Five application repositories on Docker Hub](screenshots/98-docker-hub-application-repositories.png)](screenshots/98-docker-hub-application-repositories.png) |
| All five jobs show an unstable result for build #5. | The five public repositories show recent pushes. This overview does not show individual image tags or digests. |

The following stage views show each job's image-scan and publication stages, along with links to its archived Trivy report and release record. The artifact contents are not visible in these screenshots.

| UI | Catalog | Carts |
| --- | --- | --- |
| [![UI build stages and artifact links](screenshots/93-jenkins-ui-build-result.png)](screenshots/93-jenkins-ui-build-result.png) | [![Catalog build stages and artifact links](screenshots/94-jenkins-catalog-build-result.png)](screenshots/94-jenkins-catalog-build-result.png) | [![Carts build stages and artifact links](screenshots/95-jenkins-carts-build-result.png)](screenshots/95-jenkins-carts-build-result.png) |

| Checkout | Orders |
| --- | --- |
| [![Checkout build stages and artifact links](screenshots/96-jenkins-checkout-build-result.png)](screenshots/96-jenkins-checkout-build-result.png) | [![Orders build stages and artifact links](screenshots/97-jenkins-orders-build-result.png)](screenshots/97-jenkins-orders-build-result.png) |

## Jenkins deployment to development

In the later development run, Jenkins and Slack show build #6 for each of the five application jobs as **UNSTABLE**. The UI build view shows the image scan marked for Trivy review and the publication and deployment stages completed. The other applications' individual stage views and report contents are not shown in these screenshots; review each build's archived report for its findings.

| Five application jobs | UI pipeline stages |
| --- | --- |
| [![Five Jenkins application jobs](screenshots/117-jenkins-five-dev-deployment-builds.png)](screenshots/117-jenkins-five-dev-deployment-builds.png) | [![UI Jenkins deployment stage and artifact links](screenshots/118-jenkins-ui-dev-deployment-stages.png)](screenshots/118-jenkins-ui-dev-deployment-stages.png) |
| The dashboard shows the five jobs after build #6. | The UI stage view shows publication and deployment after the image scan. |

| Docker Hub repositories | Slack notifications |
| --- | --- |
| [![Five application image repositories](screenshots/119-docker-hub-dev-release-images.png)](screenshots/119-docker-hub-dev-release-images.png) | [![Slack notifications for five application builds](screenshots/120-slack-dev-pipeline-notifications.png)](screenshots/120-slack-dev-pipeline-notifications.png) |
| All five repositories show recent image pushes; the overview does not show image digests. | All five application notifications show build #6 as unstable. |

[![Development Deployments, pods, and completed rollouts](screenshots/121-jenkins-dev-kubernetes-rollouts.png)](screenshots/121-jenkins-dev-kubernetes-rollouts.png)

The Kubernetes output shows the five development Deployments ready and available, their image digests, running application pods, and five completed rollout checks. The screenshots do not show the contents of each build's release record, so they do not by themselves prove that every displayed digest matches its corresponding Jenkins build.

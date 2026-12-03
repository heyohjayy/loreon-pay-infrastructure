# Design decisions

**Solution A is the implemented design.** One Amazon EKS cluster in Ireland hosts five Loreon Pay services in `dev`, `staging-qa` and `production`. The design favors a smaller operating footprint and repeatable releases. Its main limitation is that the environments share a cluster and some data services depend on a single zone.

Use this record to decide what to keep or change. The [runbook](RUNBOOK.md) gives procedures, the [handover](HANDOVER.md) assigns responsibilities and costs, and the [evidence](docs/EVIDENCE.md) distinguishes demonstrated behavior from design intent.

## 1. Architecture choices

| Decision | Reason | Implementation |
|---|---|---|
| 1. One EKS cluster across three zones | Improve fault tolerance by providing worker capacity in three Availability Zones. A failed worker or zone leaves other locations for eligible replacement pods. Sharing one cluster reduces control-plane cost and operating work, while retaining a shared cluster failure boundary. | [Cluster](infra/shared/terraform/eks.tf) and [network](infra/shared/terraform/network.tf) |
| 2. Namespaces, network policy and workload identity | Give developers and QA separate environments to test and investigate defects before production promotion. Namespace-scoped release permissions, network rules and workload identities help contain accidental changes and unauthorized data access. Each control must be configured and tested. | [Platform](infra/shared/kubernetes/README.md) and [policy enforcement](infra/shared/terraform/network-policy.tf) |
| 3. Private administration and a public dev UI | Provide a controlled application entry point while reducing direct exposure of administration and backend services. The dev load balancer serves the merchant journey, while private Jenkins and restricted cluster access limit who can change the platform. | [Ingress](infra/dev/kubernetes/apps/workloads/ingress.yaml) and [Jenkins host](infra/shared/terraform/jenkins.tf) |
| 4. Terraform and Kubernetes overlays | Make infrastructure repeatable and changes reviewable. Shared definitions reduce configuration drift, while overlays retain environment-specific data endpoints, credentials and release digests. Defined ownership helps operators reproduce and retire the installation. | [Infrastructure](infra/README.md) and [workloads](infra/shared/kubernetes/apps/README.md) |
| 5. Managed catalog and cart storage | Use managed availability and backup features for catalog and carts while separating production data from test activity. Production RDS Multi-AZ supports database failover, while DynamoDB supplies managed storage across zones. Dev and QA share an RDS instance to reduce cost. | [Catalog](infra/shared/terraform/catalog-production.tf) and [carts](infra/shared/terraform/dynamodb.tf) |
| 6. Persistent PostgreSQL, Redis and RabbitMQ | Keep orders, checkout state and messages through pod replacement. Persistent disks support recovery, and three RabbitMQ members support quorum availability after one broker failure. PostgreSQL and Redis still need tested backups and a recovery plan for zone loss. | [Data manifests](infra/production/kubernetes/data) and [storage classes](infra/shared/kubernetes/platform/storage-class.yaml) |
| 7. Independent Jenkins jobs and immutable releases | Improve release traceability and recoverability while allowing services to change independently. Commit records connect source to build evidence, and immutable digests identify the content deployed. Independent jobs require compatible service versions during rollout. | [Pipeline walkthrough](docs/JENKINS_PIPELINE.md) |
| 8. Different security gates for demonstration and production | Detect vulnerable dependencies before publication and prevent candidates with unresolved severe findings from reaching production. The demonstration permits dev testing with visible findings, while the inactive production example applies stricter checks before adoption. | [Promotion examples](docs/jenkins-deployment-examples/README.md) and [risk register](HANDOVER.md#risk-register) |
| 9. Pod scaling before additional worker capacity | Provide horizontal scalability as demand grows and support availability by adding application replicas. HPA adjusts replica counts, and Karpenter can add worker capacity when eligible pods cannot fit. Replica and node limits constrain cost. These mechanisms require capacity and failure testing. | [Production autoscalers](infra/production/kubernetes/apps/workloads/horizontal-pod-autoscalers.yaml) and [Karpenter](infra/shared/kubernetes/platform/controllers/karpenter-nodepool.yaml) |
| 10. Prometheus, Grafana and separate Slack channels | Support incident detection and diagnosis through metrics, dashboards and alert delivery. Operational alerts identify workload problems, while separate build notifications identify release outcomes. End-to-end activation success needs additional measurement. | [Monitoring configuration](infra/shared/kubernetes/platform/monitoring/values.yaml) and [evidence](docs/EVIDENCE.md) |

The choices support five operating goals: high availability, fault tolerance, security isolation, scalability and repeatable delivery. High availability depends on the complete request path, including database availability and spare capacity.

The table connects each choice to its reliability, security, scalability or delivery objective. Expand a decision for the implementation and its limits.

<details>
<summary>1. One EKS cluster across three zones</summary>

**Purpose and outcome.** Multi-AZ placement improves infrastructure fault tolerance and provides the foundation for application high availability. Three zones also let a three-member quorum service spread its members across independent locations.

An Availability Zone is a separate failure location within an AWS region. Three managed worker groups each start with one private worker in a different zone in Ireland. A zonal NAT gateway gives private workloads outbound access. Three gateways cost more than one, but a healthy zone need not depend on another zone's gateway.

A worker failure leaves other places to schedule a replacement if capacity and storage permit. A single replica can still be unavailable during replacement. Cluster-wide access mistakes, upgrades and regional failures can affect all environments. See the [two-cluster comparison](#two-cluster-comparison) before changing this boundary.

</details>

<details>
<summary>2. Namespaces, network policy and workload identity</summary>

**Purpose and outcome.** Environment isolation gives developers a place to integrate changes and QA a place to reproduce defects and validate a candidate release before production. QA can investigate a failing candidate in staging while production keeps its verified version. Promotion is a controlled release action after testing and security checks. A namespace scopes resource names and permissions. Restricting the dev Jenkins role to dev prevents that identity from patching production Deployments.

A namespace groups Kubernetes resources. Each environment can have a Service called `orders` and resolve it locally. Namespaces alone do not block traffic. NetworkPolicies enforced by the AWS VPC network plugin restrict allowed connections. Kubernetes roles control API actions. EKS Pod Identity maps service accounts to IAM roles for AWS access, and the Secrets Store driver mounts the required values.

Namespace isolation reduces the scope of application changes when permissions and traffic rules enforce that boundary. It does not guarantee containment of node exhaustion, cluster administration errors or shared-controller failures. Some UI ingress rules intentionally permit all reachable sources on TCP 8080. Read each rule before treating the environment as isolated.

These controls address different risks. A pod allowed to reach a database still needs a valid login. Workers, controllers and cluster administrators remain shared. Test denied requests as well as allowed ones when changing a policy, identity or namespace.

</details>

<details>
<summary>3. Private administration and a public dev UI</summary>

The dev Application Load Balancer sends allowed routes to UI pod IPs. The UI ingress policy must admit that traffic and health checks. The UI then calls internal services. A local port-forward verifies the UI without exercising the load balancer or its network path.

Operators use Session Manager for Jenkins and an IP-restricted public EKS endpoint for workstation access. Jenkins reaches the private cluster API. Webhook Relay forwards signed GitHub events over an outbound subscription. This avoids a public Jenkins listener but adds a third-party dependency. Staging and production were checked through local forwarding. Require TLS, trusted routing and a policy review before public exposure.

</details>

<details>
<summary>4. Terraform and Kubernetes overlays</summary>

Terraform owns AWS resources. Kustomize combines shared Kubernetes manifests with environment-specific images and settings. Helm manages selected platform releases. These tools have separate records of ownership. The existing Terraform setup uses local state, so protect it and coordinate changes through one operator.

A Jenkins release changes a live pod template. Reapplying an older overlay can revert that digest. Reconcile the reviewed release with Git before a bulk apply. During retirement, remove controller-created resources before destroying their cluster. A shared remote state backend with locking is a priority for multi-operator use.

</details>

<details>
<summary>5. Managed catalog and cart storage</summary>

**Catalog database change.** The supplied application uses a containerized MariaDB database. For the AWS deployment, we replaced that database with **Amazon RDS for MariaDB**. The catalog application still runs in EKS and connects to the private RDS endpoint using its own database login and TLS certificate verification. This moves database maintenance, automated backups and the production standby to a managed AWS service. Carts uses a separate managed service, **Amazon DynamoDB**, for cart records.

Dev and staging use separate MariaDB databases and logins on one Single-AZ RDS instance. They share capacity and an outage or restore can affect both. Production has a dedicated Multi-AZ instance with a standby, seven-day automated backup retention and deletion protection. The standby supports failover and can also replicate a bad write.

Each namespace uses its own DynamoDB carts table and scoped role. Managed storage avoids running a cart database on workers. A table restore changes the target name and permissions. Check the actual recovery window and reconcile application settings before switching traffic.

</details>

<details>
<summary>6. Persistent PostgreSQL, Redis and RabbitMQ</summary>

A persistent volume claim (PVC) asks Kubernetes for disk space. The EBS driver provisions the disk and Kubernetes binds it to a persistent volume (PV). `WaitForFirstConsumer` delays provisioning until a pod can be placed. For example, if the scheduler selects a worker in zone B, the new disk is created in B. A replacement pod needs a worker in B to reuse that disk.

Orders PostgreSQL and checkout Redis each have one writer. Disk persistence does not provide cross-zone replication. Three RabbitMQ brokers support a quorum queue, which needs a majority to make progress. A stored order and a queued message do not establish downstream consumption.

The database class uses `Retain` so deleting a claim leaves the disk and its cost. The test class uses `Delete` and also backs monitoring. Neither policy substitutes for backups. See [recovery](RUNBOOK.md#recovery) before changing storage or moving a writer.

</details>

<details>
<summary>7. Independent Jenkins jobs and immutable releases</summary>

Each job reads its service-specific Jenkinsfile from Git. A push can start several jobs. No job waits for another application job to finish. Within a job, later stages depend on earlier checks. The build agent tests and scans, pushes a commit-tagged image to Docker Hub and records its content digest. Dev deploys that digest and checks the rollout.

A digest identifies the published content even if a tag later moves. Independent jobs can leave mixed service versions during a release. Plan compatible changes and a reversal order. A guarded undo protects against overwriting a newer change, but cannot reverse data writes.

</details>

<details>
<summary>8. Different security gates for demonstration and production</summary>

Secret, source, Dockerfile and manifest checks precede image publication. A completed Trivy scan with HIGH or CRITICAL findings marks the demonstration build unstable and permits dev delivery. A failed scan or unreadable report stops publication.

The separate staging and production examples reuse the same run's digest. They are inactive. The production example blocks unresolved HIGH or CRITICAL findings and missing or invalid scan evidence. No approval step holds an agent while waiting for a person. Enabling these stages changes what a push can deploy. Test the failure paths and scope the identity before adoption.

</details>

<details>
<summary>9. Pod scaling before additional worker capacity</summary>

**Purpose and outcome.** Horizontal scalability lets the platform respond to rising demand with more application instances. Multiple ready replicas can also sustain service during a pod failure when routing, placement and dependencies support it.

Metrics Server provides usage data. Each production Horizontal Pod Autoscaler adjusts between one and three replicas around 70% CPU utilization relative to the requested CPU. Karpenter can provision workers for eligible pods that cannot fit on existing nodes.

Production starts with a minimum of one replica. Its topology spread constraint uses `ScheduleAnyway`, so spreading is a preference rather than a hard guarantee. Sustained high availability requires sufficient replicas and spare capacity, plus available data services.

The controlled UI test scaled from one replica to two and back. It needed no new worker. A one-replica minimum saves capacity but leaves a replacement gap. Validate scheduling, database capacity and worker-loss headroom before raising limits or promising a traffic rate.

</details>

<details>
<summary>10. Prometheus, Grafana and separate Slack channels</summary>

Prometheus collects metrics, Grafana presents them and Alertmanager routes operational alerts. Jenkins reports build outcomes separately. This helps distinguish a completed deployment from an unhealthy workload.

Monitoring shares the cluster's failure boundary. Retention is limited by time and storage. HTTP responses and order counters cannot jointly prove that a merchant received confirmation for a persisted order. Add independent probes and the [outcome measurement](HANDOVER.md#next-phase) before making availability commitments.

</details>

## 2. Alternatives and trade-offs

### Two-cluster comparison

[Solution B](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/main/README.md#two-approaches) proposes two complete multi-zone installations in the **same region**. It has not been built or tested.

| Consideration | Solution A | Proposed Solution B |
|---|---|---|
| Failure boundary | One control plane and shared workers | A second cluster could serve traffic during a cluster outage if data, routing and spare capacity are ready. Regional failure still affects both. |
| Delivery and operations | Jenkins, Kustomize and in-cluster monitoring | GitHub Actions, Helm and CloudWatch. Two sets of upgrades, policies and workload versions need coordination. |
| Routing and data | One public dev entry point and environment-specific stores | Route 53 and load balancers would steer traffic. Define who can write, how data stays consistent and how traffic returns after recovery. |
| Cost | One control plane and three baseline workers | Another standard-support control plane alone adds about $73 per 730 hours. Workers, network, storage and replication depend on the design. |

**Decision rule.** Revisit a second cluster when measured recovery requirements justify the extra cost and the team can demonstrate failover and failback without lost or duplicate orders. A second cluster alone does not solve a single-writer database outage.

### Other options considered

| Current choice | Alternative | Trade-off |
|---|---|---|
| Three zonal NAT gateways | One shared gateway | Lower hourly cost with a shared egress failure point and potential inter-zone traffic charges. |
| Self-managed stateful services | Managed database, cache and broker services | Less patching and recovery work, with migration, compatibility and recurring cost to evaluate. |
| Independent service jobs | One coordinated release job | Easier ordering for coupled changes, with more services waiting on the same release. |
| In-cluster monitoring | External monitoring and storage | Better visibility during cluster loss, with additional ingestion, access and retention costs. |

## 3. Implications of changing the decisions

| Change | Required work before switching |
|---|---|
| Split clusters or move production | Provision identities, policies and controllers per cluster. Rehearse traffic cutover, data consistency, failback and regional dependencies. |
| Change networking or permissions | Test allowed and denied paths, load balancer health, secret mounts and Jenkins access from the intended identities. |
| Move a database or change storage | Restore into an isolated target, validate records and credentials, stop competing writers and retain the original until reconciliation. |
| Change release tooling or gates | Preserve commit-to-digest records, scan evidence and scoped permissions. Rehearse rejection, rollback and mixed-version recovery. |
| Change capacity or monitoring | Repeat load, node-loss and alert tests. Compare recovery time, metric coverage and cost with the previous baseline. |

For each accepted change, record the owner, reason, evidence and rollback plan. Update the affected decision and [operating procedures](RUNBOOK.md) together.

## Technical references

The decision explanations apply [AWS EKS reliability guidance](https://docs.aws.amazon.com/eks/latest/best-practices/reliability.html), [Kubernetes NetworkPolicy behavior](https://kubernetes.io/docs/concepts/services-networking/network-policies/) and [horizontal autoscaling](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/) to the linked implementation. The evidence records which outcomes were exercised.

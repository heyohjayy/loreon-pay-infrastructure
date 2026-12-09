# Solution A — Single multi-AZ EKS cluster

Loreon Pay's single-cluster solution combines a three-AZ EKS architecture with Jenkins delivery, Amazon RDS for MariaDB, self-managed data services and AWS DynamoDB. It covers the path from application source to container images, deployment, monitoring and release recovery.

This branch covers Solution A. The [main branch](https://github.com/heyohjayy/loreon-pay-infrastructure/tree/main) contains the client brief and the overview of both solutions.

## 1. Architecture

One VPC spans three availability zones in `eu-west-1` (Ireland). The layout places the public Application Load Balancer in public subnets and EKS workers in private subnets. All workers belong to the same cluster, with separate namespaces for dev, staging-qa and production.

The data layer is designed to use Amazon RDS for MariaDB for the catalog and AWS DynamoDB for carts, alongside containerized PostgreSQL, Redis and RabbitMQ. The [detailed architecture document](docs/ARCHITECTURE.md) explains the infrastructure layout, service connections, data storage and availability design.

| Application architecture | Infrastructure architecture |
| --- | --- |
| <a href="docs/architecture.svg"><img src="docs/architecture.svg" alt="Application services and dependencies" width="500"></a> | <a href="https://heyohjayy.github.io/loreon-pay-infrastructure/"><img src="docs/loreon-pay-delyneo-architecture-diagram.png" alt="Loreon Pay AWS infrastructure across three Availability Zones" width="500"></a> |

The application diagram on the left shows the supplied local dependencies. In AWS, the catalog uses RDS for MariaDB and carts use managed DynamoDB.

The infrastructure diagram on the right is interactive. Click it or [open the interactive diagram here](https://heyohjayy.github.io/loreon-pay-infrastructure/) to zoom, search for resources and inspect their configuration. I created it using [Delyneo](https://github.com/heyohjayy/delyneo), an infrastructure diagramming tool I built.

> [!TIP]
> If the interactive page does not open, go to the [diagram file on GitHub](docs/interactive-diagram/index.html). Click **Download raw file** (the down arrow above the code). Open the downloaded `index.html` in your browser to zoom, search, and inspect resources.

## 2. Live View

[![Watch the Loreon Pay end-to-end demonstration](docs/assets/loreon-pay-video-thumbnail.png)](https://drive.google.com/file/d/1ZoXSrOATSH4NFuTV_FlcUqYZo_CKNyuQ/view?usp=sharing)

## 3. Tools used

| Area | Technology |
| --- | --- |
| Infrastructure as code | Terraform |
| Application platform | One EKS cluster across three AZs |
| CI/CD | Jenkins |
| Application image registry | Docker Hub |
| Deployment configuration | Kubernetes manifests |
| Application scaling | Horizontal Pod Autoscaler (HPA) |
| Worker-node scaling | Karpenter |
| Databases and checkout state | Amazon RDS for MariaDB, PostgreSQL, Redis and AWS DynamoDB |
| Messaging | RabbitMQ |
| Monitoring | Prometheus and Grafana |

## 4. Delivery and release recovery

The delivery design connects Git, Jenkins, Docker Hub and Kubernetes:

**Source revision → tests and security checks → image build → Docker Hub → Kubernetes rollout → live verification**

Release identity comes from the source Git commit SHA, recorded image digests and deployment configuration. Application releases use rolling updates. Rollback restores a verified previous Deployment revision or recorded digest. Check database compatibility and external configuration before reversing a release.

## 5. Scaling and monitoring

As traffic increases, Horizontal Pod Autoscaler (HPA) adds application replicas when the configured utilization targets are exceeded. If those extra pods cannot fit on the existing workers, Karpenter provisions additional worker nodes that meet their resource and placement requirements. As demand falls, HPA reduces replica counts and Karpenter can consolidate underused capacity, within the configured scaling limits and disruption controls.

Production prefers distributing application replicas across AZs as they scale. Each service starts with one replica, so a pod failure can interrupt service during replacement. Three workers provide scheduling locations across zones, while PostgreSQL and Redis each depend on a disk in one zone. Capacity after a worker loss, database recovery and sustained availability during AZ failure require separate testing.

Prometheus collects metrics such as request rates, response times, errors and resource usage from the application and cluster. Grafana presents those metrics in dashboards so the operating team can see traffic patterns, investigate failures and assess scaling behaviour. Alert rules identify conditions that need attention and route notifications to the team's selected destination.

## 6. Documentation

| Document | What it covers |
| --- | --- |
| [STEP_GUIDE.md](STEP_GUIDE.md) | Step-by-step setup and verification using PowerShell; a [Bash version](docs/step-guides/STEP_GUIDE_BASH.md) is also available |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Infrastructure layout, architecture diagrams, service connections, data storage and availability design |
| [JENKINS_PIPELINE.md](docs/JENKINS_PIPELINE.md) | CI/CD flow, Jenkinsfile stages, security checks and deployment to development |
| [DECISIONS.md](DECISIONS.md) | Architecture choices, alternatives, trade-offs and the implications of changing those decisions |
| [RUNBOOK.md](RUNBOOK.md) | Deployment, release verification, rollback, diagnosis, recovery and teardown |
| [SERVICE_LEVELS.md](SERVICE_LEVELS.md) | Activation success measurement, illustrative reliability targets and error-budget guidance |
| [HANDOVER.md](HANDOVER.md) | Estimated and actual costs, operating responsibilities, risks and priorities for the team's next phase |
| [EVIDENCE.md](docs/EVIDENCE.md) | Screenshots, GIFs and recordings of the delivery pipeline, security checks, deployment, monitoring and live verification |

> [!NOTE]
> Solution A addresses the client requirements described in the [main project brief](https://github.com/heyohjayy/loreon-pay-infrastructure/tree/main#the-brief) through a single multi-AZ EKS architecture, automated delivery, persistent data services, scaling, monitoring and operational handover. See the [Solution B overview](https://github.com/heyohjayy/loreon-pay-infrastructure/tree/main#two-approaches) for the alternative two-cluster architecture.

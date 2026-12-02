# Loreon Pay — Production Infrastructure

DevOps engineers are often asked what their work looks like. A software engineer can show an application and explain its features. For a DevOps engineer, much of the work is less visible: setting up infrastructure, delivering changes, finding faults, and keeping the application available.

I put this project together to show that work through a practical example. Loreon Pay is a payments platform for a hypothetical fintech client. Merchants use it to browse payment products, select what they need, and request activation.

I'm taking the application through a simulated client engagement, from a developer's laptop to an AWS deployment that the client's team can maintain after handover.

> [!NOTE]
> This is an independent portfolio project simulating a production infrastructure engagement for a fictional fintech client. The client name draws inspiration from my employer at the time of development. This project was not commissioned by, and does not represent the production systems of, that employer.

# The brief

### Client context

Loreon Pay has signed a pilot with three merchants, due to start the following month. The application runs on the developers' laptops, but the company has no infrastructure to host it.

The handover consists of the application source and Dockerfiles. There is no delivery pipeline, hosting environment, monitoring setup, or previous deployment to refer to. The client has an AWS account and a small development team that knows Git and Docker. They have no experience operating a production platform, and there is no platform team to take over the work.

The client needs an engineer to deploy the application, set up a repeatable release process, and hand it over with instructions the team can follow.

### The application

The application has five services. The UI calls the backend services over HTTP, and checkout calls orders when a request is submitted. Orders also publishes events through a configured messaging provider.

| Service | Role | Language and framework | Datastore |
| --- | --- | --- | --- |
| `ui` | Merchant dashboard | Java, Spring WebFlux, Thymeleaf | None |
| `catalog` | Payment products and categories | Go, Gin | MySQL or MariaDB |
| `cart` | Products selected for activation | Java, Spring Boot | DynamoDB |
| `checkout` | Details collected during the activation request | TypeScript, NestJS | Redis |
| `orders` | Submitted requests and order events | Java, Spring Boot | PostgreSQL |

The orders service supports RabbitMQ and Amazon SQS for order events. Each service has its own Dockerfile.

![Application services and dependencies](docs/architecture.svg)

### What needs to be delivered

The work starts with the client's requirements:

| Deliverable | Requirement |
| --- | --- |
| **A working application** | Merchants can open a public URL, browse products, select them, request activation, and see confirmation of their request. |
| **A reliable release process** | A developer's commit can reach production without anyone logging into a server. The deployed version can be identified, and a previous version can be restored in under five minutes. |
| **Recovery from failure** | The application can recover from the loss of a running instance, and persistent data outlives the process using it. The documentation must explain what happens during an availability-zone failure. |
| **Useful alerts** | A real service failure reaches the people responsible for the application. The alert set should be small enough for the team to act on it. |
| **Infrastructure defined in code** | The environment can be rebuilt from the repository, with credentials kept out of source control and its history. |
| **Known costs** | The client receives an estimate before provisioning and a comparison with actual spend at handover. |
| **A usable handover** | Another engineer can deploy, roll back, and diagnose common failures using the runbook. Limitations and unfinished work are documented. Resources are removed after the review. |

These are the client's requirements. The solution and evidence below distinguish what has been demonstrated from what still needs implementation or testing.

# Proposed solution

This project explores two solutions to give the client a choice of how to run Loreon Pay. The choice depends on their budget, the failures they need to prepare for, and the experience of the team maintaining the platform. Each option will explain its design, cost, and operational requirements so the client can compare them.

The single-cluster solution has been built and demonstrated. The two-cluster approach remains a proposed alternative.

## Two approaches

Each approach is intended to have its own branch containing the infrastructure as code, delivery pipeline, deployment configuration, and operational documentation. Its README will explain the approach and link to its decisions, runbook, handover, evidence, and demonstration. The Approach A branch contains the implemented solution; the Approach B branch is planned for the alternative.

| Approach | Summary |
| --- | --- |
| **Approach A: [Single multi-AZ EKS cluster](https://github.com/heyohjayy/loreon-pay-infrastructure/tree/single-EKS-cluster)** | Five application services run in one Amazon EKS cluster, with worker nodes distributed across three Availability Zones in one AWS region. Development, staging-QA, and production use separate namespaces in that cluster. Terraform defines the infrastructure; Jenkins builds, scans, publishes, and deploys images to development. Prometheus and Grafana provide monitoring, with alerts sent to Slack. Horizontal Pod Autoscaler adjusts application replicas, and Karpenter is configured to provision worker capacity. |
| **Approach B: Two multi-AZ EKS clusters (proposed)** | The alternative proposes running the complete application in two separate EKS clusters in one region. Each cluster would have its own workers spread across multiple Availability Zones. Terraform would define the infrastructure, GitHub Actions and Helm would deliver changes, and CloudWatch would provide monitoring. Each cluster would have autoscaling, and Route 53 would direct traffic through load balancers. This approach has not been implemented in the repository. |

For Approach A, an earlier release was built and deployed manually across development, staging-QA, and production using the same image digests. A later Jenkins run built and deployed images to development. The Jenkins stages for automating staging and production are separate examples and have not been enabled or verified. Development builds with HIGH or CRITICAL image findings were marked **UNSTABLE** while deployment continued; those findings still require review. The demonstration uses fictional data.

# Supporting documentation

The links below lead to the Approach A documentation. Its decisions, runbook, and handover are being completed; the evidence page and demonstration are available for review. The proposed alternative would have its own documentation on its branch.

<details>
<summary>View supporting documentation</summary>

| Document | What it explains |
| --- | --- |
| [DECISIONS.md](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/DECISIONS.md) | The reasons for the design, the alternatives considered, and the trade-offs involved |
| [RUNBOOK.md](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/RUNBOOK.md) | How to deploy, roll back, diagnose failures, recover the application, and remove the infrastructure; who tested the procedures and what they encountered |
| [HANDOVER.md](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/HANDOVER.md) | Estimated and actual costs, known risks and limitations, and recommended next steps |
| [Evidence directory](https://github.com/heyohjayy/loreon-pay-infrastructure/tree/single-EKS-cluster/docs/screenshots) | Screenshots, terminal output, and timed checks; the [evidence page](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/docs/EVIDENCE.md) explains what was verified and links to the demonstration |

</details>

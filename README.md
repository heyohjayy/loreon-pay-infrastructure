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

### Constraints

The engagement is limited to one AWS region and two weeks of engineering time. The brief sets a build-spend ceiling of about $80. Any design that exceeds it needs an explanation and an itemised estimate before resources are created. The monthly operating estimate is a separate figure.

Defects may be fixed and configuration may be changed, but the deployment must not depend on rewriting the application.

## Proposed solution

I will implement two solutions to give the client a choice of how to run Loreon Pay. The choice will depend on their budget, the failures they need to prepare for, and the experience of the team maintaining the platform. Each option will explain the design, its cost, and what it requires from the team. This will help the client compare the options and choose the one that fits their circumstances.

<details>
<summary><strong>Supporting documentation</strong></summary>

The following documents will accompany both solutions:

| Document | What it explains |
| --- | --- |
| `DECISIONS.md` | The reasons for the design, the alternatives considered, and the trade-offs involved |
| `RUNBOOK.md` | How to deploy, roll back, diagnose failures, recover the application, and remove the infrastructure; who tested the procedures and what they encountered |
| `HANDOVER.md` | Estimated and actual costs, known risks and limitations, and recommended next steps |
| Evidence directory | Test results, screenshots, terminal output, and timed checks showing how the solution meets the requirements |

</details>

### Two approaches

Each approach will have its own branch containing the infrastructure as code, delivery pipeline, deployment configuration, and operational documentation. Its README will explain the approach and link to the decisions, runbook, handover, evidence, and demo recording.

| Approach | Summary |
| --- | --- |
| **Approach A ([Single multi-AZ EKS cluster](https://github.com/heyohjayy/loreon-pay-infrastructure/tree/single-EKS-cluster))** | `The application runs in one AWS EKS cluster, with its servers (worker nodes) distributed across several availability zones—separate locations within one AWS region. Dev, staging-qa, and production use separate namespaces within that same cluster. Terraform creates the infrastructure, Jenkins builds and deploys the application using Kubernetes manifests, and Prometheus and Grafana provide monitoring. Horizontal Pod Autoscaler (HPA) adjusts the number of application copies, while Karpenter adjusts worker-node capacity.` |
| **Approach B (Two multi-AZ EKS clusters)** | `The complete application runs in two separate AWS EKS clusters in the same region. Each cluster has its own servers (worker nodes) distributed across several availability zones, so there are two clusters, each with a multi-AZ setup. Terraform creates the infrastructure, GitHub Actions builds and deploys the application using Helm, and CloudWatch provides monitoring. Each cluster has autoscaling, and Route 53 directs users to the application through load balancers.` |

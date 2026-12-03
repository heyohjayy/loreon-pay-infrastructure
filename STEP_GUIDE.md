# Solution A: Step-by-step guide

> **Using Bash on Linux?** The commands in this main guide use Windows PowerShell on your computer. Follow the [Bash version of the step guide](docs/step-guides/STEP_GUIDE_BASH.md) for equivalent Linux commands. Commands run on the Jenkins host use Bash in both guides.

This guide explains how I built the Loreon Pay infrastructure and delivery pipeline for the single EKS cluster solution. It includes the commands, configuration files, and checks used at each stage, so you can follow along and build the solution in your own AWS account.

Screenshots and recorded results show the demonstration setup. When following the instructions, use your own account usernames, repository details, and AWS account information.

The project begins with the application source code in the `main` branch. The `single-EKS-cluster` branch contains the infrastructure, Kubernetes configuration, and documentation created for this solution.

## Before you begin

For ongoing deployment, release verification, rollback, diagnosis, recovery and infrastructure teardown, follow the [operations runbook](RUNBOOK.md).

Use an AWS account in which you can create VPCs, EKS clusters, EC2 instances, IAM roles, and DynamoDB tables. The examples use PowerShell on Windows, the AWS CLI, Terraform, `kubectl`, Docker Desktop on the local computer, Docker on the Jenkins host, and the AWS Session Manager plugin.

The AWS resources in this guide incur charges while running. Use a separate working copy and account for practice, and keep the Terraform state file: it is needed to manage and destroy the resources. Terraform state and plan files stay out of Git.

The commands use AWS profile `loreon-pay`, cluster `loreon-pay`, and region `eu-west-1`. Replace these values to match your own setup.

## Getting started

### Clone the starting repository

Open PowerShell and change to the folder where you want to keep the project. Then clone the `main` branch:

```powershell
git clone -b main https://github.com/heyohjayy/loreon-pay-infrastructure.git
cd loreon-pay-infrastructure
```

The URL above is the project source repository. If you use your own copy or fork, replace it with that repository’s HTTPS clone URL and use your own GitHub credentials when access is required. If your clone has a different folder name, change the `cd` command accordingly. Your repository must contain the branches and commits referenced in this guide.

The `main` branch contains the application source code in `src/`. This is the starting point for the project. The infrastructure files are part of the `single-EKS-cluster` solution. The steps below identify the configurations used for the build.

### Understand the paths used in this guide

The folder created by `git clone` is the **repository root**. Its location depends on where you cloned it on your computer. Replace `<repository-path>` in the commands with the full path to that folder. For example, if you cloned it into `C:\Projects`, the repository path would be `C:\Projects\loreon-pay-infrastructure`.

When a command needs to run from the repository root, use:

```powershell
cd "<repository-path>"
```

For the current configuration, the Terraform directory is:

```powershell
cd "<repository-path>\infra\shared\terraform"
```

The historical Git commits in steps 1.3–1.5 use the earlier `infra/terraform` path shown in those steps.

The `infra` directory becomes available when you move to a solution configuration that contains the infrastructure files. It is not present in the starting `main` branch.

## Guide overview

Follow the phases in order. Select a phase, then open its steps to continue.

| Section | What it covers |
| --- | --- |
| [Before you begin](#before-you-begin) | Prerequisites and account information |
| [Getting started](#getting-started) | Clone the repository and understand the paths |
| [Phase 1: AWS and cluster foundations](#phase-1-aws-and-cluster-foundations) | Configure AWS, create the cluster, and prepare its core security and storage. |
| [Phase 2: Traffic and platform](#phase-2-traffic-and-platform) | Install the load balancer controller, Karpenter, and Metrics Server. |
| [Phase 3: Data services](#phase-3-data-services) | Prepare the application databases, Redis, and RabbitMQ. |
| [Phase 4: Manual application delivery](#phase-4-manual-application-delivery) | Build, deploy, and verify the applications. |
| [Phase 5: Scaling and monitoring](#phase-5-scaling-and-monitoring) | Configure autoscaling, dashboards, alerts, and recovery checks. |
| [Phase 6: Jenkins pipeline](#phase-6-jenkins-pipeline) | Set up Jenkins, integrations, deployment, and merchant-journey verification. |
| [Full project demonstration](#full-project-demonstration) | Watch the completed deployment and merchant journey |

## Phase 1: AWS and cluster foundations

<details>
<summary>View Phase 1 steps</summary>

### 1.1 Configure AWS access

1. Select **Europe (Ireland)** in the AWS console.
2. Enable IAM Identity Center with AWS Organizations. Create a user, assign the AWS account and an appropriate permission set, and complete the user's sign-in setup.
3. Configure the AWS CLI profile:

   ```powershell
   aws configure sso --profile loreon-pay
   ```

Enter the IAM Identity Center access portal URL and its region. Select the intended account and permission set, set the default client region to `eu-west-1`, and complete browser authorization.

4. Verify the account and select the profile for Terraform:

   ```powershell
   aws sso login --profile loreon-pay
   aws sts get-caller-identity --profile loreon-pay
   $env:AWS_PROFILE = "loreon-pay"
   ```

   Confirm the returned account matches the intended account before creating resources.

### 1.2 Check AWS quotas

1. In **Service Quotas**, check the Ireland quota for **Running On-Demand Standard instances**. Three `m6i.xlarge` workers require 12 vCPUs; the `t3.medium` Jenkins host requires another 2. Allow additional quota for scaling and replacement capacity.
2. Check the **EC2-VPC Elastic IPs** quota. The network uses three Elastic IPs for NAT gateways. Check the number already allocated:

   ```powershell
   aws ec2 describe-addresses --region eu-west-1 --profile loreon-pay --query "length(Addresses)" --output text
   ```

3. Request quota increases where needed. Confirm the applied quota before proceeding.

### 1.3 Provision the network and EKS cluster

For the staged build, use a fresh clone and check out commit `8a11f67`. It contains the foundation configuration under `infra/terraform` without the later DynamoDB and Jenkins resources. Keep the same working directory and state for these historical stages.

1. Open the Terraform directory and select the profile:

   ```powershell
   cd "<repository-path>\infra\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   ```

2. Set the public IP allowed to reach the Kubernetes API:

   ```powershell
   $publicIp = (Invoke-RestMethod -Uri "https://checkip.amazonaws.com").Trim()
   $env:TF_VAR_api_public_access_cidrs = "[`"$publicIp/32`"]"
   ```

3. Initialize Terraform, validate the configuration, and save a plan:

   ```powershell
   terraform init
   terraform validate
   terraform plan "-out=foundation.tfplan"
   ```

4. Review the plan. The original foundation apply added 39 resources: the VPC, public and private subnets, routing, three NAT gateways, an EKS cluster, three managed node groups, IAM resources, the EBS CSI driver, and the Pod Identity agent. Apply the reviewed plan:

   ```powershell
   terraform apply "foundation.tfplan"
   ```

   ![Terraform apply completed for the EKS foundation](docs/screenshots/01-eks-applied.png)

5. Check the cluster and node groups:

   ```powershell
   aws eks describe-cluster --name loreon-pay --region eu-west-1 --profile loreon-pay --query "cluster.{Name:name,Status:status,Version:version}" --output table
   aws eks list-nodegroups --cluster-name loreon-pay --region eu-west-1 --profile loreon-pay --output table
   ```

   The cluster should be `ACTIVE` and three node groups should be listed.

   | EKS cluster | Node groups |
   | :---: | :---: |
   | [![The EKS cluster and its node groups](docs/screenshots/02-eks-cluster-active-node-groups.png)](docs/screenshots/02-eks-cluster-active-node-groups.png) | [![The three active EKS node groups](docs/screenshots/04-eks-node-groups-active.png)](docs/screenshots/04-eks-node-groups-active.png) |

6. Configure `kubectl` and verify the workers:

   ```powershell
   aws eks update-kubeconfig --name loreon-pay --region eu-west-1 --profile loreon-pay
   kubectl version --client
   kubectl get nodes -o wide -L topology.kubernetes.io/zone
   ```

   Use a `kubectl` version compatible with the cluster. Confirm that all three workers are `Ready` and distributed across the three AZs.

   ![Three Ready EKS workers across availability zones](docs/screenshots/03-eks-workers-ready.png)

   > [!TIP]
   > If `kubectl` times out while connecting to the EKS API, your public IP may have changed. This can happen after switching networks or reconnecting your router. Check the current IP against the cluster's allowed addresses before changing the configuration:

   ```powershell
   $currentIp = (Invoke-RestMethod -Uri "https://checkip.amazonaws.com").Trim()
   $allowedCidrs = aws eks describe-cluster --name loreon-pay --region eu-west-1 --profile loreon-pay --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json | ConvertFrom-Json
   "Current IP is explicitly allowed: $($allowedCidrs -contains "$currentIp/32")"
   ```

   This exact-match check assumes access is configured as an individual `/32` address; a broader allowed CIDR could also cover the IP. If the address is not allowed, update the Terraform input from the Terraform directory:

   ```powershell
   cd "<repository-path>\infra\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   $env:TF_VAR_api_public_access_cidrs = "[`"$currentIp/32`"]"
   terraform plan "-out=eks-access.tfplan"
   ```

   Review the plan before applying it. Confirm that the only change is the EKS cluster's `public_access_cidrs`, and that replacing the previous address will not remove access needed by another operator or automation. Then apply the saved plan:

   ```powershell
   terraform apply "eks-access.tfplan"
   ```

   Retry the `kubectl` command after the update. If the address is already allowed or the timeout continues, investigate connectivity and the cluster endpoint rather than disabling validation. If AWS SSO credentials have expired, run `aws sso login --profile loreon-pay` and retry the AWS or Terraform command.

7. Check the EKS add-ons:

   ```powershell
   aws eks describe-addon --cluster-name loreon-pay --addon-name aws-ebs-csi-driver --region eu-west-1 --profile loreon-pay --query "addon.{Name:addonName,Status:status,Health:health.issues}" --output json
   aws eks describe-addon --cluster-name loreon-pay --addon-name eks-pod-identity-agent --region eu-west-1 --profile loreon-pay --query "addon.{Name:addonName,Status:status,Health:health.issues}" --output json
   ```

   Both add-ons should report `ACTIVE` with no health issues.

The original build captured the Terraform apply, EKS cluster and node groups, and Ready workers as `01-eks-applied.png`, `02-eks-cluster-active-node-groups.png`, and `03-eks-workers-ready.png`.

### 1.4 Provision the cart DynamoDB table

1. In the same working copy, check out commit `68bea5d`, retaining the existing local Terraform state. This adds the cart table and workload identity configuration.
2. From `infra/terraform`, set the AWS profile and API access input again if using a new terminal, then run:

   ```powershell
   cd "<repository-path>\infra\terraform"
   terraform init
   terraform validate
   terraform plan "-out=dynamodb.tfplan"
   ```

3. Review the plan. The original plan added four resources, with no changes or deletions. Apply the reviewed plan:

   ```powershell
   terraform apply "dynamodb.tfplan"
   ```

4. Verify the table and its customer index:

   ```powershell
   aws dynamodb describe-table `
     --table-name loreon-pay-production-carts `
     --region eu-west-1 `
     --profile loreon-pay `
     --query "Table.{Name:TableName,Status:TableStatus,Index:GlobalSecondaryIndexes[0].IndexName,IndexStatus:GlobalSecondaryIndexes[0].IndexStatus}" `
     --output table
   ```

   Confirm both statuses are `ACTIVE`. The index can take longer than the table to become active.

   ![DynamoDB cart table and customer index active](docs/screenshots/07-dynamodb-cart-table-active.png)

### 1.5 Provision the Jenkins host

1. In the same working copy, check out commit `97a9159`, retaining the Terraform state.
2. From `infra/terraform`, set the AWS profile and API access input if needed, then run:

   ```powershell
   cd "<repository-path>\infra\terraform"
   terraform init
   terraform validate
   terraform plan "-out=jenkins.tfplan"
   ```

3. Review the plan. The original plan added five resources: a private EC2 instance, security group, IAM role, instance profile, and Systems Manager policy attachment. Apply the reviewed plan:

   ```powershell
   terraform apply "jenkins.tfplan"
   ```

4. Verify the instance and its Systems Manager registration:

   ```powershell
   $jenkinsId = terraform output -raw jenkins_instance_id
   aws ec2 describe-instances --instance-ids $jenkinsId --region eu-west-1 --profile loreon-pay --query "Reservations[].Instances[].{State:State.Name,Type:InstanceType,AZ:Placement.AvailabilityZone,PublicIP:PublicIpAddress}" --output table
   aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$jenkinsId" --region eu-west-1 --profile loreon-pay --query "InstanceInformationList[].{Status:PingStatus,Platform:PlatformName}" --output table
   ```

   Confirm the instance is running, has no public IP, and is `Online` in Systems Manager.

   ![Jenkins EC2 host running and online in Systems Manager](docs/screenshots/05-jenkins-ec2-host-online.png)

> [!IMPORTANT]
> Steps 1.3–1.5 use historical commits with Terraform at `infra/terraform`. The following steps use the current `single-EKS-cluster` branch and `infra/shared/terraform`. Before continuing, preserve the existing Terraform state and its backup, switch to the current branch, and carry the same state to the new Terraform directory without overwriting any existing state. Confirm the expected resources with `terraform state list` from the new directory. Multiple workspaces or a different backend require a separately reviewed state transition. Saved plans from the old configuration must be regenerated, and every new plan must be reviewed.

### 1.6 Create the environment namespaces

1. From the repository root, confirm the active Kubernetes context:

   ```powershell
   cd "<repository-path>"
   kubectl config current-context
   ```

2. Validate and create the three environment namespaces:

   ```powershell
   kubectl apply --dry-run=server -f infra/shared/kubernetes/platform/namespaces.yaml
   kubectl apply -f infra/shared/kubernetes/platform/namespaces.yaml
   kubectl get namespaces
   ```

   Confirm `dev`, `staging-qa`, and `production` show `Active`.

### 1.7 Create the storage classes

1. Validate and apply the StorageClass manifests:

   ```powershell
   cd "<repository-path>"
   kubectl apply --dry-run=server -f infra/shared/kubernetes/platform/storage-class.yaml
   kubectl apply -f infra/shared/kubernetes/platform/storage-class.yaml
   kubectl get storageclass loreon-gp3-database loreon-gp3-test
   ```

2. Confirm `loreon-gp3-database` is the default and uses `Retain`, and `loreon-gp3-test` uses `Delete`. Both use `WaitForFirstConsumer`. Claims without a specified storage class use the database class by default, so their volumes also require manual cleanup after the claims are deleted.

3. Test the configuration in [storage-class.yaml](infra/shared/kubernetes/platform/storage-class.yaml) with the [sample test manifest](infra/tests/k8s/storage-test.yaml). It creates a temporary PVC and pod in `dev` using a 1 GiB claim with the `loreon-gp3-test` StorageClass. Wait for the pod, check that the claim is bound, and write and read a file on the mounted volume:

   ```powershell
   kubectl apply -f infra/tests/k8s/storage-test.yaml
   kubectl wait --for=condition=Ready pod/ebs-storage-test -n dev --timeout=180s
   kubectl get pod,pvc -n dev -o wide
   kubectl exec -n dev ebs-storage-test -- sh -c "echo 'Loreon Pay storage test' > /data/check.txt && cat /data/check.txt"
   ```

4. Delete and recreate only the test pod, then read the file from the existing claim:

   ```powershell
   kubectl delete pod ebs-storage-test -n dev
   kubectl apply -f infra/tests/k8s/storage-test.yaml
   kubectl wait --for=condition=Ready pod/ebs-storage-test -n dev --timeout=180s
   kubectl exec -n dev ebs-storage-test -- cat /data/check.txt
   ```

   The command prints `Loreon Pay storage test`, confirming that the file remains after the pod is replaced.

5. Remove the temporary test pod and claim:

   ```powershell
   kubectl delete -f infra/tests/k8s/storage-test.yaml
   ```

   The test StorageClass uses the `Delete` reclaim policy for its dynamically provisioned volume.

6. Check the test PersistentVolume by its name from the claim output. A `NotFound` response confirms that its Kubernetes object has been removed.

### 1.8 Check EKS Pod Identity

1. List the cluster's Pod Identity associations:

   ```powershell
   aws eks list-pod-identity-associations --cluster-name loreon-pay --region eu-west-1 --profile loreon-pay --output table
   ```

   Confirm the associations for `production/carts` and `kube-system/ebs-csi-controller-sa` are listed.

2. Check that the Pod Identity agent is running on the workers:

   ```powershell
   kubectl get pods -n kube-system -l app.kubernetes.io/name=eks-pod-identity-agent -o wide
   ```

   Confirm an agent pod is running on each worker. Association and agent status alone do not test a workload's access to AWS.

3. Copy the [temporary IAM role and association example](infra/tests/terraform/pod-identity-test.tf.example) into the Terraform root, then plan and apply it. The example has no AWS service permissions attached.

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   Copy-Item ../../tests/terraform/pod-identity-test.tf.example dev-identity-test.tf
   terraform plan "-out=identity-test.tfplan"
   ```

   Review the plan: the role and association should be the only additions, with no unexpected changes or deletions. Apply the reviewed plan:

   ```powershell
   terraform apply "identity-test.tfplan"
   ```

4. From the repository root, create the temporary service account and pod using the [identity test manifest](infra/tests/k8s/identity-test.yaml):

   ```powershell
   cd "<repository-path>"
   kubectl apply -f infra/tests/k8s/identity-test.yaml
   kubectl wait --for=condition=Ready pod/identity-test -n dev --timeout=180s
   kubectl logs identity-test -n dev
   ```

   Confirm the returned assumed role contains `loreon-pay-dev-identity-test-role`.

5. Remove the temporary pod and service account, then remove the example configuration from the Terraform root. Plan the cleanup and confirm that only the test association and role are destroyed before applying it:

   ```powershell
   cd "<repository-path>"
   kubectl delete -f infra/tests/k8s/identity-test.yaml
   cd "<repository-path>\infra\shared\terraform"
   Remove-Item dev-identity-test.tf
   terraform plan "-out=identity-cleanup.tfplan"
   ```

   Review the cleanup plan before applying it:

   ```powershell
   terraform apply "identity-cleanup.tfplan"
   ```

### 1.9 Install the Secrets Store provider

1. From the Terraform directory, review and apply the Terraform plan containing the AWS Secrets Store CSI provider EKS add-on:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   terraform plan "-out=secrets-addon.tfplan"
   terraform apply "secrets-addon.tfplan"
   ```

2. Verify the add-on:

   ```powershell
   aws eks describe-addon --cluster-name loreon-pay --addon-name aws-secrets-store-csi-driver-provider --region eu-west-1 --profile loreon-pay --query "addon.{Name:addonName,Status:status,Health:health.issues}" --output json
   ```

   Confirm the status is `ACTIVE` and the health issues list is empty.

### 1.10 Test Secrets Manager access from a pod

This test uses a dummy value to check that a pod can mount a Secrets Manager secret using EKS Pod Identity. The IAM policy grants access to the test secret only.

1. From the Terraform directory, copy the [test Terraform example](infra/tests/terraform/secrets-test.tf.example) into the root configuration. Review the plan before applying it:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   Copy-Item ../../tests/terraform/secrets-test.tf.example dev-secrets-test.tf
   terraform validate
   terraform plan "-out=secrets-test.tfplan"
   ```

   The test plan adds a secret, an IAM role and policy, and a Pod Identity association. Confirm there are no unexpected changes or deletions before applying.

   ```powershell
   terraform apply "secrets-test.tfplan"
   ```

2. Add a non-sensitive test value. Do not use a real password in this command:

   ```powershell
   aws secretsmanager put-secret-value --secret-id "loreon-pay/dev/secrets-test" --secret-string "non-sensitive-test-value" --region eu-west-1 --profile loreon-pay
   ```

3. From the repository root, apply the [test manifest](infra/tests/k8s/secrets-test.yaml) and check its result:

   ```powershell
   cd "<repository-path>"
   kubectl apply -f infra/tests/k8s/secrets-test.yaml
   kubectl wait --for=condition=Ready pod/secrets-test -n dev --timeout=180s
   kubectl logs secrets-test -n dev
   ```

   The expected output is `SECRET_MOUNT_OK`.

   ![Successful Secrets Manager mount test](docs/screenshots/10-secrets-manager-pod-mount.png)

4. Remove the test pod and service account, then remove the test Terraform configuration. Review the cleanup plan before applying it:

   ```powershell
   cd "<repository-path>"
   kubectl delete -f infra/tests/k8s/secrets-test.yaml
   cd "<repository-path>\infra\shared\terraform"
   Remove-Item dev-secrets-test.tf
   terraform plan "-out=secrets-test-cleanup.tfplan"
   ```

   Confirm the plan destroys only the four temporary test resources, then apply it:

   ```powershell
   terraform apply "secrets-test-cleanup.tfplan"
   ```

   The dummy secret uses immediate deletion for this test. Use an appropriate recovery window for real secrets.

### 1.11 Test network-policy enforcement

Manage the VPC CNI configuration with [network-policy.tf](infra/shared/terraform/network-policy.tf). From the Terraform directory, review and apply the plan, then check the add-on and worker rollout:

```powershell
cd "<repository-path>\infra\shared\terraform"
terraform validate
terraform plan "-out=vpc-cni.tfplan"
```

Review the plan before applying it. Then check the add-on and worker rollout:

```powershell
terraform apply "vpc-cni.tfplan"
aws eks describe-addon --cluster-name loreon-pay --addon-name vpc-cni --region eu-west-1 --profile loreon-pay --query "addon.{Version:addonVersion,Status:status,Health:health.issues,Configuration:configurationValues}" --output json
kubectl rollout status daemonset/aws-node -n kube-system --timeout=180s
```

Confirm that the add-on is `ACTIVE`, has no health issues, and its configuration enables network policy. Review conflicts and existing CNI settings before converting a self-managed installation.

From the repository root, run the following test to check that a policy blocks traffic to a selected server pod.

1. Create the test client and server using the [test workloads](infra/tests/k8s/network-policy-test.yaml):

   ```powershell
   cd "<repository-path>"
   kubectl apply -f infra/tests/k8s/network-policy-test.yaml
   kubectl rollout status deployment/netpol-server -n dev --timeout=180s
   kubectl rollout status deployment/netpol-client -n dev --timeout=180s
   kubectl exec -n dev deployment/netpol-client -- wget -q -O- -T 5 http://netpol-server
   ```

   Confirm the request returns the NGINX welcome page.

2. Apply the [deny policy](infra/tests/k8s/network-policy-deny.yaml), wait for it to take effect, and retry the request:

   ```powershell
   kubectl apply -f infra/tests/k8s/network-policy-deny.yaml
   kubectl exec -n dev deployment/netpol-client -- wget -q -O- -T 5 http://netpol-server
   ```

   A timeout is expected while the policy blocks ingress to the server.

3. Remove the policy and retry after it takes effect. The welcome page should return:

   ```powershell
   kubectl delete -f infra/tests/k8s/network-policy-deny.yaml
   kubectl exec -n dev deployment/netpol-client -- wget -q -O- -T 5 http://netpol-server
   ```

   ![Network policy blocks and restores traffic](docs/screenshots/11-network-policy-enforcement.png)

4. Remove the test workloads:

   ```powershell
   kubectl delete -f infra/tests/k8s/network-policy-test.yaml
   ```

</details>

## Phase 2: Traffic and platform

<details>
<summary>View Phase 2 steps</summary>

### 2.1 Install the AWS Load Balancer Controller

The controller manages AWS load balancers for Kubernetes Ingress resources. Terraform creates its IAM role, policy, and Pod Identity association.

1. From the Terraform directory, review and apply the controller permissions:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   terraform validate
   terraform plan "-out=load-balancer-controller.tfplan"
   ```

   Confirm the plan adds the controller role, policy, and Pod Identity association without unexpected changes, then apply:

   ```powershell
   terraform apply "load-balancer-controller.tfplan"
   aws eks list-pod-identity-associations --cluster-name loreon-pay --region eu-west-1 --profile loreon-pay --query "associations[?serviceAccount=='aws-load-balancer-controller'].{Namespace:namespace,ServiceAccount:serviceAccount,AssociationId:associationId}" --output table
   ```

2. Install cert-manager to issue the controller webhook certificate, then verify its deployments:

   ```powershell
   kubectl apply -f https://github.com/cert-manager/cert-manager/releases/download/v1.21.3/cert-manager.yaml
   kubectl rollout status deployment/cert-manager -n cert-manager --timeout=180s
   kubectl rollout status deployment/cert-manager-cainjector -n cert-manager --timeout=180s
   kubectl rollout status deployment/cert-manager-webhook -n cert-manager --timeout=180s
   ```

3. Create a temporary controller manifest with the VPC ID from Terraform, then apply it:

   ```powershell
   $vpcId = terraform output -raw vpc_id
   $controllerTemplate = "..\kubernetes\platform\controllers\load-balancer-controller.yaml"
   $controllerFile = Join-Path $env:TEMP "loreon-load-balancer-controller.yaml"
   $manifest = (Get-Content $controllerTemplate -Raw).Replace("REPLACE_WITH_VPC_ID", $vpcId)
   [System.IO.File]::WriteAllText($controllerFile, $manifest, [System.Text.UTF8Encoding]::new($false))
   kubectl apply -f $controllerFile
   kubectl rollout status deployment/aws-load-balancer-controller -n kube-system --timeout=180s
   kubectl get pods -n kube-system -l app.kubernetes.io/name=aws-load-balancer-controller -o wide
   ```

   Confirm the deployment rolls out and both controller pods are `Running` and `Ready` on different worker nodes. The manifest requests two replicas and uses preferred pod anti-affinity to encourage separate nodes.

   ![Cert-manager and load balancer controller setup](docs/screenshots/12-load-balancer-controller-setup.png)
   ![Initial load balancer controller rollout and ready pod](docs/screenshots/12b-load-balancer-controller-ready.png)
   ![Two load balancer controller replicas on separate nodes](docs/screenshots/13-load-balancer-controller-replicas.png)

### 2.2 Install Karpenter

1. From the Terraform directory, validate, plan, and apply the Karpenter AWS resources after reviewing the plan:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   terraform validate
   terraform plan "-out=karpenter.tfplan"
   ```

   Review the plan before applying it:

   ```powershell
   terraform apply "karpenter.tfplan"
   ```

2. Install Helm on the local computer, then install the controller:

   ```powershell
   helm upgrade --install karpenter oci://public.ecr.aws/karpenter/karpenter --version 1.9.0 --namespace kube-system --set settings.clusterName=loreon-pay --set settings.interruptionQueue=loreon-pay --wait --timeout 5m
   kubectl get deployment karpenter -n kube-system
   kubectl get pods -n kube-system -l app.kubernetes.io/name=karpenter -o wide
   ```

   Confirm that both controller replicas are Ready.

   ![Karpenter controller replicas ready](docs/screenshots/14-karpenter-controller-ready.png)

3. Configure the [NodePool and EC2NodeClass](infra/shared/kubernetes/platform/controllers/karpenter-nodepool.yaml). From the Terraform directory, resolve the EKS-optimized AMI and cluster security group and substitute them in a temporary manifest:

   ```powershell
   $amiId = aws ssm get-parameter --name "/aws/service/eks/optimized-ami/1.35/amazon-linux-2023/x86_64/standard/recommended/image_id" --region eu-west-1 --profile loreon-pay --query "Parameter.Value" --output text
   $clusterSecurityGroup = aws eks describe-cluster --name loreon-pay --region eu-west-1 --profile loreon-pay --query "cluster.resourcesVpcConfig.clusterSecurityGroupId" --output text
   $nodePoolTemplate = "..\kubernetes\platform\controllers\karpenter-nodepool.yaml"
   $nodePoolFile = Join-Path $env:TEMP "loreon-karpenter-nodepool.yaml"
   $manifest = (Get-Content $nodePoolTemplate -Raw).Replace("REPLACE_WITH_AMI_ID", $amiId).Replace("REPLACE_WITH_CLUSTER_SECURITY_GROUP_ID", $clusterSecurityGroup)
   [System.IO.File]::WriteAllText($nodePoolFile, $manifest, [System.Text.UTF8Encoding]::new($false))
   kubectl apply --dry-run=server -f $nodePoolFile
   kubectl apply -f $nodePoolFile
   kubectl wait --for=condition=Ready ec2nodeclass/loreon-pay --timeout=180s
   kubectl get nodepool loreon-pay
   ```

4. From the repository root, run the [scale-out test](infra/tests/k8s/karpenter-scale-test.yaml). This launches a billable EC2 instance:

   ```powershell
   cd "<repository-path>"
   kubectl apply -f infra/tests/k8s/karpenter-scale-test.yaml
   kubectl rollout status deployment/karpenter-scale-test -n dev --timeout=600s
   kubectl get nodeclaims
   kubectl get nodes -L karpenter.sh/nodepool,topology.kubernetes.io/zone
   kubectl get pods -n dev -l app=karpenter-scale-test -o wide
   ```

   Verify the NodeClaim and node are Ready and the test pod runs on the Karpenter-managed node. Remove the workload and check for scale-down after the node has been empty for at least five minutes:

   ```powershell
   kubectl delete -f infra/tests/k8s/karpenter-scale-test.yaml
   kubectl get nodeclaims
   kubectl get nodes -L karpenter.sh/nodepool
   ```

   Confirm that the test NodeClaim and node are gone. Check the test EC2 instance state using the instance ID from the NodeClaim or the EC2 console:

   ```powershell
   aws ec2 describe-instances --instance-ids "<test-instance-id>" --region eu-west-1 --profile loreon-pay --query "Reservations[].Instances[].State.Name" --output text
   ```

   Confirm the state is `terminated`. If the node remains, inspect Karpenter logs and node workloads rather than assuming the EC2 instance was terminated.

### 2.3 Install Metrics Server

Metrics Server supplies current CPU and memory readings for Kubernetes nodes and pods. Horizontal Pod Autoscalers use these readings when scaling application replicas. [The Terraform configuration](infra/shared/terraform/metrics-server.tf) installs it as an EKS community add-on.

1. From the Terraform directory, sign in and preserve the cluster's current API allowlist so the plan changes only Metrics Server:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   aws sso login --profile loreon-pay
   $env:AWS_PROFILE = "loreon-pay"
   $env:TF_VAR_api_public_access_cidrs = (
     aws eks describe-cluster `
       --name loreon-pay `
       --region eu-west-1 `
       --profile loreon-pay `
       --query "cluster.resourcesVpcConfig.publicAccessCidrs" `
       --output json | Out-String
   ).Trim()
   terraform validate
   terraform plan "-out=metrics-server.tfplan"
   ```

   Review the plan. It should add only `aws_eks_addon.metrics_server`, with no changes or deletions. Apply that plan:

   ```powershell
   terraform apply "metrics-server.tfplan"
   ```

2. Verify the add-on and confirm that Kubernetes can read resource usage:

   ```powershell
   aws eks describe-addon `
     --cluster-name loreon-pay `
     --addon-name metrics-server `
     --region eu-west-1 `
     --profile loreon-pay `
     --query "addon.{Version:addonVersion,Status:status,Health:health.issues}" `
     --output json
   kubectl rollout status deployment/metrics-server -n kube-system --timeout=180s
   kubectl top nodes
   kubectl top pods -A
   ```

   Confirm the add-on is `ACTIVE` with no health issues, the deployment completes its rollout, and the `top` commands show CPU and memory readings. These are current usage readings; Prometheus will provide historical metrics and alerting.

</details>

## Phase 3: Data services

<details>
<summary>View Phase 3 steps</summary>

### 3.1 Create separate non-production cart tables

The [non-production DynamoDB configuration](infra/shared/terraform/dynamodb-nonproduction.tf) creates separate tables and access roles for `dev` and `staging-qa`. The [production table](infra/shared/terraform/dynamodb.tf) remains separate. Each `carts` service account receives access only to its environment's table.

1. From the Terraform directory, sign in and retain the current EKS API allowlist in the plan:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   aws sso login --profile loreon-pay
   $env:AWS_PROFILE = "loreon-pay"
   $env:TF_VAR_api_public_access_cidrs = (
     aws eks describe-cluster `
       --name loreon-pay `
       --region eu-west-1 `
       --profile loreon-pay `
       --query "cluster.resourcesVpcConfig.publicAccessCidrs" `
       --output json | Out-String
   ).Trim()
   terraform validate
   terraform plan "-out=nonproduction-carts.tfplan"
   ```

   Review the plan for eight additions and no unrelated changes or deletions: two tables, two IAM roles, two role policies, and two Pod Identity associations. Apply the saved plan:

   ```powershell
   terraform apply "nonproduction-carts.tfplan"
   ```

2. Check both tables and the customer lookup indexes:

   ```powershell
   foreach ($environment in @("dev", "staging-qa")) {
     aws dynamodb describe-table `
       --table-name "loreon-pay-$environment-carts" `
       --region eu-west-1 `
       --profile loreon-pay `
       --query "Table.{Name:TableName,Status:TableStatus,Index:GlobalSecondaryIndexes[0].IndexName,IndexStatus:GlobalSecondaryIndexes[0].IndexStatus}" `
       --output table
   }

   aws eks list-pod-identity-associations `
     --cluster-name loreon-pay `
     --region eu-west-1 `
     --profile loreon-pay `
     --query "associations[?serviceAccount=='carts'].{Namespace:namespace,ServiceAccount:serviceAccount}" `
     --output table
   ```

   Confirm both tables and indexes are `ACTIVE`, and `carts` has associations in `dev`, `staging-qa`, and `production`.

   ![Non-production cart tables and environment-specific associations](docs/screenshots/15-nonproduction-cart-tables.png)

### 3.2 Provision the development catalog database

The [catalog RDS configuration](infra/shared/terraform/catalog-rds.tf) provisions a private Amazon RDS for MariaDB instance for `dev`. It creates the `catalogdb` database, encrypts its storage, and requires encrypted connections. RDS generates and manages the administrator password in a Secrets Manager secret. The catalog application's separate credentials are configured after the database is available.

This development instance uses a single Availability Zone and 20 GiB of `gp3` storage. Its Terraform settings delete the disposable dev database and automated backups without a final snapshot during teardown. Production availability and data-retention settings must be configured separately.

1. Check the default MariaDB 10.11 version and whether the selected instance and storage are available in Ireland:

   ```powershell
   $defaultVersion = aws rds describe-db-engine-versions `
     --engine mariadb --engine-version 10.11 --default-only `
     --region eu-west-1 --profile loreon-pay `
     --query "DBEngineVersions[0].EngineVersion" --output text
   if ($LASTEXITCODE -ne 0 -or !$defaultVersion -or $defaultVersion -eq "None") {
     throw "Could not find the default MariaDB 10.11 version. Stop here."
   }

   aws rds describe-orderable-db-instance-options `
     --engine mariadb --engine-version $defaultVersion `
     --db-instance-class db.t4g.micro `
     --region eu-west-1 --profile loreon-pay `
     --query "OrderableDBInstanceOptions[?StorageType=='gp3'].{Version:EngineVersion,MinGiB:MinStorageSize,Encrypted:SupportsStorageEncryption}" `
     --output table
   ```

   Confirm an option supports encrypted storage with a minimum of 20 GiB.

2. From the Terraform directory, preserve the existing EKS API allowlist, validate the configuration and create a plan:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   $env:TF_VAR_api_public_access_cidrs = (
     aws eks describe-cluster `
       --name loreon-pay --region eu-west-1 --profile loreon-pay `
       --query "cluster.resourcesVpcConfig.publicAccessCidrs" `
       --output json | Out-String
   ).Trim()
   if ($LASTEXITCODE -ne 0 -or -not $env:TF_VAR_api_public_access_cidrs) {
     throw "Could not read the EKS access list. Stop here."
   }

   terraform validate
   if ($LASTEXITCODE -ne 0) { throw "Terraform validation failed. Stop here." }
   terraform plan "-out=catalog-rds.tfplan"
   ```

   Review the plan for the dev RDS instance, subnet group, security group, and parameter group. On a fresh build, it may also create the application Secrets Manager entry defined in [catalog-secrets.tf](infra/shared/terraform/catalog-secrets.tf). Investigate unrelated changes before applying.

3. Apply the reviewed plan and verify the instance:

   ```powershell
   terraform apply "catalog-rds.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "RDS creation failed. Stop here." }

   aws rds describe-db-instances `
     --db-instance-identifier loreon-pay-dev-catalog `
     --region eu-west-1 --profile loreon-pay `
     --query "DBInstances[0].{Status:DBInstanceStatus,Version:EngineVersion,Public:PubliclyAccessible,Encrypted:StorageEncrypted,Endpoint:Endpoint.Address}" `
     --output table
   ```

   Confirm the instance is `available`, is not public, and has storage encryption enabled. The endpoint will be used by the catalog service and its connection test.

   ![Development catalog RDS instance available and encrypted](docs/screenshots/16-rds-catalog-available.png)

### 3.3 Prepare a catalog database client

The development RDS instance is private, so use the [temporary MariaDB client pod](infra/tests/k8s/catalog-rds-client.yaml) inside the cluster to configure and test the catalog connection. The pod starts without database credentials; the test script uses temporary credential files and removes them afterward. Download the [AWS RDS certificate bundle](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html) for Ireland so the client can verify the database server's identity.

```powershell
cd "<repository-path>"

kubectl apply -f infra/tests/k8s/catalog-rds-client.yaml
if ($LASTEXITCODE -ne 0) { throw "Could not create the client pod. Stop here." }

kubectl wait --for=condition=Ready pod/catalog-rds-client -n dev --timeout=60s
if ($LASTEXITCODE -ne 0) { throw "Client pod is not ready. Stop here." }

$rdsCaFile = Join-Path $env:TEMP "loreon-rds-ca.pem"
Invoke-WebRequest `
  -Uri "https://truststore.pki.rds.amazonaws.com/eu-west-1/eu-west-1-bundle.pem" `
  -OutFile $rdsCaFile -UseBasicParsing -ErrorAction Stop

Get-Content -LiteralPath $rdsCaFile -Raw |
  kubectl exec -i -n dev catalog-rds-client -c client -- sh -c "cat > /tmp/rds-ca.pem"
if ($LASTEXITCODE -ne 0) { throw "Could not copy the RDS certificate. Stop here." }

Remove-Item -LiteralPath $rdsCaFile
"Catalog client ready."
```

The wait returns as soon as the pod is ready, up to 60 seconds. Keep the pod available for the catalog connection test.

### 3.4 Configure and test the catalog database login

The [catalog RDS test script](infra/tests/k8s/catalog-rds-test.ps1) uses the RDS-managed administrator credentials to configure `catalog_user`, the login used by the catalog service, and grants it access to `catalogdb`. It then connects as the application login over TLS, writes and reads a temporary row, and verifies the result. After the test passes, it creates or updates the value of the dev catalog secret if needed. The temporary table is removed when the connection closes.

1. From the repository root, run the script with the client pod and RDS certificate prepared in the previous step:

   ```powershell
   cd "<repository-path>"
   & .\infra\tests\k8s\catalog-rds-test.ps1
   if (-not $?) { throw "Catalog test failed. Stop here." }
   ```

   Confirm the output is `CATALOG_RDS_TEST_OK`. The script does not print passwords. It uses temporary credential files in the client pod and, when updating the application secret, the local user temp directory; it removes them on normal cleanup. If the script fails after configuring the database login, correct the error and rerun it before deploying the application.

2. Remove the temporary client pod:

   ```powershell
   kubectl delete -f infra/tests/k8s/catalog-rds-client.yaml
   ```

   Expected output from the test and cleanup:

   ```text
   CATALOG_RDS_TEST_OK
   pod "catalog-rds-client" deleted from dev namespace
   ```

This test verifies the dev database login and read/write access. The catalog application itself is deployed and verified during manual application delivery.

### 3.5 Deploy and test PostgreSQL for orders in dev

The orders service uses PostgreSQL. The [Terraform configuration](infra/shared/terraform/orders-postgres.tf) defines separate Secrets Manager entries for its administrator and application passwords, plus the Pod Identity permissions needed by the database pod. The [Kubernetes manifest](infra/dev/kubernetes/data/orders-db.yaml) runs one development PostgreSQL replica with a retained EBS volume.

1. From the Terraform directory, preserve the current EKS API allowlist and plan the AWS resources:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   $cidrs = aws eks describe-cluster `
     --name loreon-pay --region eu-west-1 --profile loreon-pay `
     --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json | Out-String
   if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($cidrs) -or $cidrs.Trim() -eq "null") {
     throw "Could not read the EKS access list. Stop here."
   }
   $env:TF_VAR_api_public_access_cidrs = $cidrs.Trim()
   terraform validate
   if ($LASTEXITCODE -ne 0) { throw "Terraform validation failed. Stop here." }
   terraform plan "-out=orders-postgres.tfplan"
   ```

   On a fresh build, review the five additions: two secret entries, an IAM role and policy, and a Pod Identity association. Existing resources may already be present. Investigate unrelated changes before applying the reviewed plan:

   ```powershell
   terraform apply "orders-postgres.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "PostgreSQL AWS setup failed. Stop here." }
   ```

2. From the repository root, check for an existing database and initialize missing secret values. The [Python initializer](infra/dev/kubernetes/data/initialize-orders-secrets.py) keeps existing current passwords and does not print them:

   ```powershell
   cd "<repository-path>"
   $expectedContext = aws eks describe-cluster --name loreon-pay --region eu-west-1 --profile loreon-pay --query "cluster.arn" --output text
   if ($LASTEXITCODE -ne 0) { throw "Could not read the cluster identity. Stop here." }
   $context = kubectl config current-context
   if ($LASTEXITCODE -ne 0 -or $context -ne $expectedContext) { throw "Unexpected Kubernetes context. Stop here." }
   $existing = @(kubectl get statefulset/orders-db pvc/data-orders-db-0 -n dev --ignore-not-found -o name)
   if ($LASTEXITCODE -ne 0) { throw "Could not check PostgreSQL resources. Stop here." }
   if ($existing.Count -gt 0) { $existing; throw "PostgreSQL resources already exist. Stop here." }
   if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Python was not found. Stop here." }
   python .\infra\dev\kubernetes\data\initialize-orders-secrets.py
   if ($LASTEXITCODE -ne 0) { throw "Secret initialization failed. Stop here." }
   ```

3. Validate and create the PostgreSQL resources, then check that the pod is ready and its claim is bound:

   ```powershell
   kubectl apply --dry-run=server -f infra/dev/kubernetes/data/orders-db.yaml
   if ($LASTEXITCODE -ne 0) { throw "PostgreSQL validation failed. Stop here." }
   kubectl apply -f infra/dev/kubernetes/data/orders-db.yaml
   if ($LASTEXITCODE -ne 0) { throw "PostgreSQL deployment failed. Stop here." }
   kubectl get statefulset,pods,pvc -n dev -o wide
   ```

   Confirm `orders-db` and `orders-db-0` are `1/1`, the pod is `Running`, and `data-orders-db-0` is `Bound`. The claim can take time to provision in the pod's Availability Zone.

   ![PostgreSQL pod ready, claim bound, and original database test output](docs/screenshots/17-postgresql-ready-and-test.png)

   The image records the original test run, including a shell-wrapper message; the SQL returned the expected value. The command below uses an updated wrapper.

4. Run one read/write test as the application login. The transaction is rolled back, so the test table does not remain. The password stays inside the pod and is not printed:

   ```powershell
   $sql = "BEGIN; CREATE TABLE public.loreon_orders_test (message text); INSERT INTO public.loreon_orders_test VALUES ('ORDERS_DB_TEST_OK'); SELECT message FROM public.loreon_orders_test; ROLLBACK;"
   $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($sql))
   $command = "printf %s $encoded | base64 -d | PGPASSWORD=`$(cat /mnt/orders-secrets/app-password) psql -X -h orders-db -U orders_user -d orders -v ON_ERROR_STOP=1 -qAt"
   $testOutput = @(kubectl exec -n dev orders-db-0 -c postgres -- sh -c $command)
   if ($LASTEXITCODE -ne 0 -or $testOutput -notcontains "ORDERS_DB_TEST_OK") { throw "PostgreSQL test failed. Stop here." }
   $testOutput
   ```

   Expected output: `ORDERS_DB_TEST_OK`. Encoding carries the SQL safely to the pod; it is not encryption. This test verifies the dev database login and read/write access; the application is tested during manual delivery.

### 3.6 Deploy and test Redis for checkout in dev

The checkout service uses Redis to store checkout state. The [Terraform configuration](infra/shared/terraform/checkout-redis.tf) defines a Secrets Manager entry and Pod Identity permissions for the Redis pod. The [Kubernetes manifest](infra/dev/kubernetes/data/checkout-redis.yaml) runs one password-protected development Redis replica with a retained EBS volume.

1. From the Terraform directory, preserve the current EKS API allowlist and review the AWS resources:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   $cidrs = aws eks describe-cluster `
     --name loreon-pay --region eu-west-1 --profile loreon-pay `
     --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json | Out-String
   if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($cidrs) -or $cidrs.Trim() -eq "null") {
     throw "Could not read the EKS access list. Stop here."
   }
   $env:TF_VAR_api_public_access_cidrs = $cidrs.Trim()
   terraform validate
   if ($LASTEXITCODE -ne 0) { throw "Terraform validation failed. Stop here." }
   terraform plan "-out=checkout-redis.tfplan"
   ```

   For a fresh build, expect the secret entry, an IAM role and policy, and a Pod Identity association. If Terraform already tracks a resource, it will not appear as a new addition. Investigate unrelated changes before applying the plan.

   Only when the reviewed plan contains the intended resources and changes, apply it:

   ```powershell
   terraform apply "checkout-redis.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "Redis AWS setup failed. Stop here." }
   ```

2. From the repository root, verify the cluster context and check for an existing Redis workload. The Secrets Manager command displays version metadata, not the password:

   ```powershell
   cd "<repository-path>"
   $expectedContext = aws eks describe-cluster --name loreon-pay --region eu-west-1 --profile loreon-pay --query "cluster.arn" --output text
   if ($LASTEXITCODE -ne 0) { throw "Could not read the cluster identity. Stop here." }
   $context = kubectl config current-context
   if ($LASTEXITCODE -ne 0 -or $context -ne $expectedContext) { throw "Unexpected Kubernetes context. Stop here." }
   $existing = @(kubectl get statefulset/checkout-redis pvc/data-checkout-redis-0 -n dev --ignore-not-found -o name --request-timeout=10s)
   if ($LASTEXITCODE -ne 0) { throw "Could not check Redis resources. Stop here." }
   if ($existing.Count -gt 0) { $existing; throw "Redis resources already exist. Stop here." }
   aws secretsmanager describe-secret --secret-id "loreon-pay/dev/checkout-redis" --region eu-west-1 --profile loreon-pay --query "VersionIdsToStages" --output json --no-cli-pager
   if ($LASTEXITCODE -ne 0) { throw "Could not inspect the Redis secret. Stop here." }
   ```

3. Validate the manifest and initialize the password. The [Python initializer](infra/dev/kubernetes/data/initialize-checkout-redis-secret.py) keeps an existing current password and does not print it:

   ```powershell
   kubectl apply --dry-run=server -f infra/dev/kubernetes/data/checkout-redis.yaml --request-timeout=15s
   if ($LASTEXITCODE -ne 0) { throw "Redis validation failed. Stop here." }
   python .\infra\dev\kubernetes\data\initialize-checkout-redis-secret.py
   if ($LASTEXITCODE -ne 0) { throw "Redis password setup failed. Stop here." }
   ```

4. Create the Redis resources and check their status:

   ```powershell
   kubectl apply -f infra/dev/kubernetes/data/checkout-redis.yaml
   if ($LASTEXITCODE -ne 0) { throw "Redis deployment failed. Stop here." }
   kubectl get statefulset,pods,pvc -n dev -o wide
   ```

   Confirm `checkout-redis` and `checkout-redis-0` are `1/1`, the pod is `Running`, and `data-checkout-redis-0` is `Bound`. The pod can initially be `Pending` while its EBS volume is provisioned and attached.

5. Run one authenticated write/read/delete test through the Redis service. The password stays inside the pod. The test key expires after 60 seconds if the test is interrupted:

   ```powershell
   $redisCheck = @(
     'set -eu'
     'export REDISCLI_AUTH=$(cat /mnt/redis-secrets/password)'
     'key=loreon:redis-test:$$'
     'redis-cli --raw -h checkout-redis SET $key REDIS_TEST_OK EX 60 NX | grep -qx OK'
     'redis-cli --raw -h checkout-redis GET $key | grep -qx REDIS_TEST_OK'
     'redis-cli --raw -h checkout-redis DEL $key | grep -qx 1'
     'echo REDIS_TEST_OK'
   ) -join '; '

   kubectl exec -n dev checkout-redis-0 -c redis -- sh -c $redisCheck
   if ($LASTEXITCODE -ne 0) { throw "Redis test failed. Stop here." }
   ```

   Expected output: `REDIS_TEST_OK`.

   ![Successful Redis write, read and delete test](docs/screenshots/18-redis-functional-test.png)

This verifies the dev Redis service and password, not the checkout application's connection, failover, or recovery after a restart. Before connecting checkout, prevent its topology endpoint from displaying credentials in the Redis URL. The single development replica does not provide cross-AZ failover; production availability and encrypted connections need their own configuration and verification.

### 3.7 Deploy RabbitMQ for orders in dev

The orders service uses RabbitMQ for messaging. The [RabbitMQ manifest](infra/dev/kubernetes/data/orders-rabbitmq.yaml) defines three brokers, each with a 5 GiB EBS claim, and places the brokers in different availability zones. It retains the supplied RabbitMQ 3 image for this development setup. The image is outside community support; the supplied orders queue must be updated for the intended quorum-queue design during application delivery.

1. Install the RabbitMQ Cluster Operator. Cert-manager was installed in an earlier step. The operator manages the broker resources; this command does not create the brokers:

   ```powershell
   cd "<repository-path>"
   kubectl apply --server-side -f "https://github.com/rabbitmq/cluster-operator/releases/download/v2.23.0/cluster-operator.yml"
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ operator installation failed. Stop here." }
   kubectl get deployments,pods -n rabbitmq-system
   kubectl get crd rabbitmqclusters.rabbitmq.com
   ```

   Confirm the operator deployment is `1/1` and its pod is `Running` before continuing.

2. Review the Terraform plan for the RabbitMQ administrator's Secrets Manager entry:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   $cidrs = aws eks describe-cluster `
     --name loreon-pay --region eu-west-1 --profile loreon-pay `
     --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json | Out-String
   if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($cidrs) -or $cidrs.Trim() -eq "null") {
     throw "Could not read the EKS access list. Stop here."
   }
   $env:TF_VAR_api_public_access_cidrs = $cidrs.Trim()
   terraform validate
   if ($LASTEXITCODE -ne 0) { throw "Terraform validation failed. Stop here." }
   terraform plan "-out=orders-rabbitmq.tfplan"
   ```

   A fresh build needs the `aws_secretsmanager_secret.orders_rabbitmq_dev_admin` entry. Review the entire plan before applying it.

   > [!NOTE]
   > An existing secret will not appear as an addition if Terraform already tracks it. Review all proposed changes, including any unrelated changes, before applying the plan.

   If you expect the secret to already exist, the following checks show the tracked resource and secret version metadata without displaying the password:

   ```powershell
   terraform state list | Select-String -SimpleMatch "aws_secretsmanager_secret.orders_rabbitmq_dev_admin"
   aws secretsmanager describe-secret --secret-id "loreon-pay/dev/orders-rabbitmq-admin" `
     --region eu-west-1 --profile loreon-pay `
     --query "{Name:Name,Versions:VersionIdsToStages}" --output json --no-cli-pager
   ```

   On a fresh build, apply a saved plan only after confirming it contains the intended changes:

   ```powershell
   terraform apply "orders-rabbitmq.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ AWS setup failed. Stop here." }
   ```

3. Validate the broker manifest and initialize its administrator credentials. The [Python initializer](infra/dev/kubernetes/data/initialize-rabbitmq-admin-secret.py) stores the password in Secrets Manager and creates the Kubernetes Secret consumed by the operator without printing the password:

   ```powershell
   cd "<repository-path>"
   kubectl apply --dry-run=server -f infra/dev/kubernetes/data/orders-rabbitmq.yaml
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ manifest validation failed. Stop here." }
   python infra/dev/kubernetes/data/initialize-rabbitmq-admin-secret.py
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ credential setup failed. Stop here." }
   ```

4. Deploy the brokers and check their status:

   ```powershell
   kubectl apply -f infra/dev/kubernetes/data/orders-rabbitmq.yaml
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ deployment failed. Stop here." }
   kubectl get rabbitmqcluster rabbitmq -n dev
   kubectl get statefulset,pods,pvc -n dev -o wide
   ```

   The pods can initially be `Pending` while their volumes are provisioned and attached. Check again after startup:

   ```powershell
   kubectl get rabbitmqcluster rabbitmq -n dev
   kubectl get pods -n dev -l app.kubernetes.io/name=rabbitmq -o wide
   ```

   Confirm `ALLREPLICASREADY` and `RECONCILESUCCESS` are `True`, all three pods are `1/1 Running`, and each broker is on a worker in a different availability zone. Confirm the three RabbitMQ claims are `Bound`.

   ![RabbitMQ brokers running across three workers](docs/screenshots/19-rabbitmq-brokers-ready.png)

5. Run one functional test in dev. The [test manifest](infra/tests/k8s/rabbitmq-quorum-test.yaml) starts a temporary pod that creates a quorum queue, checks its three online members, publishes and reads one message, then deletes the queue. The test uses the RabbitMQ management API and does not print the credentials.

   ```powershell
   kubectl apply --dry-run=server -f infra/tests/k8s/rabbitmq-quorum-test.yaml
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ test validation failed. Stop here." }
   kubectl apply -f infra/tests/k8s/rabbitmq-quorum-test.yaml
   if ($LASTEXITCODE -ne 0) { throw "RabbitMQ test pod creation failed. Stop here." }
   kubectl get pod rabbitmq-quorum-test -n dev
   ```

   When the test pod shows `Completed` or `Error`, read its output:

   ```powershell
   kubectl logs rabbitmq-quorum-test -n dev
   ```

   Expected output: `RABBITMQ_TEST_OK`.

   ![Successful RabbitMQ quorum queue and message test](docs/screenshots/20-rabbitmq-quorum-test.png)

   If the test fails, inspect its logs before cleanup. After a successful test, remove the temporary pod:

   ```powershell
   kubectl delete -f infra/tests/k8s/rabbitmq-quorum-test.yaml
   ```

</details>

## Phase 4: Manual application delivery

<details>
<summary>View Phase 4 steps</summary>

### 4.1 Review and test application changes

Review the Dockerfiles, configuration, health endpoints, and data connections for `ui`, `catalog`, `carts`, `checkout`, and `orders`. Use the archived original charts as a reference for ports and health checks where available. These checks used the reviewed changes that were subsequently committed as `1bcff60` on the `single-EKS-cluster` branch.

- Catalog supports a mounted password and a CA bundle so it can verify the RDS certificate and hostname. See the [catalog README](src/catalog/README.md).
- Checkout reads a mounted Redis password and displays only the host and port on its topology page. See the [checkout README](src/checkout/README.md).
- Orders declares a durable quorum queue with a requested initial size of three. See the [orders README](src/orders/README.md).
- The [application credential configuration](infra/shared/kubernetes/apps/README.md) defines dev service accounts, secret mounts, and the RabbitMQ application-account setup. The application Deployments and their connections are configured in a later step.

1. Review the Terraform plan for application secret access. Replace `<account-id>` with your 12-digit AWS account ID. The EKS access list is read from the existing cluster so the plan uses its current allowed addresses:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   aws sso login --profile loreon-pay
   if ($LASTEXITCODE -ne 0) { throw "AWS sign-in failed. Stop here." }
   $env:AWS_PROFILE = "loreon-pay"

   $account = (aws sts get-caller-identity --profile loreon-pay --region eu-west-1 --query "Account" --output text | Out-String).Trim()
   if ($LASTEXITCODE -ne 0 -or $account -ne "<account-id>") { throw "Unexpected AWS account. Stop here." }

   $cidrs = (aws eks describe-cluster --name loreon-pay --region eu-west-1 --profile loreon-pay --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json | Out-String).Trim()
   if ($LASTEXITCODE -ne 0 -or !$cidrs -or $cidrs -eq "null") { throw "Could not read the EKS access list. Stop here." }
   $env:TF_VAR_api_public_access_cidrs = $cidrs

   terraform validate
   if ($LASTEXITCODE -ne 0) { throw "Terraform validation failed. Stop here." }
   terraform plan "-out=application-access.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "Terraform plan failed. Stop here." }
   ```

   Review all proposed changes against the application-access configuration. Terraform omits resources that are already tracked and up to date; investigate unrelated changes before applying the plan.

   Apply the reviewed plan:

   ```powershell
   terraform apply "application-access.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "Application access setup failed. Stop here." }
   ```

2. Build the catalog test stage and run its connection-configuration tests:

   ```powershell
   cd "<repository-path>"
   docker build --target build-env --tag loreon-catalog-unit-check:local .\src\catalog
   if ($LASTEXITCODE -ne 0) { throw "Catalog build failed. Stop here." }
   docker run --rm loreon-catalog-unit-check:local go test ./repository
   if ($LASTEXITCODE -ne 0) { throw "Catalog test failed. Stop here." }
   ```

   Confirm the output reports `ok` for the catalog repository package.

3. Build the checkout test stage and run its password-handling and display tests:

   ```powershell
   docker build --target build --tag loreon-checkout-unit-check:local .\src\checkout
   if ($LASTEXITCODE -ne 0) { throw "Checkout build failed. Stop here." }
   docker run --rm loreon-checkout-unit-check:local yarn jest --runInBand
   if ($LASTEXITCODE -ne 0) { throw "Checkout tests failed. Stop here." }
   ```

   Confirm **2 test suites** and **5 tests** pass.

4. Build the orders test stage and check the queue definition:

   ```powershell
   docker build --target build-env --tag loreon-orders-unit-check:local .\src\orders
   if ($LASTEXITCODE -ne 0) { throw "Orders build failed. Stop here." }
   docker run --rm loreon-orders-unit-check:local ./mvnw -B "-Dtest=RabbitMQMessagingConfigTests" test
   if ($LASTEXITCODE -ne 0) { throw "Orders test failed. Stop here." }
   ```

   Confirm **1 test** passes and Maven reports `BUILD SUCCESS`.

5. Remove the three temporary test images:

   ```powershell
   docker image rm `
     loreon-catalog-unit-check:local `
     loreon-checkout-unit-check:local `
     loreon-orders-unit-check:local
   ```

   ![Orders queue test and removal of the three temporary images](docs/screenshots/21-orders-test-and-image-cleanup.png)

These checks test application configuration with sample values. They do not prove the applications can reach the live data services; those connections and the application journey are checked during the dev deployment.

### 4.2 Build and publish the application images

Build the five images for the EKS nodes' `linux/amd64` platform. Use a clean committed revision whose application images and Kubernetes manifests have compatible user IDs and file ownership. The screenshots show an example release; tag your images with the revision you build.

1. Set the release tag from the repository root:

   ```powershell
   cd "<repository-path>"
   $release = (git rev-parse HEAD).Trim()
   if ($LASTEXITCODE -ne 0 -or !$release) { throw "Could not read the release commit. Stop here." }
   ```

2. Build and inspect the UI image:

   ```powershell
   docker build --platform linux/amd64 --tag "loreon-pay-ui:$release" .\src\ui
   if ($LASTEXITCODE -ne 0) { throw "UI image build failed. Stop here." }
   docker image inspect "loreon-pay-ui:$release" --format 'Local image ID: {{.Id}} | Platform: {{.Os}}/{{.Architecture}}'
   if ($LASTEXITCODE -ne 0) { throw "Could not inspect the UI image. Stop here." }
   ```

3. Build and inspect the catalog image:

   ```powershell
   docker build --platform linux/amd64 --tag "loreon-pay-catalog:$release" .\src\catalog
   if ($LASTEXITCODE -ne 0) { throw "Catalog image build failed. Stop here." }
   docker image inspect "loreon-pay-catalog:$release" --format 'Local image ID: {{.Id}} | Platform: {{.Os}}/{{.Architecture}}'
   if ($LASTEXITCODE -ne 0) { throw "Could not inspect the catalog image. Stop here." }
   ```

4. Build and inspect the carts image. Its source directory is named `cart`:

   ```powershell
   docker build --platform linux/amd64 --tag "loreon-pay-carts:$release" .\src\cart
   if ($LASTEXITCODE -ne 0) { throw "Carts image build failed. Stop here." }
   docker image inspect "loreon-pay-carts:$release" --format 'Local image ID: {{.Id}} | Platform: {{.Os}}/{{.Architecture}}'
   if ($LASTEXITCODE -ne 0) { throw "Could not inspect the carts image. Stop here." }
   ```

5. Build and inspect the checkout image:

   ```powershell
   docker build --platform linux/amd64 --tag "loreon-pay-checkout:$release" .\src\checkout
   if ($LASTEXITCODE -ne 0) { throw "Checkout image build failed. Stop here." }
   docker image inspect "loreon-pay-checkout:$release" --format 'Local image ID: {{.Id}} | Platform: {{.Os}}/{{.Architecture}}'
   if ($LASTEXITCODE -ne 0) { throw "Could not inspect the checkout image. Stop here." }
   ```

6. Build and inspect the orders image:

   ```powershell
   docker build --platform linux/amd64 --tag "loreon-pay-orders:$release" .\src\orders
   if ($LASTEXITCODE -ne 0) { throw "Orders image build failed. Stop here." }
   docker image inspect "loreon-pay-orders:$release" --format 'Local image ID: {{.Id}} | Platform: {{.Os}}/{{.Architecture}}'
   if ($LASTEXITCODE -ne 0) { throw "Could not inspect the orders image. Stop here." }
   ```

Each inspection should show a local image ID and `Platform: linux/amd64`. The five images are now available locally, as shown in the screenshot below. Local image IDs are not Docker Hub registry digests; the registry digests are recorded after publishing.

![Five application images built locally in Docker Desktop](docs/screenshots/22-application-images-built.png)

7. Sign in to your Docker Hub account and create a public repository for each service using the names `loreon-pay-ui`, `loreon-pay-catalog`, `loreon-pay-carts`, `loreon-pay-checkout`, and `loreon-pay-orders`. If a repository already exists, check its visibility before using it.

   ```powershell
   docker login
   if ($LASTEXITCODE -ne 0) { throw "Docker Hub sign-in failed. Stop here." }
   ```

8. Tag the UI image with its Docker Hub address and push it. Replace `<your-docker-hub-username>` with your own Docker Hub username. Use the same terminal from step 1 so the chosen release tag remains available; if you opened a new terminal, set the release variable to that same commit SHA again. Keep the terminal open for steps 9–10:

   ```powershell
   $dockerHubUsername = "<your-docker-hub-username>"
   docker tag "loreon-pay-ui:$release" "${dockerHubUsername}/loreon-pay-ui:$release"
   if ($LASTEXITCODE -ne 0) { throw "Could not tag the UI image. Stop here." }
   docker push "${dockerHubUsername}/loreon-pay-ui:$release"
   if ($LASTEXITCODE -ne 0) { throw "Could not push the UI image. Stop here." }
   ```

9. Tag and push the catalog image:

   ```powershell
   docker tag "loreon-pay-catalog:$release" "${dockerHubUsername}/loreon-pay-catalog:$release"
   if ($LASTEXITCODE -ne 0) { throw "Could not tag the catalog image. Stop here." }
   docker push "${dockerHubUsername}/loreon-pay-catalog:$release"
   if ($LASTEXITCODE -ne 0) { throw "Could not push the catalog image. Stop here." }
   ```

10. Tag and push the remaining images:

    ```powershell
    foreach ($service in @("carts", "checkout", "orders")) {
        $localImage = "loreon-pay-${service}:$release"
        $hubImage = "${dockerHubUsername}/loreon-pay-${service}:$release"
        Write-Host "Pushing $hubImage"
        docker tag $localImage $hubImage
        if ($LASTEXITCODE -ne 0) { throw "Could not tag $service. Stop here." }
        docker push $hubImage
        if ($LASTEXITCODE -ne 0) { throw "Could not push $service. Stop here." }
    }
    ```

    ![Carts, checkout, and orders images pushed to Docker Hub](docs/screenshots/23-application-images-pushed.png)

11. Record the `digest: sha256:...` value returned by each push. These Docker Hub digests identify the exact images to reuse when deploying and promoting this release. The image tag for each repository is the full commit SHA above. The following table records the demonstration’s image digests as examples. Use the digest returned by each of your own pushes when configuring your deployment; a rebuilt image can have a different digest.

    | Image | Docker Hub digest |
    | --- | --- |
    | `loreon-pay-ui` | `sha256:8d06e5fa09d35807fd3b53827bb3ac8eedf9d4560dc0715783c3fd2f12867a4f` |
    | `loreon-pay-catalog` | `sha256:d97ff5e5d1d59e518372b85db5ae52e8948e3b6829591787b93b85ce81e06d47` |
    | `loreon-pay-carts` | `sha256:fcc2be17327a2611a42ed8f196c7a0338f70a87a912110c7dbf13a8328881ae9` |
    | `loreon-pay-checkout` | `sha256:6883ffbec39133c4d1d96d371eb303fbb762d585d4d5d74cd00638322095cac7` |
    | `loreon-pay-orders` | `sha256:06fe26ee79fe61a00a5989ede878f24dc90b7ff946fdb2234f2f65bd40d5f86e` |

    The recorded demonstration shows all five image repositories as public and containing images:

    ![The five public Loreon Pay image repositories on Docker Hub](docs/screenshots/24-docker-hub-repositories.png)

### 4.3 Prepare and validate the Kubernetes configuration

The [application configuration](infra/shared/kubernetes/apps/README.md) describes the shared Deployments and Services, the dev settings, secret mounts, and network policies. The dev overlay selects the five published image digests. It starts one replica per service and uses rolling updates.

In the [dev workload overlay](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/infra/dev/kubernetes/apps/workloads/kustomization.yaml), update `newName` for each of the five services to use your Docker Hub username and update `digest` to the value returned by your own push. For example, the UI entry has this shape:

```yaml
images:
  - name: loreon-pay-ui
    newName: docker.io/<your-docker-hub-username>/loreon-pay-ui
    digest: <full-sha256-digest-from-your-ui-push>
```

Replace both placeholders and repeat for `catalog`, `carts`, `checkout`, and `orders` before validating the dev overlay. When promoting the release, update the matching entries in the [staging-QA overlay](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/infra/staging-qa/kubernetes/apps/workloads/kustomization.yaml) and [production overlay](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/infra/production/kubernetes/apps/workloads/kustomization.yaml) with the same image names and digests after the preceding environment’s checks pass.

Check the existing dev network policies and ask the Kubernetes API to validate the workload resources without creating them. Replace `<account-id>` with your AWS account ID:

```powershell
cd "<repository-path>"

$context = kubectl config current-context
if ($LASTEXITCODE -ne 0 -or $context -ne "arn:aws:eks:eu-west-1:<account-id>:cluster/loreon-pay") {
    throw "Unexpected Kubernetes context. Stop here."
}

kubectl get networkpolicy -n dev -o yaml --request-timeout=30s
if ($LASTEXITCODE -ne 0) { throw "Could not read network policies. Stop here." }

kubectl apply --dry-run=server -k infra/dev/kubernetes/apps/workloads --request-timeout=30s
if ($LASTEXITCODE -ne 0) { throw "Application validation failed. Stop here." }
```

Confirm the dry run accepts the UI service account, generated ConfigMap, five Services, five Deployments, and the network policies. A server dry run validates the resources without creating them.

Initialize the RabbitMQ application password, apply the service accounts and secret mounts, and wait for the RabbitMQ account setup Job:

```powershell
python .\infra\dev\kubernetes\apps\initialize-rabbitmq-app-secret.py
if ($LASTEXITCODE -ne 0) { throw "RabbitMQ application secret setup failed. Stop here." }
kubectl apply -k infra/dev/kubernetes/apps
if ($LASTEXITCODE -ne 0) { throw "Application access setup failed. Stop here." }
kubectl wait --for=condition=complete job/orders-rabbitmq-user-setup -n dev --timeout=180s
if ($LASTEXITCODE -ne 0) { throw "RabbitMQ account setup did not complete. Stop here." }
```

Create the catalog ConfigMap with the dev RDS endpoint and the public AWS certificate bundle:

```powershell
$catalogEndpoint = terraform -chdir="<repository-path>\infra\shared\terraform" output -raw catalog_dev_endpoint
if ($LASTEXITCODE -ne 0 -or !$catalogEndpoint) { throw "Could not read the catalog endpoint. Stop here." }
$rdsCaFile = Join-Path $env:TEMP "loreon-dev-rds-ca.pem"
Invoke-WebRequest -Uri "https://truststore.pki.rds.amazonaws.com/eu-west-1/eu-west-1-bundle.pem" -OutFile $rdsCaFile -UseBasicParsing -ErrorAction Stop
kubectl create configmap catalog-rds-config -n dev "--from-literal=endpoint=$catalogEndpoint" "--from-file=ca.pem=$rdsCaFile"
if ($LASTEXITCODE -ne 0) { throw "Could not create the catalog configuration. Stop here." }
Remove-Item -LiteralPath $rdsCaFile
```

Apply the dev workload overlay using the image digests prepared above. The overlay also includes the [dev network policies](infra/dev/kubernetes/apps/workloads/network-policies.yaml), including `ui-ingress`, which allows reachable sources to connect to the UI on TCP port 8080:

```powershell
kubectl apply -k infra/dev/kubernetes/apps/workloads
if ($LASTEXITCODE -ne 0) { throw "Application deployment failed. Stop here." }
```

### 4.4 Verify the dev merchant journey

After the application credentials, catalog RDS configuration, RabbitMQ setup Job, and dev workload overlay are in place, check the application pods:

```shell
kubectl get deployments,pods -n dev -l "app.kubernetes.io/part-of=loreon-pay" -o wide --request-timeout=30s
```

In this run, all five Deployments and pods were `1/1` ready, with no pod restarts. A readiness check shows the pods can serve traffic; it does not by itself verify the complete journey.

Open the UI through a temporary connection from the local machine:

```shell
kubectl port-forward -n dev --address 127.0.0.1 service/ui 18080:8080
```

Keep the terminal open and visit [http://127.0.0.1:18080](http://127.0.0.1:18080). This address is local to the computer running the port-forward. Stop it with Ctrl+C when finished.

#### Inspect the application topology

In the application footer, select **Tools → Infrastructure** to open the topology page. It displays the four backend services and their configured connections: catalog to MariaDB on RDS, carts to DynamoDB, checkout to Redis, and orders to PostgreSQL and RabbitMQ. The catalog connection is labeled `mysql` on this page because the application uses a MySQL-compatible connection for MariaDB.

In this dev run, all four services were labeled `HEALTHY`. The labels indicate that the UI received each service's topology response; they do not by themselves verify every database operation or RabbitMQ message delivery.

![Development application topology and configured data-service connections](docs/screenshots/25-application-service-topology.png)

#### Test the merchant journey

Browse the payment products, add one to the activation basket, and select **Request go-live**. Complete the business details and the remaining demonstration forms using fictional data, then submit the request. In this dev run, the **Card Acquiring** selection produced a **Go-live requested** confirmation. The six screenshots show the journey in order; select any image to view it at full size. The UI renders each page, while the labels identify the services involved in the different stages. Catalog supplies product information, carts supports the basket, checkout handles the checkout stages, and the confirmation uses the result from the orders service.

| Home page (UI) | Activation basket (carts) | Business details (checkout) |
| :---: | :---: | :---: |
| [![Home page](docs/screenshots/25a-merchant-home.png)](docs/screenshots/25a-merchant-home.png) | [![Pending activation basket](docs/screenshots/25b-merchant-activation-basket.png)](docs/screenshots/25b-merchant-activation-basket.png) | [![Fictional business details](docs/screenshots/25c-merchant-business-details.png)](docs/screenshots/25c-merchant-business-details.png) |
| **Settlement option (checkout)** | **Demo billing method (checkout)** | **Confirmation (checkout and orders)** |
| [![Settlement option](docs/screenshots/25d-merchant-settlement-option.png)](docs/screenshots/25d-merchant-settlement-option.png) | [![Demo billing details](docs/screenshots/25e-merchant-billing-method.png)](docs/screenshots/25e-merchant-billing-method.png) | [![Go-live confirmation](docs/screenshots/25f-merchant-confirmation.png)](docs/screenshots/25f-merchant-confirmation.png) |

#### Check the recorded order

Orders stores its records in PostgreSQL. Use the order ID from the confirmation to look for the order, its fictional contact details, and its items. These commands only read the database.

1. Open a shell in the dev PostgreSQL pod:

   ```shell
   kubectl exec -it -n dev orders-db-0 -c postgres -- sh
   ```

2. At the pod's shell prompt, open the `orders` database as the application user:

   ```shell
   PGPASSWORD="$(cat /mnt/orders-secrets/app-password)" psql -h 127.0.0.1 -U orders_user -d orders -w
   ```

   The password is read from the mounted file inside the pod and is not printed. The `-w` option prevents a password prompt if the mounted password cannot be used.

3. At the PostgreSQL prompt, replace `<order-id-from-confirmation>` with the ID from the confirmation page and run:

   ```sql
   SELECT id, created_date FROM public.orders
   WHERE id = '<order-id-from-confirmation>';

   SELECT first_name, last_name, email FROM public.shipping_addresses
   WHERE order_id = '<order-id-from-confirmation>';

   SELECT product_id, quantity, unit_cost FROM public.order_items
   WHERE order_id = '<order-id-from-confirmation>';
   ```

   A matching order should return a row for the order and its fictional contact details, plus one or more item rows. If a query returns `(0 rows)`, check the order ID and investigate before recording success.

   In this dev run, all three queries returned one matching row. The order ID matched the confirmation, the fictional email was `20261117@example.com`, and the item had quantity `1` and unit cost `250`.

   ![PostgreSQL confirms the dev order, fictional contact details, and item](docs/screenshots/26-orders-record-verified.png)

4. When finished, enter `\q` to leave PostgreSQL, then `exit` to leave the pod shell.

### 4.5 Expose and verify the dev demo

The [dev Ingress](infra/dev/kubernetes/apps/workloads/ingress.yaml) asks the AWS Load Balancer Controller to create an internet-facing Application Load Balancer and route the merchant pages to the UI Service. It is applied separately from the workload overlay. The demo uses HTTP and fictional data only; trusted HTTPS and a domain/certificate are production follow-up work.

1. From the repository root, validate the Ingress without creating it:

   ```powershell
   kubectl apply --dry-run=server -f infra/dev/kubernetes/apps/workloads/ingress.yaml
   ```

   Kubernetes may warn that the Ingress class annotation is deprecated. The installed controller supports the annotation without a separate `IngressClass` resource.

2. Apply the reviewed Ingress and check its address:

   ```powershell
   kubectl apply -f infra/dev/kubernetes/apps/workloads/ingress.yaml
   kubectl get ingress loreon-pay-ui -n dev
   ```

   AWS may take a few minutes to create the load balancer and register a healthy UI target. Open `http://<ADDRESS>` using the address shown by Kubernetes. The address can change if the load balancer is recreated. In this run, the temporary address was `http://k8s-dev-loreonpa-28240f0826-894897661.eu-west-1.elb.amazonaws.com`.

   ![Dev homepage opened through the public load balancer address](docs/screenshots/27-public-demo-home.png)

3. Check that the utility, direct backend proxy, Documentation, and Infrastructure routes are not available through the public load balancer:

   ```powershell
   $demoAddress = kubectl get ingress loreon-pay-ui -n dev -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
   curl.exe -I "http://$demoAddress/utility/headers"
   curl.exe -I "http://$demoAddress/proxy/orders"
   curl.exe -I "http://$demoAddress/info"
   curl.exe -I "http://$demoAddress/topology"
   ```

   Each request should return `HTTP/1.1 404 Not Found`. The Documentation and Infrastructure footer links remain available through the local port-forward described in step 4.4, but are unavailable on the public demo.

   The browser screenshots show the expected responses for the two footer links. Select either image to view it at full size.

   | Documentation (`/info`) | Infrastructure (`/topology`) |
   | :---: | :---: |
   | [![Documentation page returns 404](docs/screenshots/28a-public-documentation-404.png)](docs/screenshots/28a-public-documentation-404.png) | [![Infrastructure page returns 404](docs/screenshots/28b-public-infrastructure-404.png)](docs/screenshots/28b-public-infrastructure-404.png) |

4. Repeat the merchant journey through the public address using fictional data. In this run, the public homepage, catalog, and stylesheet returned HTTP 200, and the four restricted routes above returned 404. A synthetic checkout returned **Go-live requested**.

#### Check the public-demo orders

Open a shell in the dev PostgreSQL pod:

```shell
kubectl exec -it -n dev orders-db-0 -c postgres -- sh
```

At the pod's `#` prompt, connect to the orders database. The password is read from the mounted file inside the pod and is not printed:

```shell
PGPASSWORD="$(cat /mnt/orders-secrets/app-password)" psql -h 127.0.0.1 -U orders_user -d orders -w
```

At the `orders=>` prompt, check the specific synthetic ALB test order:

```sql
SELECT id, created_date FROM public.orders
WHERE id = '1b6bbeeb-8c30-4acb-a299-78f99a281f60';

SELECT first_name, last_name, email FROM public.shipping_addresses
WHERE order_id = '1b6bbeeb-8c30-4acb-a299-78f99a281f60';

SELECT product_id, quantity, unit_cost FROM public.order_items
WHERE order_id = '1b6bbeeb-8c30-4acb-a299-78f99a281f60';
```

To list all orders with their fictional names, quantities, and unit costs instead, run the following at the same `orders=>` prompt:

```sql
SELECT
    o.id AS order_id,
    o.created_date,
    s.first_name,
    s.last_name,
    i.quantity,
    i.unit_cost
FROM public.orders AS o
LEFT JOIN public.shipping_addresses AS s ON s.order_id = o.id
LEFT JOIN public.order_items AS i ON i.order_id = o.id
ORDER BY o.created_date;
```

Each line represents an order item; an order with different items can appear more than once. In this run, the specific query returned the ALB test order with one item at unit cost `250`. The all-orders query showed three rows: the earlier port-forward test, the ALB test, and the separate John Doe browser test with quantity `8` at unit cost `240`.

| ALB test order | All dev orders |
| :---: | :---: |
| [![PostgreSQL details for the ALB test order](docs/screenshots/29a-alb-test-order.png)](docs/screenshots/29a-alb-test-order.png) | [![PostgreSQL list of the three dev orders](docs/screenshots/29b-all-dev-orders.png)](docs/screenshots/29b-all-dev-orders.png) |

If the output opens in a pager showing `(END)`, press `q` to return to the PostgreSQL prompt. Enter `\q` to leave PostgreSQL, then `exit` to leave the pod shell.

### 4.6 Promote the same release (Staging-QA & Prod)

#### Prepare staging data services

Staging uses the same five application image digests verified in dev, with separate staging credentials and data. Its catalog has a separate database and login on the existing non-production RDS server.

1. Sign in, preserve the EKS API's current allowed IP ranges, and review the Terraform plan for the staging secret entries and workload identities:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   aws sso login --profile loreon-pay
   ```

   After signing in successfully, create the plan:

   ```powershell
   $env:AWS_PROFILE = "loreon-pay"
   $allowedCidrs = (aws eks describe-cluster --name loreon-pay --region eu-west-1 --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json --no-cli-pager | Out-String).Trim()
   if ($LASTEXITCODE -eq 0 -and $allowedCidrs -and $allowedCidrs -ne "null") {
       $env:TF_VAR_api_public_access_cidrs = $allowedCidrs
       terraform plan "-out=staging-qa.tfplan"
   } else {
       Write-Host "Could not read the EKS allowed IPs. No plan was created."
   }
   ```

   In this run, the reviewed plan showed **24 to add, 0 to change, 0 to destroy**: six secret entries, six IAM roles, six IAM policies, and six Pod Identity associations. An earlier plan also proposed changing the dev RDS `require_secure_transport` representation from `1` to `ON`; the Terraform configuration was aligned with the existing enabled value and the plan was regenerated. Review your own plan before applying it.

   Apply the reviewed plan:

   ```shell
   terraform apply "staging-qa.tfplan"
   ```

   The apply completed with **24 added, 0 changed, 0 destroyed**. The secret entries are created here; their password values are initialized separately.

2. From the repository root, initialize the PostgreSQL, Redis, and RabbitMQ application passwords. Continue to the administrator setup only after this command succeeds:

   ```powershell
   cd "<repository-path>"
   python .\infra\staging-qa\kubernetes\data\initialize-data-secrets.py
   ```

   Initialize the RabbitMQ administrator password and its matching staging Kubernetes Secret:

   ```powershell
   python .\infra\staging-qa\kubernetes\data\initialize-rabbitmq-admin-secret.py
   ```

3. Create the staging PostgreSQL, Redis, and RabbitMQ resources:

   ```powershell
   kubectl apply -n staging-qa `
     -f infra/staging-qa/kubernetes/data/orders-db.yaml `
     -f infra/staging-qa/kubernetes/data/checkout-redis.yaml `
     -f infra/staging-qa/kubernetes/data/orders-rabbitmq.yaml
   ```

   The screenshot shows the four staging passwords initialized, the RabbitMQ administrator credentials ready, and the Kubernetes resources created. It also shows an earlier Kubernetes API timeout followed by a successful retry; the cause of the timeout was not established.

   [![Staging credentials initialized and data resources created](docs/screenshots/30a-staging-data-setup.png)](docs/screenshots/30a-staging-data-setup.png)

4. Check readiness and storage:

   ```shell
   kubectl get statefulsets,pods,pvc,rabbitmqclusters -n staging-qa -o wide
   ```

   In this run, PostgreSQL and Redis were `1/1` ready, RabbitMQ was `3/3` ready, all five pods were `Running` with no restarts, and all five 5 GiB claims were `Bound`. The RabbitMQ cluster reported `ALLREPLICASREADY=True` and `RECONCILESUCCESS=True`; its three broker pods were on three workers. This is a readiness check, not an individual functional test of each data service.

   [![Staging data pods ready and storage claims bound](docs/screenshots/30b-staging-data-ready.png)](docs/screenshots/30b-staging-data-ready.png)

#### Deploy and verify staging

1. Create the staging application service accounts and secret configurations. This also starts the RabbitMQ application-user setup Job:

   ```shell
   kubectl apply -k infra/staging-qa/kubernetes/apps
   kubectl wait --for=condition=complete job/orders-rabbitmq-user-setup -n staging-qa --timeout=60s
   ```

   In this run, the setup Job reported `condition met`.

2. Create the staging catalog ConfigMap using the endpoint and public RDS CA certificate already configured in dev. This does not copy database records or passwords:

   ```powershell
   kubectl get configmap catalog-rds-config -n dev -o json |
       Out-String |
       ConvertFrom-Json |
       ForEach-Object {
           $_.metadata = @{ name = "catalog-rds-config"; namespace = "staging-qa" }
           $_.data = @{ endpoint = $_.data.endpoint; "ca.pem" = $_.data.'ca.pem' }
           $_
       } |
       ConvertTo-Json -Depth 10 |
       kubectl apply -f -
   ```

   The screenshot shows the application access resources created, the RabbitMQ Job completed, and the staging catalog ConfigMap created.

   [![Staging application access and catalog ConfigMap created](docs/screenshots/31-staging-access-and-catalog-config.png)](docs/screenshots/31-staging-access-and-catalog-config.png)

3. Start the temporary catalog client, wait until it is ready, and configure the staging catalog database and login:

   ```shell
   kubectl apply -n staging-qa -f infra/staging-qa/kubernetes/data/catalog-rds-client.yaml
   kubectl wait --for=condition=Ready pod/catalog-rds-client -n staging-qa --timeout=60s
   ```

   ```powershell
   python .\infra\staging-qa\kubernetes\data\initialize-catalog.py
   ```

   The setup returned `Staging catalog database and login are ready.` The client mounts the staging ConfigMap's CA certificate to verify the RDS connection.

4. Remove the temporary client, deploy the staging workloads, and check the application pods:

   ```shell
   kubectl delete pod catalog-rds-client -n staging-qa
   kubectl apply -k infra/staging-qa/kubernetes/apps/workloads
   kubectl get deployments,pods -n staging-qa -l "app.kubernetes.io/part-of=loreon-pay" -o wide
   ```

   In this run, all five Deployments and pods were `1/1` ready with zero pod restarts. The output shows the same application image digests as dev and the worker node for each staging pod.

   [![Five staging application pods ready on the worker nodes](docs/screenshots/32-staging-application-ready.png)](docs/screenshots/32-staging-application-ready.png)

5. Open the staging UI through a local port-forward:

   ```shell
   kubectl port-forward -n staging-qa --address 127.0.0.1 service/ui 18081:8080
   ```

   Leave the terminal open, visit [http://127.0.0.1:18081](http://127.0.0.1:18081), and complete the merchant journey with fictional details. This address is local to the computer running the port-forward.

   In this run, the UI showed **Go-live requested** for synthetic order `d2c78227-560d-4a19-90a4-08ec4592924f`. The images show the staging checkout and confirmation. Select either image to view it at full size.

   | Business details (checkout) | Go-live request confirmation |
   | :---: | :---: |
   | [![Staging checkout with fictional business details](docs/screenshots/33a-staging-business-details.png)](docs/screenshots/33a-staging-business-details.png) | [![Staging go-live request confirmation](docs/screenshots/33b-staging-request-confirmation.png)](docs/screenshots/33b-staging-request-confirmation.png) |

   The confirmation is evidence of the staging application journey.

6. Confirm the staging order in PostgreSQL. Open a shell in the staging orders database pod:

   ```shell
   kubectl exec -it -n staging-qa orders-db-0 -c postgres -- sh
   ```

   At the pod's `#` prompt, connect using the mounted application password:

   ```shell
   PGPASSWORD="$(cat /mnt/orders-secrets/app-password)" psql -h 127.0.0.1 -U orders_user -d orders -w
   ```

   At the `orders=>` prompt, run the query used for the staging test order:

   ```sql
   SELECT
       o.id AS order_id,
       o.created_date,
       s.first_name,
       s.last_name,
       s.email,
       s.address1,
       s.city,
       i.quantity,
       i.unit_cost,
       i.total_cost
   FROM public.orders AS o
   LEFT JOIN public.shipping_addresses AS s ON s.order_id = o.id
   LEFT JOIN public.order_items AS i ON i.order_id = o.id
   WHERE o.id = 'd2c78227-560d-4a19-90a4-08ec4592924f'
   ORDER BY i.item_index;
   ```

   PostgreSQL returned the matching order and fictional business details with five item rows. The quantities add up to eight, and the item costs total 32,220. The UI confirmation total also included shipping and tax.

   [![PostgreSQL confirms the staging order and its five item rows](docs/screenshots/34-staging-order-record-verified.png)](docs/screenshots/34-staging-order-record-verified.png)

   Enter `\q` to leave PostgreSQL, then `exit` to leave the pod shell.

#### Prepare production infrastructure

The [production catalog configuration](infra/shared/terraform/catalog-production.tf) defines a separate Multi-AZ RDS for MariaDB instance. The production Terraform configuration also defines the secret entries and workload permissions used by the data services.

1. From the Terraform directory, create a plan using the Terraform variables configured in the earlier infrastructure steps:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   $env:AWS_PROFILE = "loreon-pay"
   terraform plan "-out=production.tfplan"
   ```

   Review the plan for the production database, its supporting resources, secret entries and workload permissions. Investigate any unrelated changes before applying the saved plan:

   ```powershell
   terraform apply "production.tfplan"
   ```

   In this deployment, Terraform successfully created the production database and AWS access resources. The plan name above is an example for a fresh build; results depend on the existing Terraform state.

2. Check the production catalog instance's status and configuration:

   ```powershell
   aws rds describe-db-instances --db-instance-identifier loreon-pay-production-catalog --region eu-west-1 --profile loreon-pay --query "DBInstances[0].{Status:DBInstanceStatus,Engine:Engine,MultiAZ:MultiAZ,Public:PubliclyAccessible,ParameterGroup:DBParameterGroups[0].ParameterApplyStatus}" --output table --no-cli-pager
   ```

   Confirm the production catalog is `available`, uses MariaDB with Multi-AZ enabled, is not publicly accessible, and has an `in-sync` parameter group.

3. Initialize the production data-service passwords:

   ```powershell
   python ..\..\production\kubernetes\data\initialize-data-secrets.py
   ```

   The output confirms initialization of the PostgreSQL administrator and application passwords, the Redis password, and the RabbitMQ application password.

   [![Production catalog status and data-service password initialization](docs/screenshots/35-production-catalog-available.png)](docs/screenshots/35-production-catalog-available.png)

4. Initialize the separate RabbitMQ administrator credentials:

   ```powershell
   python ..\..\production\kubernetes\data\initialize-rabbitmq-admin-secret.py
   ```

   The command returned `RabbitMQ administrator credentials ready.`

5. Deploy the production PostgreSQL, Redis, and RabbitMQ resources:

   ```powershell
   kubectl apply -n production `
     -f ..\..\production\kubernetes\data\orders-db.yaml `
     -f ..\..\production\kubernetes\data\checkout-redis.yaml `
     -f ..\..\production\kubernetes\data\orders-rabbitmq.yaml
   ```

   Kubernetes created the PostgreSQL and Redis resources and the RabbitMQ cluster resource.

   [![Production data-service resources created](docs/screenshots/36-production-data-resources-created.png)](docs/screenshots/36-production-data-resources-created.png)

6. Check the data-service pods and persistent storage:

   ```powershell
   kubectl get statefulsets,pods,pvc,rabbitmqclusters -n production -o wide
   ```

   PostgreSQL and Redis were `1/1` ready, RabbitMQ was `3/3` ready, and all five persistent volume claims were `Bound`. All five pods were running, with the three RabbitMQ brokers on different worker nodes.

   [![Production data-service pods ready and storage claims bound](docs/screenshots/37-production-data-ready.png)](docs/screenshots/37-production-data-ready.png)

#### Deploy and verify production

1. Create the production application service accounts and secret configurations. This also starts the RabbitMQ application-user setup Job:

   ```powershell
   kubectl apply -k ..\..\production\kubernetes\apps
   ```

   Kubernetes created the application service accounts, secret configurations, and the RabbitMQ setup Job.

2. Wait for the RabbitMQ application-user setup Job to finish:

   ```powershell
   kubectl wait --for=condition=complete job/orders-rabbitmq-user-setup -n production --timeout=180s
   ```

   The Job reported `condition met`.

3. Create the production catalog ConfigMap using the production RDS endpoint and the existing public RDS CA certificate:

   ```powershell
   kubectl get configmap catalog-rds-config -n dev -o "jsonpath={.data.ca\.pem}" |
       Set-Content -Path "$env:TEMP\loreon-production-rds-ca.pem" -Encoding ascii

   $catalogEndpoint = terraform output -raw catalog_production_endpoint

   kubectl create configmap catalog-rds-config -n production `
     --from-literal="endpoint=$catalogEndpoint" `
     --from-file="ca.pem=$env:TEMP\loreon-production-rds-ca.pem"
   ```

   Run the commands in order and stop if one reports an error. The public certificate is reused; the production endpoint is separate. No database records or passwords are copied.

   The command returned `configmap/catalog-rds-config created`.

4. Start the temporary catalog database client and wait for it to become ready:

   ```powershell
   kubectl apply -n production -f ..\..\production\kubernetes\data\catalog-rds-client.yaml
   kubectl wait --for=condition=Ready pod/catalog-rds-client -n production --timeout=120s
   ```

   The client pod was created and reported `condition met`.

5. Prepare the production catalog database and application login:

   ```powershell
   python ..\..\production\kubernetes\data\initialize-catalog.py
   ```

   The command returned `Production catalog database and login are ready.`

6. Remove the temporary client and deploy the application workloads:

   ```powershell
   kubectl delete pod catalog-rds-client -n production
   kubectl apply -k ..\..\production\kubernetes\apps\workloads
   ```

   Kubernetes created the five application Deployments and Services, along with their network policies.

7. Check the production application Deployments and pods:

   ```powershell
   kubectl get deployments,pods -n production -l "app.kubernetes.io/part-of=loreon-pay" -o wide
   ```

   All five Deployments and pods were `1/1` ready, with the pods running without restarts. The output shows the same application image digests used in staging.

   [![Production application pods ready with the promoted image digests](docs/screenshots/38-production-application-ready.png)](docs/screenshots/38-production-application-ready.png)

8. Open the production UI through a local port-forward:

   ```powershell
   kubectl port-forward -n production --address 127.0.0.1 service/ui 18082:8080
   ```

   Leave the terminal open, visit [http://127.0.0.1:18082](http://127.0.0.1:18082), and complete the merchant journey using fictional details.

   In this run, the production UI confirmed fictional order `20233faf-4ea5-4757-92d2-cd156e8e023c` for three products, with five units of each.

   | Homepage (UI) | Activation basket (carts) |
   | --- | --- |
   | [![Production homepage](docs/screenshots/39a-production-merchant-home.png)](docs/screenshots/39a-production-merchant-home.png) | [![Production activation basket](docs/screenshots/39b-production-activation-basket.png)](docs/screenshots/39b-production-activation-basket.png) |
   | **Business details (checkout)** | **Go-live request confirmation** |
   | [![Fictional production business details](docs/screenshots/39c-production-business-details.png)](docs/screenshots/39c-production-business-details.png) | [![Production go-live request confirmation](docs/screenshots/39d-production-request-confirmation.png)](docs/screenshots/39d-production-request-confirmation.png) |

9. Check the production order in PostgreSQL. From a separate terminal, open a shell in the database pod:

   ```powershell
   kubectl exec -it -n production orders-db-0 -c postgres -- sh
   ```

   At the pod's `#` prompt, connect using the mounted application password:

   ```shell
   PGPASSWORD="$(cat /mnt/orders-secrets/app-password)" psql -h 127.0.0.1 -U orders_user -d orders -w
   ```

   At the `orders=>` prompt, run:

   ```sql
   SELECT o.id AS order_id, o.created_date, s.first_name, s.last_name,
          s.email, s.address1, s.city, i.quantity, i.unit_cost, i.total_cost
   FROM public.orders AS o
   LEFT JOIN public.shipping_addresses AS s ON s.order_id = o.id
   LEFT JOIN public.order_items AS i ON i.order_id = o.id
   WHERE o.id = '20233faf-4ea5-4757-92d2-cd156e8e023c'
   ORDER BY i.item_index;
   ```

   PostgreSQL returned the matching fictional order and three item rows, each with quantity `5`. The item costs total `79,250`, matching the UI subtotal.

   | Production request confirmation | PostgreSQL order record |
   | --- | --- |
   | [![Production go-live request confirmation](docs/screenshots/39d-production-request-confirmation.png)](docs/screenshots/39d-production-request-confirmation.png) | [![Production order verified in PostgreSQL](docs/screenshots/40-production-order-record-verified.png)](docs/screenshots/40-production-order-record-verified.png) |

   If the result is in the pager, press `q`, then enter `\q` at the PostgreSQL prompt and `exit` at the pod shell.

### 4.7 Record the outcome

| Item | Recorded outcome |
| --- | --- |
| Application source | `1bcff60e4e1d592f7cb7bec5354b9ac52784ccb3` |
| Images | The five [Docker Hub image digests](#42-build-and-publish-the-application-images) were reused in dev, staging-qa, and production. |
| Deployment configuration | The [dev](infra/dev/kubernetes/apps/workloads/kustomization.yaml), [staging-qa](infra/staging-qa/kubernetes/apps/workloads/kustomization.yaml), and [production](infra/production/kubernetes/apps/workloads/kustomization.yaml) overlays provide the environment-specific settings. |
| Verification | All five applications were ready in each environment. Fictional merchant requests were confirmed in the UI and their order records checked in PostgreSQL. |
| Demonstration address | The dev UI was verified through the temporary HTTP load balancer address `http://k8s-dev-loreonpa-28240f0826-894897661.eu-west-1.elb.amazonaws.com`. Staging and production were accessed locally through port-forwards. |
| Limitations | The public demo uses HTTP and fictional data. Production PostgreSQL and Redis each use one replica; failover and recovery have not been verified. |

</details>

## Phase 5: Scaling and monitoring

<details>
<summary>View Phase 5 steps</summary>

### 5.1 Set the application baseline

Metrics Server provides the current CPU and memory readings used by Kubernetes autoscalers. Check node usage:

```powershell
kubectl top nodes
```

The three worker nodes reported CPU usage of `2–3%` and memory usage of `15–21%`. These readings are a snapshot of current usage.

Check CPU and memory usage for pods across the namespaces:

```powershell
kubectl top pods -A
```

The output shows CPU and memory usage for application, data-service, and platform pods across the namespaces. For example, the UI pods used `362Mi` in dev, `332Mi` in staging, and `327Mi` in production at this moment. These readings are a snapshot, not a load test.

| Dev and platform pods | Production and staging pods |
| --- | --- |
| [![Pod metrics for dev and platform services](docs/screenshots/41a-pod-metrics-dev-system.png)](docs/screenshots/41a-pod-metrics-dev-system.png) | [![Pod metrics for production and staging](docs/screenshots/41b-pod-metrics-staging-production.png)](docs/screenshots/41b-pod-metrics-staging-production.png) |

Check the resource allocation on a worker node. Replace `<node-name>` with a name from `kubectl top nodes`:

```powershell
kubectl describe node <node-name>
```

The `Allocated resources` section shows the CPU and memory requests and limits assigned to the node's pods.

The baseline managed node groups are configured for one `m6i.xlarge` worker per Availability Zone. Each instance type has 4 vCPUs and 16 GiB of memory before system reservations. In these samples, the scheduled pod requests were:

| Worker | CPU requests | CPU room by requests | Memory requests | Memory room by requests |
| --- | --- | --- | --- | --- |
| Availability Zone `eu-west-1a` | `3324m` (`84%`) | `596m` (about `15.2%`) | `9576Mi` (`65%`) | About `5135Mi` (`34.9%`) |
| Availability Zone `eu-west-1b` | `3168m` (`80%`) | `752m` (about `19.2%`) | `9236Mi` (`62%`) | About `5475Mi` (`37.2%`) |
| Availability Zone `eu-west-1c` | `3500m` (`89%`) | `420m` (about `10.7%`) | `9852Mi` (`66%`) | About `4859Mi` (`33.0%`) |

The request percentages are as displayed by `kubectl describe node`; the remaining values are calculated from those requests and the allocatable values checked below. They describe scheduling room based on requests, not unused physical CPU or RAM. The earlier `kubectl top nodes` reading showed current usage. These values are snapshots taken at different times and can change as pods move.

The detailed outputs for the workers in Zones `b` and `c` each show three RabbitMQ pods, one per environment. Together those three pods request `1500m` of CPU and `6Gi` of memory per node.

The CPU limits total is the sum of the CPU limits that are configured. Containers without a CPU limit do not contribute to that total; it is not a CPU cap for the whole node.

| Worker in Zone `a` | Worker in Zone `b` | Worker in Zone `c` |
| --- | --- | --- |
| [![Zone a worker-node allocation](docs/screenshots/42-worker-node-allocated-resources.png)](docs/screenshots/42-worker-node-allocated-resources.png) | [![Zone b worker-node allocation](docs/screenshots/43-worker-az-b-allocated-resources.png)](docs/screenshots/43-worker-az-b-allocated-resources.png) | [![Zone c worker-node allocation](docs/screenshots/44-worker-az-c-allocated-resources.png)](docs/screenshots/44-worker-az-c-allocated-resources.png) |

Check whether application autoscalers and Karpenter NodePools already exist:

```powershell
kubectl get hpa -A
kubectl get nodepools
```

No HPAs were listed. The `loreon-pay` Karpenter NodePool reported `READY=True` and `NODES=0`; the three baseline workers are managed separately.

To determine the exact allocatable CPU and memory for each worker, run:

```powershell
kubectl get nodes -o "custom-columns=NODE:.metadata.name,CPU:.status.allocatable.cpu,MEMORY:.status.allocatable.memory"
```

Each node reported `3920m` of allocatable CPU and approximately `14711Mi` of allocatable memory. For example, the Zone `a` worker reported `15064060Ki`; dividing by `1024` gives approximately `14711Mi`. Subtracting its earlier requests gives `3920m - 3324m = 596m` CPU and approximately `14711Mi - 9576Mi = 5135Mi` memory available by requests.

### 5.2 Configure application autoscaling in production

For this demonstration, configure autoscaling in production only. The [HPA configuration](infra/production/kubernetes/apps/workloads/horizontal-pod-autoscalers.yaml) sets one to three replicas and a `70%` target for average CPU usage relative to the pods' requests.

> [!NOTE]
> For high availability, increase the minimum replica count and configure placement across Availability Zones.

From `infra/shared/terraform`, apply the production workload overlay and check the HPAs:

```powershell
kubectl apply -k ..\..\production\kubernetes\apps\workloads
kubectl get hpa -n production
kubectl get deployments -n production
```

Confirm that all five HPAs are listed and the application Deployments are ready. The CPU readings may take a moment to appear. Test scale-out under load in the load-test step.

| HPAs created | HPAs reporting |
| --- | --- |
| ![Production HPAs created with initial metrics pending](docs/screenshots/45-production-hpas-created.png) | ![Production HPAs reporting CPU and Deployments ready](docs/screenshots/46-production-hpas-reporting.png) |

### 5.3 Prefer replica placement across Availability Zones

The production workload overlay asks Kubernetes to prefer spreading each application's replicas across Availability Zones. It keeps the one-replica minimum.

```powershell
kubectl apply -k ..\..\production\kubernetes\apps\workloads
kubectl get deployments -n production
```

Applying this change rolls out replacement application pods. Confirm that all five Deployments return to ready before continuing.

In this run, all five Deployments reported `1/1` ready and up to date.

### 5.4 Prepare Prometheus and Grafana

Add the Prometheus Community Helm repository:

```powershell
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update prometheus-community
```

Install the monitoring stack using the [Helm values](infra/shared/kubernetes/platform/monitoring/values.yaml):

```powershell
helm install monitoring prometheus-community/kube-prometheus-stack --version 93.3.1 --namespace monitoring --create-namespace -f ..\kubernetes\platform\monitoring\values.yaml
```

![Prometheus and Grafana Helm release deployed](docs/screenshots/47-monitoring-helm-installed.png)

Check the monitoring pods and storage:

```powershell
kubectl get pods -n monitoring -o wide
kubectl get pvc -n monitoring
```

![Monitoring pods ready and storage bound](docs/screenshots/48-monitoring-pods-storage-ready.png)

The screenshot shows the original 5 GiB Prometheus claim; the values now create a 25 GiB claim for the 30-day monitoring window.

### 5.5 Open Grafana

Copy the Grafana administrator password to the clipboard:

```powershell
$grafanaPasswordBase64 = kubectl get secret monitoring-grafana -n monitoring -o jsonpath="{.data.admin-password}"
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($grafanaPasswordBase64)) | Set-Clipboard
```

Start a port-forward and keep the terminal open:

```powershell
kubectl port-forward -n monitoring svc/monitoring-grafana 3000:80
```

Open `http://127.0.0.1:3000`, sign in as `admin`, and paste the password. Keep the password out of screenshots and shared output. Stop the port-forward with `Ctrl+C` when finished.

![Grafana home after signing in](docs/screenshots/49-grafana-home.png)

In Grafana, select **Dashboards** in the left sidebar, search for **Kubernetes / Compute Resources / Cluster**, and select it. If the sidebar is hidden, select **☰** first.

![Grafana cluster CPU and memory dashboard](docs/screenshots/50-grafana-cluster-dashboard.png)

### 5.6 Connect production application metrics

The production overlay includes three ServiceMonitors for the five applications and an ingress policy for Prometheus.

> [!NOTE]
> The catalog request counter is excluded for now because its labels contain full URLs and query strings.

```powershell
kubectl apply -n production -f ..\..\production\kubernetes\apps\workloads\application-metrics.yaml
kubectl get servicemonitors -n production
```

Confirm that the three ServiceMonitors are listed. In a separate terminal, open the Prometheus targets page:

```powershell
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9090:9090
```

Visit `http://127.0.0.1:9090/targets`, search for `loreon-pay`, and expand the matching groups. Check that the UI, carts, orders, catalog, and checkout targets report **UP**.

![Production application metrics targets up](docs/screenshots/51-production-application-targets-up.png)

### 5.7 Check the orders counter

In Prometheus, select **Query**, paste the following expression into the query box, and select **Execute**:

```promql
watch_orders_total{namespace="production",service="orders"}
```

The counter resets when the orders pod restarts, so it is not a historical count of every order in PostgreSQL.

In another terminal, forward the production UI:

```powershell
kubectl port-forward -n production svc/ui 18082:8080
```

At `http://127.0.0.1:18082`, submit a fictional go-live request. Wait about 30 seconds, return to Prometheus, and select **Execute** on the same query. The row with `productId="*"` is the order-count series.

In this run, the order counter increased from `0` to `1`.

| Before the request | After the request |
| --- | --- |
| ![Production orders counter before the test](docs/screenshots/52-production-orders-counter-before.png) | ![Production orders counter after the test](docs/screenshots/53-production-orders-counter-after.png) |

### 5.8 Connect RabbitMQ metrics

Apply the ServiceMonitor for RabbitMQ broker and queue metrics:

```powershell
kubectl apply -n production -f ..\..\production\kubernetes\apps\workloads\rabbitmq-metrics.yaml
```

In Prometheus, select **Status → Target health**, search for `loreon-pay-rabbitmq`, and expand both groups. Check that all three broker targets are **UP** in each group.

![Production RabbitMQ metrics targets up](docs/screenshots/54-rabbitmq-metrics-targets-up.png)

To see the total messages in each queue, select **Query** in Prometheus, paste the following expression into the query box, and select **Execute**:

```promql
rabbitmq_detailed_queue_messages{namespace="production",service="rabbitmq"}
```

![Production RabbitMQ queue depth](docs/screenshots/55-rabbitmq-queue-depth.png)

To check waiting messages, replace the expression in the Prometheus **Query** box with the following and select **Execute**:

```promql
rabbitmq_detailed_queue_messages_ready{namespace="production",service="rabbitmq",queue="orders-orders-queue"}
```

To check connected consumers alongside it, select **Add query**, paste the following expression into the new query box, and select its **Execute** button:

```promql
rabbitmq_detailed_queue_consumers{namespace="production",service="rabbitmq",queue="orders-orders-queue"}
```

In this run, two messages were ready for delivery and the queue had no active consumers.

![Production RabbitMQ waiting messages and consumers](docs/screenshots/56-rabbitmq-ready-and-consumers.png)

### 5.9 Check UI request metrics

In Prometheus, select **Query**, replace the expression in a query box with the following, and select **Execute** to inspect the production UI request counter:

```promql
http_server_requests_seconds_count{namespace="production",service="ui"}
```

To see requests per second by response status, excluding the actuator endpoints, replace the expression in a Prometheus **Query** box with the following and select **Execute**:

```promql
sum by (status) (rate(http_server_requests_seconds_count{namespace="production",service="ui",uri!~"/actuator.*"}[5m]))
```

The rate was `0` for statuses `200`, `303`, and `404` when checked. Browse the production UI, wait for the next scrape, then return to Prometheus and select **Execute** on the same query.

![Production UI request rate after browsing](docs/screenshots/57-production-ui-request-rate.png)

To check the average UI response time in milliseconds, replace the expression in a Prometheus **Query** box with the following and select **Execute**:

```promql
1000 * sum(rate(http_server_requests_seconds_sum{namespace="production",service="ui",uri!~"/actuator.*"}[5m]))
/
sum(rate(http_server_requests_seconds_count{namespace="production",service="ui",uri!~"/actuator.*"}[5m]))
```

If there are no matching requests in the five-minute window, the result can be `NaN`.

### 5.10 Load the production Grafana dashboard

Apply the dashboard ConfigMap:

```powershell
kubectl apply -k ..\kubernetes\platform\monitoring\dashboards
```

In Grafana, select **Dashboards** in the left sidebar, search for **Loreon Pay - Production**, and select it. If the sidebar is hidden, select **☰** first. Review the UI traffic, error and response-time panels, pod readiness, worker resources, and RabbitMQ queue panels.

| Application and queue metrics | Worker metrics |
| :---: | :---: |
| [![Production dashboard application and queue metrics](docs/screenshots/58-grafana-production-application.png)](docs/screenshots/58-grafana-production-application.png) | [![Production dashboard worker metrics](docs/screenshots/59-grafana-production-workers.png)](docs/screenshots/59-grafana-production-workers.png) |

If the average response-time panel shows **No data**, browse the production UI at `http://127.0.0.1:18082`, wait 30–60 seconds, and select **Refresh** on the Grafana dashboard.

![Production dashboard after test traffic](docs/screenshots/60-grafana-production-after-traffic.png)

### 5.11 Define service levels and the error-budget policy

Record the project decisions in a service-levels document:

| Item | Project decision |
| --- | --- |
| SLI | Percentage of eligible activation requests where the merchant receives confirmation and the order is saved. |
| Counting | Count each valid submission and retry separately; exclude invalid forms; count service-caused errors and timeouts as failures. |
| SLO | At least `99.9%` successful eligible requests over a rolling 30 days. |
| Error budget | `0.1%` of eligible requests; for 10,000 requests, that is 10 failures. |
| Policy | When the budget is exhausted, pause non-essential feature releases and prioritise reliability. Fixes, rollbacks, and urgent security changes may continue. |

The existing metrics do not measure the complete activation outcome. Define the remaining measurements before implementing SLO dashboards or alerts. The SLA example is illustrative and is not a signed agreement.

### 5.12 Prepare Prometheus retention for the 30-day window

> [!NOTE]
> Prometheus is configured to retain metrics for up to **32 days**. It has a **20 GiB retention size limit** and uses a **25 GiB gp3 EBS volume**. If the size limit is reached, older metrics can be removed sooner.
>
> At the AWS Ireland gp3 list price when last checked, the 25 GiB volume was estimated to cost **$2.20 per month**—**$1.76 per month more** than the original 5 GiB volume. This estimate covers the Prometheus storage volume only. Charges depend on how long the volume is provisioned; pricing, credits, discounts and taxes may affect the amount.

For a new installation, Helm creates the 25 GiB claim. If the existing installation still has its original 5 GiB claim, expand it using the following steps from `infra/shared/terraform`. The larger EBS volume incurs additional storage charges.

1. Pause the Prometheus operator's reconciliation and request the larger claim:

   ```powershell
   kubectl patch prometheus monitoring-kube-prometheus-prometheus -n monitoring --type=merge --patch-file ..\kubernetes\platform\monitoring\resize\prometheus-pause.yaml
   ```

   ```powershell
   kubectl patch pvc prometheus-monitoring-kube-prometheus-prometheus-db-prometheus-monitoring-kube-prometheus-prometheus-0 -n monitoring --type=merge --patch-file ..\kubernetes\platform\monitoring\resize\claim.yaml
   ```

2. Check the claim and wait until its capacity shows `25Gi`:

   ```powershell
   kubectl get pvc -n monitoring
   ```

3. Recreate the StatefulSet while keeping its pod and volume, then resume reconciliation:

   ```powershell
   kubectl delete statefulset prometheus-monitoring-kube-prometheus-prometheus -n monitoring --cascade=orphan
   ```

   ```powershell
   kubectl patch prometheus monitoring-kube-prometheus-prometheus -n monitoring --type=merge --patch-file ..\kubernetes\platform\monitoring\resize\prometheus-resume.yaml
   ```

4. Apply the retention settings and update the Helm release:

   ```powershell
   kubectl patch prometheus monitoring-kube-prometheus-prometheus -n monitoring --type=merge --patch-file ..\kubernetes\platform\monitoring\resize\prometheus-retention.yaml
   ```

   ```powershell
   helm upgrade monitoring prometheus-community/kube-prometheus-stack --version 93.3.1 --namespace monitoring -f ..\kubernetes\platform\monitoring\values.yaml
   ```

   > [!NOTE]
   > When Slack alerts are configured, include `-f ..\kubernetes\platform\monitoring\alerts-values.yaml` alongside the main values file when upgrading monitoring to retain the alert settings.

5. Check that the monitoring pods are ready, the Prometheus claim shows `25Gi`, and the Prometheus resource has `retention: 32d` and `retentionSize: 20GiB`:

   ```powershell
   kubectl get pods,pvc -n monitoring
   kubectl get prometheus monitoring-kube-prometheus-prometheus -n monitoring -o yaml
   ```

The configuration allows time for a 30-day window to accumulate; it does not create historical data or measure the full activation SLI by itself.

Helm and the live Prometheus configuration both use `32d`, a `20GiB` retention size limit, and a `25Gi` storage claim.

### 5.13 Connect monitoring alerts to Slack

The [alert configuration](infra/shared/kubernetes/platform/monitoring/alerts-values.yaml) routes production application and data-service alerts, and shared-cluster capacity alerts, to `#loreon-pay-monitoring`.

1. **Create the Slack channel.**

   - Open the Slack workspace that will receive monitoring alerts.
   - Select the **+** in the sidebar, then select **Channel**.
   - Enter `loreon-pay-monitoring`, choose the channel's visibility, and select **Create**.
   - Add the people responsible for monitoring, or select **Skip for Now** if no one needs to be added.

2. **Create the Slack app.**

   - Open [Slack app management](https://api.slack.com/apps) and select **Create New App**.
   - Select **Pick features**, then **Continue**.
   - Enter `Loreon Pay Monitoring` as the app name, select the workspace, and select **Continue**.
   - On **What it can do in Slack?**, leave bot and user scopes empty and select **Continue**.
   - On **What it can respond to in Slack?**, leave events empty and select **Continue**.
   - On **Review your app**, select **Create**. If Slack warns that the app has no scopes, select **Create Anyway**.

3. **Create an incoming webhook.**

   - In the app settings, select **Incoming Webhooks** in the left sidebar.
   - Turn **Activate Incoming Webhooks** on, then select **Add New Webhook to Workspace**.
   - Select the workspace and **#loreon-pay-monitoring**, then select **Allow**.
   - Under **Webhook URLs for Your Workspace**, confirm the channel appears and select **Copy** beside its webhook URL.

   The webhook URL is a credential. Keep it out of the repository, messages, and screenshots.

4. **Store the webhook in Kubernetes.** From `infra/shared/terraform`, open a temporary file:

   ```powershell
   notepad "$env:TEMP\loreon-pay-slack-webhook.txt"
   ```

   If prompted, create the file. Paste the webhook URL as the only text, without quotation marks or extra lines, then save and close Notepad. Create the Kubernetes Secret:

   ```powershell
   kubectl create secret generic loreon-pay-slack-webhook -n monitoring --from-file=webhook-url="$env:TEMP\loreon-pay-slack-webhook.txt"
   ```

   After the Secret is created, delete the temporary file and check the Secret has `DATA` set to `1`:

   ```powershell
   Remove-Item -LiteralPath "$env:TEMP\loreon-pay-slack-webhook.txt"
   kubectl get secret loreon-pay-slack-webhook -n monitoring
   ```

5. **Apply the alert configuration.** Apply the main monitoring settings and alert settings together:

   ```powershell
   helm upgrade monitoring prometheus-community/kube-prometheus-stack --version 93.3.1 --namespace monitoring -f ..\kubernetes\platform\monitoring\values.yaml -f ..\kubernetes\platform\monitoring\alerts-values.yaml
   ```

6. **Verify the connection.** Check the monitoring pods and the pod-failure rule resource:

   ```powershell
   kubectl get pods -n monitoring
   kubectl get prometheusrule monitoring-kube-prometheus-loreon-pod-failures -n monitoring
   ```

   Open **#loreon-pay-monitoring** in Slack to see notifications for alerts that are firing. The following example shows the shared-cluster CPU and memory request-capacity warnings:

   ![CPU and memory capacity alerts delivered to Slack](docs/screenshots/61-monitoring-slack-capacity-alerts.png)

### 5.14 Test the pod-failure alert

The [test pod](infra/tests/k8s/monitoring-alert-test.yaml) exits with an error to trigger the production failed-pod alert.

1. From `infra/shared/terraform`, create the test pod and check its status:

   ```powershell
   kubectl apply -f ..\..\tests\k8s\monitoring-alert-test.yaml
   kubectl get pod monitoring-alert-test -n production
   ```

   The expected pod status is `Error`.

2. In Slack, open **#loreon-pay-monitoring** and check for a `LoreonPodFailed` notification naming `monitoring-alert-test`. Leave the pod in place for at least five minutes and check for a reminder.

   The first image shows the initial test. The second shows the alert and reminder after reducing the notification check interval to 15 seconds.

   | Initial test | After interval adjustment |
   | --- | --- |
   | ![Failed-pod alert and initial reminder delivered to Slack](docs/screenshots/62-slack-pod-alert-initial-repeat.png) | ![Failed-pod alert and reminder after adjusting the interval](docs/screenshots/63-slack-pod-alert-adjusted-repeat.png) |

3. After checking the notifications, delete the test pod:

   ```powershell
   kubectl delete pod monitoring-alert-test -n production
   ```

   Check Slack for the resolved notification.

### 5.15 Exercise UI autoscaling with bounded traffic

The [load generator](infra/tests/python/hpa_ui_load_test.py) sends synthetic `GET /` requests without placing orders. Its `ramp-50` profile runs for three minutes, targeting 10 requests per second for 30 seconds, 25 for 30 seconds, and up to 50 for the remainder. It stops on a failed request or sustained responses over 2.5 seconds. Results are saved locally in `.local-notes/`.

> [!NOTE]
> This test adds traffic to production and may cause Karpenter to provision billable workers. Agree the test window and potential cost before running it. The port-forward selects one UI pod; this is an HPA exercise, not a load-balanced capacity test.

1. In PowerShell, from the repository root, record the starting HPA, Deployment, and Karpenter state:

   ```powershell
   kubectl get hpa ui -n production
   kubectl get deployment ui -n production
   kubectl get nodeclaims
   ```

2. In the same window, start the UI port-forward and leave it running:

   ```powershell
   kubectl port-forward -n production svc/ui 18083:8080
   ```

3. Open a second PowerShell window, change to the repository root, and run the test:

   ```powershell
   python infra/tests/python/hpa_ui_load_test.py --profile ramp-50
   ```

   The script reports the completed request rate and stops automatically if its safety conditions are reached. Press `Ctrl+C` to stop it manually.

4. In a third PowerShell window, watch the HPA. Press `Ctrl+C` to stop the watch, then check the UI pods and any Karpenter nodes:

   ```powershell
   kubectl get hpa ui -n production --watch
   kubectl get pods -n production -l app.kubernetes.io/name=ui -o wide
   kubectl get nodeclaims
   ```

5. After the load ends, continue watching until the HPA scales down or record why it does not. Stop the port-forward with `Ctrl+C` in its window.

   In the recorded run, 4,735 requests completed successfully; the highest measured 15-second completion rate was 33.3 requests per second. The HPA scaled from one ready UI pod to two, then returned to one after the load stopped. No Karpenter NodeClaim was created. The target of 50 requests per second and a load-balanced capacity limit were not demonstrated. Synthetic requests appear in the production UI metrics and are not automatically separated by user agent; use the locally saved test results to identify the test window when interpreting the graphs.

   ![Production UI HPA scaling from one replica to two and back to one](docs/screenshots/65-production-ui-hpa-scaling.png)

### 5.16 Verify development UI pod recovery

This test deletes the development UI's only pod and temporarily interrupts the development UI while Kubernetes replaces it. Confirm the test window before proceeding.

1. In PowerShell, check the Deployment and confirm that exactly one development UI pod is ready:

   ```powershell
   kubectl get deployment ui -n dev
   kubectl get pods -n dev -l app.kubernetes.io/name=ui -o wide
   ```

2. Record the pod name and the time, then delete that pod:

   ```powershell
   $devUiPod = kubectl get pods -n dev -l app.kubernetes.io/name=ui -o jsonpath="{.items[0].metadata.name}"
   kubectl delete pod $devUiPod -n dev --wait=false
   ```

3. Watch for a replacement pod with a different name to become `1/1` ready. Press `Ctrl+C` to stop watching, then confirm the Deployment is available:

   ```powershell
   kubectl get pods -n dev -l app.kubernetes.io/name=ui -w
   kubectl get deployment ui -n dev
   ```

4. Start `kubectl port-forward -n dev svc/ui 18084:8080`, open `http://127.0.0.1:18084/` in a browser, and confirm that the home page loads. Press `Ctrl+C` in the port-forward window when finished.

   In the recorded run, the replacement pod's Ready condition was recorded about 14.4 seconds after the deletion request, and the home page subsequently returned HTTP 200. The test did not measure the exact duration of user-visible unavailability.

### 5.17 Assess Availability Zone and data-service recovery

In PowerShell, inspect worker zones, production placement, and storage claims:

```powershell
kubectl get nodes -L topology.kubernetes.io/zone
kubectl get pods -n production -o wide
kubectl get pvc -n production
```

For the PostgreSQL and Redis claims, find their persistent volumes and inspect **Node Affinity** for the EBS volume's zone:

```powershell
$ordersVolume = kubectl get pvc data-orders-db-0 -n production -o jsonpath="{.spec.volumeName}"
$redisVolume = kubectl get pvc data-checkout-redis-0 -n production -o jsonpath="{.spec.volumeName}"
kubectl describe pv $ordersVolume
kubectl describe pv $redisVolume
```

Inspect the order queue and catalog database configuration:

```powershell
kubectl exec -n production rabbitmq-server-0 -- rabbitmqctl list_queues name type messages_ready consumers
kubectl exec -n production rabbitmq-server-0 -- rabbitmq-queues quorum_status orders-orders-queue
aws rds describe-db-instances --db-instance-identifier loreon-pay-production-catalog --region eu-west-1 --profile loreon-pay --query 'DBInstances[0].{Status:DBInstanceStatus,MultiAZ:MultiAZ,PrimaryZone:AvailabilityZone,SecondaryZone:SecondaryAvailabilityZone}' --output table --no-cli-pager
```

The recorded inspection found one production PostgreSQL replica on an EBS volume in `eu-west-1b` and one Redis replica on an EBS volume in `eu-west-1a`. An EBS volume can attach only to a worker in its own zone. RabbitMQ had three quorum members across three zones, while the order queue had three ready messages and no active consumers. RDS MariaDB reported Multi-AZ enabled. No zone outage, RabbitMQ or RDS failover, or backup restore was tested; do not treat configured replicas or retained volumes as proof of recovery.

</details>

## Phase 6: Jenkins pipeline

<details>
<summary>View Phase 6 steps</summary>

### 6.1 Set up the Jenkins controller

The Jenkins controller runs on the private EC2 host provisioned earlier. AWS Systems Manager port forwarding makes its interface available on the local computer without giving the host a public IP.

1. In the EC2 console, select `loreon-pay-jenkins`, then choose **Connect → Session Manager → Connect**.
2. On the host, update Amazon Linux and install Docker:

   ```bash
   sudo dnf update -y
   sudo dnf install -y docker
   sudo systemctl enable --now docker
   sudo docker version
   sudo systemctl is-active docker
   ```

3. Create a Docker volume and start the controller:

   ```bash
   sudo docker volume create jenkins_home
   sudo docker run -d \
     --name jenkins \
     --restart unless-stopped \
     -p 127.0.0.1:8080:8080 \
     -v jenkins_home:/var/jenkins_home \
     jenkins/jenkins:lts-jdk21
   sudo docker ps
   ```

   The volume resides on the host's root disk; it is not a backup.

4. Install the AWS Session Manager plugin on the Windows computer. In a separate PowerShell terminal, start the tunnel:

   ```powershell
   cd "<repository-path>\infra\shared\terraform"
   aws sso login --profile loreon-pay
   $jenkinsId = terraform output -raw jenkins_instance_id
   aws ssm start-session `
     --target $jenkinsId `
     --document-name AWS-StartPortForwardingSession `
     --parameters "portNumber=8080,localPortNumber=18085" `
     --region eu-west-1 `
     --profile loreon-pay
   ```

5. Leave the tunnel running while using Jenkins and open `http://127.0.0.1:18085`. In the EC2 terminal, retrieve the initial password:

   ![Jenkins unlock screen](docs/screenshots/08-jenkins-unlock-screen.png)

   ```bash
   sudo docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
   ```

   Enter it directly into Jenkins. Install the suggested plugins, create an administrator account, and complete the setup wizard. Keep passwords and tokens out of screenshots and source control.

   ![Jenkins controller dashboard](docs/screenshots/06-jenkins-controller-dashboard.png)

### 6.2 Configure the Jenkins build agent

1. In Jenkins, select **Set up an agent → New Node**. Create a permanent agent named `build-agent` with one executor, remote root `/home/jenkins/agent`, and label `docker-builder`. Choose **Launch agent by connecting it to the controller** and **Keep this agent online as much as possible**.
2. On the EC2 host, create the agent image:

   ```bash
   mkdir -p ~/jenkins-agent
   cd ~/jenkins-agent
   cat > Dockerfile.agent <<'EOF'
   FROM jenkins/inbound-agent:jdk21
   USER root
   COPY --from=docker:cli /usr/local/bin/docker /usr/local/bin/docker
   COPY --from=docker:cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins
   USER jenkins
   EOF
   sudo docker build -t loreon-jenkins-agent:1.0 -f Dockerfile.agent .
   ```

3. Create a Docker network and attach the controller:

   ```bash
   sudo docker network create jenkins-network
   sudo docker network connect jenkins-network jenkins
   ```

4. Open the `build-agent` node page in Jenkins and obtain its agent secret (copy the first secret (UNIX). In the EC2 session, enter a root shell with the command below and paste the secret only when prompted:

   ```bash
   sudo bash
   read -rs -p "Jenkins agent secret: " JENKINS_AGENT_SECRET
   echo
   ```
P.S - When pasting the secret, it won't appear and that's fine.

5. Start the agent using WebSocket and the host Docker socket:

   ```bash
   docker run -d \
     --name jenkins-agent \
     --restart unless-stopped \
     --network jenkins-network \
     --group-add "$(stat -c '%g' /var/run/docker.sock)" \
     -v /var/run/docker.sock:/var/run/docker.sock \
     -e JENKINS_URL=http://jenkins:8080 \
     -e JENKINS_AGENT_NAME=build-agent \
     -e JENKINS_WEB_SOCKET=true \
     -e JENKINS_AGENT_WORKDIR=/home/jenkins/agent \
     -e JENKINS_SECRET="$JENKINS_AGENT_SECRET" \
     loreon-jenkins-agent:1.0
   unset JENKINS_AGENT_SECRET
   exit
   ```

The secret remains visible to Docker administrators through container configuration. Access to the Docker socket also grants substantial control over the host; run trusted build code only.

6. Check that both containers are running, then verify the agent can reach the Docker server:

   ```bash
   sudo docker ps
   sudo docker exec jenkins-agent docker version
   ```

7. Open **Jenkins → Nodes → build-agent** and confirm the agent is connected and has the `docker-builder` label. The agent reports its architecture, disk space, and response time when connected.

   ![Jenkins build agent online](docs/screenshots/09-jenkins-agent-online.png)

   ![Jenkins build agent connected with the docker-builder label](docs/screenshots/66-jenkins-build-agent-connected.png)

If the tunnel closes, reopen it using the command in step 4 of **Set up the Jenkins controller**. The connected agent can receive work from the controller. Verify that it can build an image as part of the pipeline checks. Press `Ctrl+C` in the port-forwarding terminal when Jenkins access is no longer needed.

### 6.3 Prepare read-only GitHub access

Jenkins uses a fine-grained GitHub personal access token to check out a private `loreon-pay-infrastructure` repository. The token grants read-only access to the selected repository; it does not grant permission to change code or manage webhooks.

1. On GitHub, select your profile picture, then **Settings → Developer settings → Personal access tokens → Fine-grained tokens**.
2. Select **Generate new token** and enter a name such as `loreon-pay-jenkins`. Choose an expiration and select the GitHub account or organization that owns your repository as the resource owner.
3. Under **Repository access**, select **Only select repositories** and choose your copy of the repository, such as `loreon-pay-infrastructure`.
4. Under **Permissions**, select the **Repositories** tab and click **+ Add permissions**. Find and select **Contents**, then set its access to **Read-only**. Leave other permissions at their defaults; GitHub includes **Metadata: Read-only** as required.

   ![GitHub token configured with read-only repository contents and metadata permissions](docs/screenshots/67-github-token-read-only-permissions.png)
5. Select **Generate token** and copy it. Treat the token as a password; do not place it in Git, terminal output, build logs, screenshots, or shared messages.
6. In Jenkins, go to **Manage Jenkins → Credentials → System → Global credentials (unrestricted) → Add Credentials**.

   ![Jenkins add credentials dialog with username and password option](docs/screenshots/68-jenkins-credential-type-selection.png)
7. Select **Username with password**, then select **Next**. Enter the GitHub username for the account that created the token, paste the token into the password field, set the ID to `github-loreon-pay-read`, and select **Create** or **Save**.

   ![Jenkins GitHub credential form with a masked password before saving](docs/screenshots/69-jenkins-github-credential-form.png)
8. Confirm the credential ID appears in the Jenkins credentials list. Use this credential for private repository checkout. Replace it before it expires; once a repository is public, an HTTPS checkout can normally read it without a token.

Global credentials can be used by jobs across Jenkins. Restrict who can configure jobs and select a more narrowly scoped credential store if the Jenkins setup requires it.

### 6.4 Prepare Docker Hub credentials

Jenkins uses a Docker Hub personal access token to publish the application images. Before creating another credential, check whether a suitable one already exists.

1. In Jenkins, open **Manage Jenkins → Credentials → System → Global credentials (unrestricted)**. Look at the credential IDs and descriptions for an existing Docker Hub credential.
2. If an entry exists, check its intended account, permissions, and expiration before reusing it.
3. To create a separate token for Jenkins, sign in to Docker Hub as `[Your User Name]`. Select the profile picture → **Account settings → Personal access tokens → Generate new token**.
4. Enter `loreon-pay-jenkins` as the token description and choose an expiration. Under repository permissions, select **Repo Read & Write**. Leave delete permission and Cloud Sandboxes access disabled.
5. Generate and copy the token. Docker displays its value only once; keep it out of Git, screenshots, shared messages, and build logs.
6. In Jenkins, open **Manage Jenkins → Credentials → System → Global credentials (unrestricted) → Add Credentials**. Select **Username with password**, then **Next**.
7. Enter your Docker Hub username—the account used to create the token—and paste the Docker Hub token in the password field. Set the ID to `docker-hub-loreon-pay` and leave the scope as **Global**. If your username is not sensitive, you may leave **Treat username as secret** unchecked. Add an optional description, then select **Create** or **Save**.
8. Confirm the credential ID appears in Jenkins. Use it for image publishing and replace the token before it expires.

   ![GitHub and Docker Hub credentials listed in Jenkins](docs/screenshots/70-jenkins-github-docker-credentials.png)

A personal token with repository read-and-write access can push to any repository your Docker Hub account manages; it is not limited to the five Loreon Pay repositories. Use a separate account with access limited to those repositories if narrower separation is required.

### 6.5 Install the Webhook Relay plugin and create the Jenkins credentials

Webhook Relay forwards GitHub webhook notifications to the private Jenkins controller through an outbound connection.

1. In Jenkins, select **Manage Jenkins → Plugins → Available plugins**.
2. Search for **Webhook Relay** and select its checkbox.

   ![Webhook Relay plugin selected in the Jenkins available plugins list](docs/screenshots/72-jenkins-webhook-relay-install.png)

3. Select **Install**.
4. Open [Webhook Relay](https://my.webhookrelay.com/) and sign in or create an account. In the dashboard, select **Access Tokens → Create Standalone Token**.
5. Enter `loreon-pay-jenkins` for the name. Select **Member** for the role and **All APIs** for API access. Set **Bucket subscriptions** to `loreon-pay-jenkins` and **Tunnel subscriptions** to `!none`.

   ![Webhook Relay standalone token settings for the Jenkins bucket](docs/screenshots/73-relay-standalone-token.png)

> [!NOTE]
> The **Member** role can create, update, and delete ordinary resources in the Webhook Relay account. The bucket subscription restricts the event stream the token can receive; it does not restrict the token's API access to that bucket. The [free plan](https://webhookrelay.com/pricing/) lists 150 webhooks per month; check the current quota before relying on it.
>
6. Select **Create token**. Copy the generated API key and secret securely; the secret is shown once. Keep both out of Git, build logs, screenshots, and shared messages.
7. In Jenkins, open **Manage Jenkins → System**. Under **Webhook Relay**, select **Connect to Webhook Relay and forward webhooks to Jenkins**. Enter the new API key and secret, set **Bucket name** to `loreon-pay-jenkins`, and select **GitHub (github-webhook/)** for **SCM Webhook Preset**.
8. Select **Test Connection** and confirm **Authenticated successfully**. The connection status can show **Disconnected** before the settings are applied.

   ![Webhook Relay credentials authenticated before the Jenkins settings are applied](docs/screenshots/74-jenkins-relay-credentials-test.png)

9. Select **Apply** to save the settings. Refresh the Jenkins page and confirm **Connection Status** shows **Subscribed** to `loreon-pay-jenkins`.

   ![Jenkins subscribed to the Loreon Pay Webhook Relay bucket](docs/screenshots/75-jenkins-relay-subscribed.png)

10. Scroll down and select **Get Webhook URL** and copy the bucket's input address. Keep the address private for the GitHub webhook configuration.

11. In Webhook Relay, select **Functions → Create Function**. Choose **JavaScript → Scratch** and create a function named `loreon-pay-github-signature`.

    ![Creating a JavaScript function from scratch in Webhook Relay](docs/screenshots/76-relay-javascript-function.png)

12. Replace the function's example code with the following, then select **Save**:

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

    ![Saved GitHub signature verification function](docs/screenshots/77-relay-signature-function.png)

13. Generate a separate random webhook secret and copy it without printing it:

    ```powershell
    $loreonWebhookBytes = New-Object byte[] 32
    $loreonWebhookRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $loreonWebhookRng.GetBytes($loreonWebhookBytes)
    }
    finally {
        $loreonWebhookRng.Dispose()
    }
    $loreonWebhookSecret = [Convert]::ToBase64String($loreonWebhookBytes)
    Set-Clipboard -Value $loreonWebhookSecret
    ```

    In the function, open **Config variables**, enter `WEBHOOK_SECRET` as the key, paste the secret generated above as the value, and select **Set variable**. Keep the PowerShell window open so the same secret is available for GitHub or store is somewhere to use later for GitHub.

14. In [Webhook Relay](https://my.webhookrelay.com/buckets), open **Buckets → loreon-pay-jenkins → Routing**. Under **Inputs**, select `loreon-pay-github-signature` in the **Function** field for the **Default public endpoint**.

    ![GitHub signature function attached to the Relay input](docs/screenshots/78-relay-input-function.png)

15. Test that the input rejects an unsigned request. Copy the default public endpoint using its copy icon, then run:

    ```powershell
    $loreonCopiedText = Get-Clipboard -Raw
    $loreonRelayUri = $null
    $loreonValidUrl = $false

    if (-not [string]::IsNullOrWhiteSpace($loreonCopiedText)) {
        $loreonCandidate = $loreonCopiedText.Trim()
        if ($loreonCandidate -notmatch '^[a-zA-Z][a-zA-Z0-9+.-]*://') {
            $loreonCandidate = "https://$loreonCandidate"
        }
        $loreonValidUrl = [Uri]::TryCreate(
            $loreonCandidate, [UriKind]::Absolute, [ref]$loreonRelayUri
        )
    }

    if ($loreonValidUrl) {
        $loreonValidUrl = $loreonRelayUri.Scheme -eq "https" -and (
            $loreonRelayUri.Host -eq "webhookrelay.com" -or
            $loreonRelayUri.Host.EndsWith(".webhookrelay.com")
        )
    }

    if (-not $loreonValidUrl) {
        "The clipboard does not contain a recognized Webhook Relay address."
    }
    else {
        try {
            $loreonTestResponse = Invoke-WebRequest -Uri $loreonRelayUri.AbsoluteUri `
                -Method Post -ContentType "application/json" `
                -Body '{"test":"unsigned"}' -UseBasicParsing -ErrorAction Stop
            "HTTP $([int]$loreonTestResponse.StatusCode)"
        }
        catch {
            if ($_.Exception.Response) {
                "HTTP $([int]$_.Exception.Response.StatusCode)"
            }
            else {
                "Request failed before an HTTP response was received."
            }
        }
    }
    ```

> [!TIP]
> You may need to first copy and paste the command in your terminal (don't press ENTER yet), before copying the default public endpoint URL so it's the last thing copied to your clipboard.

    **Once that's done, run the command and confirm that the unsigned request returns `HTTP 401`.**

17. In the GitHub repository, select **Settings → Webhooks → Add webhook**. Complete the form as follows:

    | Field | What to enter or select |
    | --- | --- |
    | **Payload URL** | The URL for your Webhook Relay bucket's **Default public endpoint**, under **Buckets → loreon-pay-jenkins → Routing → Inputs** from step 14. For example, it has a format like `https://<your-endpoint>.hooks.webhookrelay.com`; use your own endpoint's complete URL. |
    | **Content type** | Select `application/json`. |
    | **Secret** | The random webhook secret generated in step 13 and saved as `WEBHOOK_SECRET` in the function's **Config variables**. Paste the secret value, not the variable name. |
    | **SSL verification** | Select **Enable SSL verification**. |
    | **Which events would you like to trigger this webhook?** | Select **Just the push event**. |
    | **Active** | Leave **Active** checked. |

    Copy the same secret again without printing it:

    ```powershell
    Set-Clipboard -Value $loreonWebhookSecret
    ```

    Paste it into **Secret**, then select **Add webhook**.

    ![GitHub webhook configuration form](docs/screenshots/80-github-webhook-configuration.png)

18. Open the webhook's **Recent Deliveries** and confirm the GitHub `ping` receives `200`. In the Relay bucket logs, confirm the unsigned POST is **rejected** with `401` and the signed POST is **sent** with `200`.

    ![Relay log showing the accepted and rejected webhook requests](docs/screenshots/79-relay-webhook-results.png)

    The ping verifies delivery to the webhook endpoint. A controlled GitHub push tests the pipeline trigger once the Jenkins job is configured.

### 6.6 Configure a Jenkins job for each application

Create a separate Pipeline job for the UI, catalog, carts, checkout, and orders applications. Each job reads its service's `Jenkinsfile` from the repository (`src` directory) and uses path filters so Jenkins can evaluate changes for that service. The existing GitHub webhook and Webhook Relay connection are shared by the jobs.

1. On the Jenkins dashboard, select **New Item**. Enter the UI job name, select **Pipeline**, and click **OK**. Repeat for the other four applications using the names and descriptions below.

   | Application | Job name | Description |
   | --- | --- | --- |
   | UI | `loreon-pay-UI` | Builds, tests, scans, and publishes the Loreon Pay UI Docker image. |
   | Catalog | `loreon-pay-catalog` | Builds, tests, scans, and publishes the Loreon Pay catalog Docker image. |
   | Carts | `loreon-pay-carts` | Builds, tests, scans, and publishes the Loreon Pay carts Docker image. |
   | Checkout | `loreon-pay-checkout` | Builds, tests, scans, and publishes the Loreon Pay checkout Docker image. |
   | Orders | `loreon-pay-orders` | Builds, tests, scans, and publishes the Loreon Pay orders Docker image. |

2. In each job's **General** section, leave **Enabled** on and enter the matching description. Leave the other General options unchecked. The Jenkinsfile configures build retention and prevents concurrent runs of the same job once the pipeline runs.

   ![General settings and description for the Jenkins UI job](docs/screenshots/81-jenkins-ui-job-general.png)

3. Under **Triggers**, select **GitHub hook trigger for GITScm polling**. Leave the other trigger options unchecked.

   ![GitHub hook trigger selected and Pipeline script from SCM chosen for the UI job](docs/screenshots/82-jenkins-ui-job-trigger.png)

4. Under **Pipeline**, set **Definition** to **Pipeline script from SCM**, then complete the Git settings:

   | Field | What to enter or select |
   | --- | --- |
   | **SCM** | Select **Git**. |
   | **Repository URL** | Enter the HTTPS clone URL of your own repository, for example `https://github.com/<your-github-username>/loreon-pay-infrastructure.git`. |
   | **Credentials** | Select the read-only GitHub credential created in step 6.3, with ID `github-loreon-pay-read`. |
   | **Branch Specifier** | Enter `*/single-EKS-cluster`, or the branch containing your pipeline files. |
   | **Repository browser** | Leave **(Auto)** selected. |

   ![Git repository and read-only credential selected for the Jenkins UI job](docs/screenshots/83-jenkins-ui-job-repository.png)

5. Under **Additional Behaviours**, select **Add → Polling ignores commits in certain paths**. For each job, enter the two corresponding patterns below in **Included Regions**, with one pattern per line. Leave **Excluded Regions** empty. These patterns include the service source and Jenkinsfile, as well as the service's Kubernetes base manifest. The carts source directory is named `cart`, while its manifest is named `carts.yaml`.

   | Job | Included Regions, one per line |
   | --- | --- |
   | `loreon-pay-UI` | `src/ui/.*`<br>`infra/shared/kubernetes/apps/deployments/ui[.]yaml` |
   | `loreon-pay-catalog` | `src/catalog/.*`<br>`infra/shared/kubernetes/apps/deployments/catalog[.]yaml` |
   | `loreon-pay-carts` | `src/cart/.*`<br>`infra/shared/kubernetes/apps/deployments/carts[.]yaml` |
   | `loreon-pay-checkout` | `src/checkout/.*`<br>`infra/shared/kubernetes/apps/deployments/checkout[.]yaml` |
   | `loreon-pay-orders` | `src/orders/.*`<br>`infra/shared/kubernetes/apps/deployments/orders[.]yaml` |

   These filters cover each service's source and base manifest. A change only to the shared scan helper or an environment overlay may not trigger a job; extend the filters or start the affected jobs explicitly when those files change.

   ![UI branch and included paths configured in the Jenkins Git settings](docs/screenshots/84-jenkins-ui-job-filters.png)

6. Set **Script Path** to the corresponding file below and leave **Lightweight checkout** unchecked:

   | Job | Script Path |
   | --- | --- |
   | `loreon-pay-UI` | `src/ui/Jenkinsfile` |
   | `loreon-pay-catalog` | `src/catalog/Jenkinsfile` |
   | `loreon-pay-carts` | `src/cart/Jenkinsfile` |
   | `loreon-pay-checkout` | `src/checkout/Jenkinsfile` |
   | `loreon-pay-orders` | `src/orders/Jenkinsfile` |

   ![UI Jenkinsfile path and lightweight checkout setting](docs/screenshots/85-jenkins-ui-job-script.png)

7. Select **Save** for each job. Confirm that the configured Git branch contains the Jenkinsfiles, then use a controlled change in an included path to check the trigger and filters.

### 6.7 Upgrade the Jenkins build agent to version 2.1

Version 2.0 adds the security scanners to the build agent. Version 2.1 adds `kubectl`, including the Kustomize functionality used to render Kubernetes configuration before scanning it.

| Agent image | Contents added in this step |
| --- | --- |
| `loreon-jenkins-agent:1.0` | The existing Jenkins inbound agent, Git, Docker CLI and Buildx. |
| `loreon-jenkins-agent:2.0` | The 1.0 tools plus TruffleHog, Gitleaks, Hadolint, Trivy, Semgrep, Checkov and KubeLinter. |
| `loreon-jenkins-agent:2.1` | The 2.0 tools plus `kubectl` and its built-in Kustomize command. |

> [!TIP]
> To go directly from agent 1.0 to 2.1, use the combined Dockerfile below and switch containers once. The screenshots show the 2.0-to-2.1 upgrade sequence and the corresponding tool checks.

<details>
<summary>Recorded upgrade: agent 2.0, then agent 2.1</summary>

The 2.0 image was built from 1.0 and checked in a temporary container. The output shows the installed tools and versions:

![Agent image 2.0 built and scanner versions checked](docs/screenshots/86-jenkins-agent-2-build-and-tools.png)

The 1.0 container was retained when 2.0 was started with the same connection and mounts. The checks show the tools and Docker connection:

| Switch to agent 2.0 | Agent 2.0 verification |
| :---: | :---: |
| [![Switching from agent 1.0 to 2.0](docs/screenshots/87-jenkins-agent-2-switch.png)](docs/screenshots/87-jenkins-agent-2-switch.png) | [![Agent 2.0 running with its scanners and Docker access](docs/screenshots/88-jenkins-agent-2-verification.png)](docs/screenshots/88-jenkins-agent-2-verification.png) |

The 2.1 image adds `kubectl kustomize` to 2.0. The output shows the client and Kustomize versions:

![Agent 2.1 built from 2.0 and kubectl checked](docs/screenshots/89-jenkins-agent-21-build-and-kubectl.png)

The 2.0 container was retained when 2.1 was started. The checks show Docker access and the connected Jenkins agent:

| Switch to agent 2.1 | Agent 2.1 verification |
| :---: | :---: |
| [![Switching from agent 2.0 to 2.1](docs/screenshots/90-jenkins-agent-21-switch.png)](docs/screenshots/90-jenkins-agent-21-switch.png) | [![Running agent 2.1 with kubectl, Kustomize and Docker verified](docs/screenshots/91-jenkins-agent-21-verification.png)](docs/screenshots/91-jenkins-agent-21-verification.png) |

</details>

1. In Jenkins, check **Build Executor Status** on the dashboard. Wait until `build-agent` shows `0/1` before replacing its container. On the Jenkins EC2 host, open **Session Manager**, then inspect the current agent:

   ```bash
   cd ~/jenkins-agent
   uname -m
   sudo docker ps -a --filter name=jenkins-agent \
     --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
   ```

   The direct recipe below is for the `x86_64` host used in this project and starts from the `loreon-jenkins-agent:1.0` image created in step 6.2. If 2.1 is already running and verified, do not repeat the switch. The replacement commands below assume the current container is 1.0 and that `jenkins-agent-v1` does not already exist; inspect any existing container before proceeding.

2. Create the combined 2.1 Dockerfile. If `Dockerfile.agent-2.1-direct` already exists, inspect it before replacing it.

   ```bash
   cat > Dockerfile.agent-2.1-direct <<'EOF'
   FROM loreon-jenkins-agent:1.0

   USER root

   # Download tools and create isolated Python environments for the scanners.
   RUN apt-get update \
       && apt-get install -y --no-install-recommends \
          ca-certificates curl tar gzip python3 python3-pip python3-venv \
       && rm -rf /var/lib/apt/lists/*

   # Check each standalone scanner against its pinned release checksum.
   RUN set -eux; \
       fetch_checked() { \
         curl -fsSL --retry 3 "$1" -o "$2"; \
         printf '%s  %s\n' "$3" "$2" | sha256sum -c -; \
       }; \
       fetch_checked \
         https://github.com/trufflesecurity/trufflehog/releases/download/v3.100.1/trufflehog_3.100.1_linux_amd64.tar.gz \
         /tmp/trufflehog.tar.gz \
         b2460688116f29ce33f1afe16d14fef3fa3db928e74ba55a6c9fed392c60ad69; \
       tar -xzf /tmp/trufflehog.tar.gz -C /usr/local/bin trufflehog; \
       fetch_checked \
         https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
         /tmp/gitleaks.tar.gz \
         551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb; \
       tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks; \
       fetch_checked \
         https://github.com/hadolint/hadolint/releases/download/v2.15.1/hadolint-linux-x86_64 \
         /tmp/hadolint \
         c7187db94eeeeca956519a6af171adc31453941a1e777961f6e680f697c8c507; \
       install -m 0755 /tmp/hadolint /usr/local/bin/hadolint; \
       fetch_checked \
         https://github.com/aquasecurity/trivy/releases/download/v0.76.2/trivy_0.76.2_Linux-64bit.tar.gz \
         /tmp/trivy.tar.gz \
         bc0fc726e017b8927a62b2d3531d7a84ee01769daf5c99ed866dced54089fdbf; \
       tar -xzf /tmp/trivy.tar.gz -C /usr/local/bin trivy; \
       fetch_checked \
         https://github.com/stackrox/kube-linter/releases/download/v0.8.3/kube-linter-linux \
         /tmp/kube-linter \
         618d299a3e2839c8ca9d86fce0db617be0fba41f0fecbbbfb7fbf1c04299fae1; \
       install -m 0755 /tmp/kube-linter /usr/local/bin/kube-linter; \
       chmod 0755 /usr/local/bin/trufflehog /usr/local/bin/gitleaks /usr/local/bin/trivy; \
       rm -f /tmp/trufflehog.tar.gz /tmp/gitleaks.tar.gz /tmp/hadolint \
         /tmp/trivy.tar.gz /tmp/kube-linter

   RUN python3 -m venv /opt/semgrep \
       && /opt/semgrep/bin/pip install --no-cache-dir semgrep==1.187.0 \
       && ln -s /opt/semgrep/bin/semgrep /usr/local/bin/semgrep \
       && python3 -m venv /opt/checkov \
       && /opt/checkov/bin/pip install --no-cache-dir checkov==3.4.11 \
       && ln -s /opt/checkov/bin/checkov /usr/local/bin/checkov

   # kubectl includes the Kustomize command used to render the manifests.
   RUN set -eu; \
       cd /tmp; \
       curl -fsSLo kubectl \
         https://dl.k8s.io/release/v1.35.6/bin/linux/amd64/kubectl; \
       curl -fsSLo kubectl.sha256 \
         https://dl.k8s.io/release/v1.35.6/bin/linux/amd64/kubectl.sha256; \
       printf '%s  kubectl\n' "$(cat kubectl.sha256)" | sha256sum -c -; \
       install -m 0755 kubectl /usr/local/bin/kubectl; \
       rm -f kubectl kubectl.sha256

   USER jenkins
   EOF
   ```

   The pinned SHA-256 values for the standalone tools come from their release assets: [TruffleHog](https://github.com/trufflesecurity/trufflehog/releases/expanded_assets/v3.100.1), [Gitleaks](https://github.com/gitleaks/gitleaks/releases/expanded_assets/v8.30.1), [Hadolint](https://github.com/hadolint/hadolint/releases/expanded_assets/v2.15.1), [Trivy](https://github.com/aquasecurity/trivy/releases/expanded_assets/v0.76.2), and [KubeLinter](https://github.com/stackrox/kube-linter/releases/expanded_assets/v0.8.3).

3. Build 2.1 while the existing agent keeps running. If an image tagged `loreon-jenkins-agent:2.1` already exists, inspect it before reusing or replacing that tag.

   ```bash
   sudo docker build -t loreon-jenkins-agent:2.1 \
     -f Dockerfile.agent-2.1-direct .
   ```

4. Check the image in a temporary container before switching agents. This command displays tool versions; it does not start a Jenkins job.

   ```bash
   sudo docker run --rm --entrypoint sh loreon-jenkins-agent:2.1 -c '
   set -e
   git --version
   docker --version
   docker buildx version
   trufflehog --no-update --version
   gitleaks version
   hadolint --version
   trivy --version
   semgrep --version
   checkov --version
   kube-linter version
   kubectl version --client
   /opt/checkov/bin/python -c "import yaml; print(\"PyYAML ready\")"
   '
   ```

   Confirm that all commands complete. The recorded 2.1 run showed `kubectl v1.35.6` and `Kustomize v5.7.1`. The screenshots above show the 2.0-to-2.1 path.

5. Load the current agent's connection secret into a root shell without displaying it:

   ```bash
   sudo bash
   set +x
   JENKINS_SECRET="$(docker inspect \
     --format '{{range .Config.Env}}{{println .}}{{end}}' jenkins-agent \
     | sed -n 's/^JENKINS_SECRET=//p')"
   if [ -n "$JENKINS_SECRET" ]; then
     export JENKINS_SECRET
     echo "Agent secret loaded successfully."
   else
     echo "Agent secret was not found. Stop here."
   fi
   ```

   Continue only after **Agent secret loaded successfully**. The secret is held in this shell and is not printed. Keep it out of screenshots and chat.

6. In the **same root shell**, retain the old container and start 2.1 with its network, mounts and connection settings:

   ```bash
   docker stop jenkins-agent &&
   docker rename jenkins-agent jenkins-agent-v1 &&
   docker run -d \
     --name jenkins-agent \
     --restart unless-stopped \
     --network jenkins-network \
     --group-add "$(stat -c '%g' /var/run/docker.sock)" \
     --volumes-from jenkins-agent-v1 \
     -e JENKINS_URL=http://jenkins:8080 \
     -e JENKINS_AGENT_NAME=build-agent \
     -e JENKINS_WEB_SOCKET=true \
     -e JENKINS_AGENT_WORKDIR=/home/jenkins/agent \
     -e JENKINS_SECRET \
     loreon-jenkins-agent:2.1
   ```

   If a command fails, stop and investigate before continuing. The agent may briefly appear offline while the container is replaced. The previous container remains stopped as `jenkins-agent-v1`; the screenshots show the 2.0 container retained as `jenkins-agent-v2`.

7. After the new container ID appears, remove the temporary secret from the shell and leave the root shell:

   ```bash
   unset JENKINS_SECRET
   exit
   ```

   This clears the shell variable; the new container retains the connection secret in its Docker configuration.

8. Verify the running container and its connection:

   ```bash
   sudo docker ps --filter name=jenkins-agent \
     --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
   sudo docker exec jenkins-agent kubectl version --client
   sudo docker exec jenkins-agent docker version \
     --format 'Docker server: {{.Server.Version}}'
   ```

   Confirm the running image is `loreon-jenkins-agent:2.1`, the tool versions appear, and Docker reports a server version. Then open **Manage Jenkins → Nodes → build-agent** and confirm **Agent is connected**.

Before applying an application overlay, ensure its image digests identify the intended published images and match the pod configuration.

### 6.8 Verify the five application pipelines

Each application has its own Jenkins job and image. The build #5 examples below show an earlier publication-only run. The current Jenkinsfiles also deploy to `dev`; complete the Jenkins-to-EKS access setup in steps 6.9–6.10 before triggering those pipelines, then verify the deployment in step 6.13.

1. Confirm that all five jobs are enabled, the `build-agent` is connected, and the configured Git branch contains the respective Jenkinsfiles. A commit that changes all five Jenkinsfiles can trigger all five jobs through the configured GitHub webhook. A job can also be started individually using **Build Now**.

2. On the Jenkins dashboard, check the **Build Queue** and each job's latest build. The agent has one executor, so the other builds may wait while one job runs.

   The recorded dashboard shows build #5 for all five jobs with an unstable result.

   ![Jenkins dashboard showing the five application pipeline results](docs/screenshots/92-jenkins-five-pipeline-results.png)

3. Open each build and inspect its **Stage View** and **Console Output**. Confirm that checkout, agent checks, secret scanning, source and manifest checks, the selected application tests, image build, image scan, and **Publish and record release** have run. The **Deploy and verify** stage was disabled in the build #5 examples; it is enabled in the current Jenkinsfiles.

   The recorded build #5 views show a yellow image-scan stage, a completed publication stage, and links for both archived artifacts.

   <details>
   <summary>View each application's build and artifacts</summary>

   **UI**

   ![UI build stages and archived artifacts](docs/screenshots/93-jenkins-ui-build-result.png)

   **Catalog**

   ![Catalog build stages and archived artifacts](docs/screenshots/94-jenkins-catalog-build-result.png)

   **Carts**

   ![Carts build stages and archived artifacts](docs/screenshots/95-jenkins-carts-build-result.png)

   **Checkout**

   ![Checkout build stages and archived artifacts](docs/screenshots/96-jenkins-checkout-build-result.png)

   **Orders**

   ![Orders build stages and archived artifacts](docs/screenshots/97-jenkins-orders-build-result.png)

   </details>

4. Check the image-scan result. A completed Trivy scan with HIGH or CRITICAL findings marks the build **UNSTABLE** and allows the publication stage to continue for the demonstration. An unstable build is not a clean security result: the findings still require review. The pipeline is configured to stop if the scan or report processing fails.

5. On each build page, find the archived artifacts. Open `trivy-image-report.json` for the scan findings and `release-images.txt` for the source commit and published image digest. Keep the reports needed for handover before the corresponding Jenkins builds expire under the configured retention policy.

6. In Docker Hub, open each application's repository and verify that the expected commit-tagged image was published. Use the release record's image digest for deployment; the text file itself does not cause Kubernetes to pull or deploy an image.

   The recorded repository list shows all five repositories and their recent pushes. Open a repository's tags to check a specific image; the overview does not show the tag or digest.

   ![Docker Hub showing the five application repositories](docs/screenshots/98-docker-hub-application-repositories.png)

7. Retain the build views, console output, scan reports, release records, and Docker Hub evidence for the five services. In the recorded build #5, commit `d359601b3f5b` reached image publication for all five applications, with each build marked unstable because of vulnerability findings. No Kubernetes deployment was performed by these pipelines.

### 6.9 Prepare Jenkins access to the dev cluster

The Jenkins host and the EKS cluster are in the same VPC. The agent needs the AWS CLI to identify itself to EKS, network access to the private Kubernetes API, and permissions to update the five Deployments in `dev`.

1. On the **Jenkins EC2 host**, open Session Manager and build agent image 2.2. It adds the AWS CLI to the existing 2.1 image. If the Dockerfile or image tag already exists, inspect it before replacing it.

   ```bash
   cd ~/jenkins-agent
   cat > Dockerfile.agent-2.2 <<'EOF'
   FROM public.ecr.aws/aws-cli/aws-cli:2.42.4 AS aws-cli
   FROM loreon-jenkins-agent:2.1

   USER root
   COPY --from=aws-cli /usr/local/aws-cli/ /usr/local/aws-cli/
   RUN ln -s /usr/local/aws-cli/v2/current/bin/aws /usr/local/bin/aws
   USER jenkins
   EOF

   sudo docker build -t loreon-jenkins-agent:2.2 -f Dockerfile.agent-2.2 .
   ```

   ![Building the Jenkins 2.2 agent image](docs/screenshots/99-jenkins-agent-22-build.png)

2. Check the tools in a temporary container. This does not replace the running agent.

   ```bash
   sudo docker run --rm --entrypoint sh loreon-jenkins-agent:2.2 -c '
     set -e
     aws --version
     kubectl version --client
     for tool in git docker trufflehog gitleaks hadolint trivy semgrep checkov kube-linter; do
       command -v "$tool"
     done
   '
   ```

   The recorded check showed AWS CLI `2.42.4`, kubectl `v1.35.6`, Kustomize `v5.7.1`, and the existing scanners.

   ![AWS, Kubernetes and scanner tools in agent image 2.2](docs/screenshots/100-jenkins-agent-22-tools.png)

3. Configure Jenkins access to EKS using the [Jenkins Terraform configuration](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/infra/shared/terraform/jenkins.tf). It allows Jenkins to describe the cluster, reach the private Kubernetes API on TCP 443, and authenticate as a member of `loreon-pay-jenkins-dev`. Use the Terraform state created when provisioning the cluster and create one plan for these changes:

   ```powershell
   Set-Location "<repository-path>\infra\shared\terraform"
   aws sso login --profile loreon-pay
   if ($LASTEXITCODE -ne 0) { throw "AWS sign-in failed. Stop here." }
   $env:AWS_PROFILE = "loreon-pay"
   aws sts get-caller-identity --query Account --output text
   ```

   Confirm that the account is yours. Preserve the cluster's current public API access list while planning:

   ```powershell
   $cidrs = (aws eks describe-cluster --name loreon-pay --region eu-west-1 --query "cluster.resourcesVpcConfig.publicAccessCidrs" --output json | Out-String).Trim()
   if ($LASTEXITCODE -ne 0 -or !$cidrs -or $cidrs -eq "null") { throw "Could not read the current API access list. Stop here." }
   $env:TF_VAR_api_public_access_cidrs = $cidrs
   terraform validate
   if ($LASTEXITCODE -ne 0) { throw "Terraform validation failed. Stop here." }
   terraform plan "-out=jenkins-eks-access.tfplan"
   if ($LASTEXITCODE -ne 0) { throw "Terraform plan failed. Stop here." }
   ```

   Review the entire plan and stop if it includes unrelated changes. For a setup without these permissions, expect the three resources described above; an existing setup may already contain them. Apply only the reviewed plan:

   ```powershell
   terraform apply "jenkins-eks-access.tfplan"
   ```

4. Check that the Kubernetes context points to the same cluster shown by AWS:

   ```powershell
   aws eks describe-cluster --name loreon-pay --region eu-west-1 --query cluster.endpoint --output text
   kubectl cluster-info
   ```

   Confirm the endpoints match. Then check the [dev Role and RoleBinding](https://github.com/heyohjayy/loreon-pay-infrastructure/blob/single-EKS-cluster/infra/dev/kubernetes/jenkins/deployment-access.yaml):

   ```powershell
   kubectl apply --dry-run=server -n dev -f "<repository-path>\infra\dev\kubernetes\jenkins\deployment-access.yaml"
   ```

   If the dry run succeeds, apply the permissions:

   ```powershell
   kubectl apply -n dev -f "<repository-path>\infra\dev\kubernetes\jenkins\deployment-access.yaml"
   ```

   The Role allows the Jenkins group to read, watch and patch the five named dev Deployments and list dev ReplicaSets for rollback. The RoleBinding connects that Role to the EKS access-entry group.

5. Back in **Session Manager on the Jenkins host**, verify connectivity and permissions using the 2.2 image:

   ```bash
   sudo docker run --rm --network jenkins-network --entrypoint sh loreon-jenkins-agent:2.2 -c '
     set -eu
     export KUBECONFIG=/tmp/loreon-kubeconfig
     aws eks update-kubeconfig --region eu-west-1 --name loreon-pay --kubeconfig "$KUBECONFIG"
     for service in ui catalog carts checkout orders; do
       for action in get list watch patch; do
         printf "dev/%s %s: " "$service" "$action"
         kubectl --request-timeout=20s auth can-i "$action" "deployment/$service" -n dev || true
       done
     done
     printf "List ReplicaSets in dev: "
     kubectl --request-timeout=20s auth can-i list replicasets -n dev || true
     printf "Update UI in staging-qa: "
     kubectl --request-timeout=20s auth can-i patch deployment/ui -n staging-qa || true
     printf "Update UI in production: "
     kubectl --request-timeout=20s auth can-i patch deployment/ui -n production || true
   '
   ```

   Expect `yes` for the dev checks and `no` for the two UI update checks outside dev. Investigate any error or different result. The recorded check returned the expected results; it did not deploy an application.

   ![Jenkins agent can access the five dev Deployments but not update UI in staging or production](docs/screenshots/101-jenkins-dev-eks-access.png)

Rendered manifest previews for all five services in dev, staging-QA and production also passed Checkov and KubeLinter. These checks scanned temporary files; they did not apply network policies.

### 6.10 Switch the build agent to version 2.2

1. Confirm that `build-agent` is idle in Jenkins and the build queue is empty. In Session Manager on the Jenkins host, check the containers:

   ```bash
   sudo docker ps -a --filter name=jenkins-agent \
     --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
   ```

   Confirm `jenkins-agent` is running version 2.1 and `jenkins-agent-v21` is available as a backup name.

2. Open a root shell and load the agent connection secret without displaying it:

   ```bash
   sudo bash
   set +x
   JENKINS_SECRET="$(docker inspect \
     --format '{{range .Config.Env}}{{println .}}{{end}}' jenkins-agent \
     | sed -n 's/^JENKINS_SECRET=//p')"
   if [ -n "$JENKINS_SECRET" ]; then
     export JENKINS_SECRET
     echo "Agent secret loaded successfully."
   else
     echo "Agent secret was not found. Stop here."
   fi
   ```

   Continue only when the secret is loaded successfully. Do not put the secret in screenshots or logs.

3. In the same root shell, retain the 2.1 container and start 2.2 with the existing workspace and Docker socket:

   ```bash
   docker stop jenkins-agent &&
   docker rename jenkins-agent jenkins-agent-v21 &&
   docker run -d \
     --name jenkins-agent \
     --restart unless-stopped \
     --network jenkins-network \
     --group-add "$(stat -c '%g' /var/run/docker.sock)" \
     --volumes-from jenkins-agent-v21 \
     -e JENKINS_URL=http://jenkins:8080 \
     -e JENKINS_AGENT_NAME=build-agent \
     -e JENKINS_WEB_SOCKET=true \
     -e JENKINS_AGENT_WORKDIR=/home/jenkins/agent \
     -e JENKINS_SECRET \
     loreon-jenkins-agent:2.2
   ```

   If a command fails, stop and investigate. Clear the secret from the shell and exit it:

   ```bash
   unset JENKINS_SECRET
   exit
   ```

   ![Switching the Jenkins agent from version 2.1 to 2.2](docs/screenshots/102-jenkins-agent-22-switch.png)

4. Check the running image and tools:

   ```bash
   sudo docker ps -a --filter name=jenkins-agent \
     --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
   sudo docker exec jenkins-agent aws --version
   sudo docker exec jenkins-agent kubectl version --client
   sudo docker exec jenkins-agent docker version \
     --format 'Docker server: {{.Server.Version}}'
   ```

   Confirm that `jenkins-agent` runs image 2.2, the tool versions appear, and Docker reports a server version. In Jenkins, open **Manage Jenkins → Nodes → build-agent** and confirm **Agent is connected**.

   | Agent 2.2 tools | Jenkins connection |
   | :---: | :---: |
   | [![Agent 2.2 running with AWS CLI, kubectl, Kustomize and Docker access](docs/screenshots/103-jenkins-agent-22-verification.png)](docs/screenshots/103-jenkins-agent-22-verification.png) | [![Jenkins build agent connected after the upgrade](docs/screenshots/104-jenkins-agent-22-connected.png)](docs/screenshots/104-jenkins-agent-22-connected.png) |

5. Check that the running agent uses the Jenkins AWS role and can reach the EKS API:

   ```bash
   sudo docker exec jenkins-agent sh -c '
     set -eu
     check_dir="$(mktemp -d)"
     trap "rm -rf \"$check_dir\"" EXIT
     export KUBECONFIG="$check_dir/config"
     aws sts get-caller-identity --region eu-west-1 --query Arn --output text
     aws eks update-kubeconfig --region eu-west-1 --name loreon-pay --kubeconfig "$KUBECONFIG"
     kubectl --request-timeout=20s auth can-i patch deployment/ui -n dev
   '
   ```

   Confirm that the identity uses `loreon-pay-jenkins-role` and the permission check returns `yes`. This checks access without updating the Deployment.

   ![The running Jenkins agent reaches EKS and can update the dev UI Deployment](docs/screenshots/105-jenkins-running-agent-eks-access.png)

### 6.11 Configure Slack build notifications

In order to receive timely notifications for evvery build, we need to configure Jenkins to send the result of each application pipeline to `#build-notifications` channel on a slack workspace.

1. In Slack, create a channel named `build-notifications`. In Jenkins, open **Manage Jenkins → Plugins → Available plugins**, search for **Slack Notification**, select it, and choose **Install**.

   ![Installing the Slack Notification plugin in Jenkins](docs/screenshots/107-jenkins-slack-plugin.png)

2. Open [Slack app management](https://api.slack.com/apps), select **Create New App → From scratch**, and create an app named **Loreon Pay Jenkins** in the workspace. Open **OAuth & Permissions** and add these **Bot Token Scopes**:

   | Scope | Purpose |
   | --- | --- |
   | `channels:read` | Finds public channels in the workspace. |
   | `chat:write` | Allows the app to send messages. |

   ![Slack bot token scopes for Jenkins notifications](docs/screenshots/108-slack-bot-token-scopes.png)

3. In **OAuth & Permissions**, select **Install to Workspace** and approve the requested access. Copy the **Bot User OAuth Token** for the Jenkins credential in the next step. In Slack, open `#build-notifications` and invite **Loreon Pay Jenkins** to the channel. Keep the token out of the repository, logs, and screenshots.

   | Install the Slack app | Copy the bot token |
   | :---: | :---: |
   | [![Install the app to the Slack workspace](docs/screenshots/109-slack-app-install-workspace.png)](docs/screenshots/109-slack-app-install-workspace.png) | [![Slack bot token with its value obscured](docs/screenshots/110-slack-bot-oauth-token.png)](docs/screenshots/110-slack-bot-oauth-token.png) |

4. In Jenkins, open **Manage Jenkins → Credentials → System → Global credentials**, then select **Add Credentials**. Fill in the fields and select **Create**:

   | Field | Value |
   | --- | --- |
   | Kind | `Secret text` |
   | Scope | `Global` |
   | Secret | Paste the Slack **Bot User OAuth Token**. |
   | ID | `slack-jenkins-bot` |
   | Description | `Slack bot for Jenkins build notifications` |

   | Add the credential | Confirm the credential |
   | :---: | :---: |
   | [![Add the Slack bot secret text credential](docs/screenshots/111-jenkins-slack-secret-credential.png)](docs/screenshots/111-jenkins-slack-secret-credential.png) | [![Slack bot credential listed in Jenkins](docs/screenshots/112-jenkins-slack-credential-created.png)](docs/screenshots/112-jenkins-slack-credential-created.png) |

5. Open **Manage Jenkins → System**, find the **Slack** section, and configure it as follows:

   | Field | Value |
   | --- | --- |
   | Workspace | The part before `.slack.com` in your workspace URL. To find it, click your workspace name in Slack and look beneath it for the URL. For example, enter `devops-ci-cd-group` for `devops-ci-cd-group.slack.com`. |
   | Credential | Select the Slack bot credential created above. Jenkins displays its description, such as **Slack bot for Jenkins build notifications**. |
   | Default channel / member id | `#build-notifications` |
   | Custom slack app bot user | Check this option. |

   Select **Test Connection** and confirm Jenkins displays **Success** and the channel receives a test message. Select **Apply** to save the settings.

   ![Jenkins Slack settings with a successful connection test](docs/screenshots/113-jenkins-slack-test-connection.png)

6. To test that a pipeline can send notifiations to slack, create a new pipeline job. On the Jenkins dashboard, select **New Item**, name the job `slack-notification-test`, choose **Pipeline**, and select **OK**. Under **Pipeline**, select **Pipeline script**, paste the following script, and save:

   ```groovy
   pipeline {
       agent { label 'docker-builder' }

       parameters {
           choice(
               name: 'TEST_RESULT',
               choices: ['SUCCESS', 'FAILURE', 'UNSTABLE'],
               description: 'Choose the result to test in Slack'
           )
       }

       stages {
           stage('Test notification') {
               steps {
                   script {
                       if (params.TEST_RESULT == 'FAILURE') {
                           error('Intentional failure for the Slack notification test.')
                       }

                       if (params.TEST_RESULT == 'UNSTABLE') {
                           unstable('Intentional unstable result for the Slack notification test.')
                       }

                       echo 'Testing the Slack notification.'
                   }
               }
           }
       }

       post {
           always {
               script {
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
               }
           }
       }
   }
   ```

7. If the new job shows **Build Now**, select it once and wait for the first run, which tests `SUCCESS`. Otherwise, select **Build with Parameters** and choose `SUCCESS`. Refresh the job page if needed, then use **Build with Parameters** to test `FAILURE` and `UNSTABLE`. The failure is intentional for this test.

   ![Select a result for the Slack notification test](docs/screenshots/114-jenkins-slack-test-result-selection.png)

8. Confirm each result appears in the Jenkins stage view and as a matching message in `#build-notifications`. The application Jenkinsfiles use the same notification approach: success is green, failure is red, and unstable is yellow. Keep the Jenkins tunnel open to follow the build links. Adjust the addresses in the script if your Jenkins URL or local tunnel port differs.

   The screenshots show the results and notifications from separate test runs.

   | Jenkins test results | Slack notifications |
   | :---: | :---: |
   | [![Jenkins success, failure and unstable test builds](docs/screenshots/115-jenkins-slack-test-build-results.png)](docs/screenshots/115-jenkins-slack-test-build-results.png) | [![Build notifications with links to Jenkins](docs/screenshots/116-slack-build-notifications.png)](docs/screenshots/116-slack-build-notifications.png) |

### 6.12 Validate the five Jenkinsfiles

Follow the [Jenkinsfile linter guide](docs/JENKINSFILE_LINTER.md) to connect to Jenkins and validate the UI, catalog, carts, checkout, and orders Jenkinsfiles. Each result should say **Jenkinsfile successfully validated**. The linter checks the pipeline structure without running a build or deploying an application.

The following example shows the expected responses for all five files:

![Jenkins validates all five application Jenkinsfiles](docs/screenshots/106-jenkinsfile-linter-validation.png)

### 6.13 Verify Jenkins deployment to development

Once the agent, EKS permissions, Slack integration, and linter checks are in place, use the five application jobs to build, publish, and deploy to `dev`. A push affecting the configured service paths can trigger the jobs through the GitHub webhook; inspect the builds for the commit you intend to release.

1. On the Jenkins dashboard, open each application's latest build. In **Stage View**, check that **Publish and record release** and **Deploy and verify** completed. Open that specific build's `release-images.txt` to see its source commit and immutable image digest, and its `trivy-image-report.json` to review any findings.

   The recorded dashboard shows build #6 marked **UNSTABLE** for all five jobs. The UI stage view shows a completed deployment and **Trivy review**. An unstable result requires review; it is not a clean security result.

   | Five application jobs | UI pipeline stages |
   | :---: | :---: |
   | [![Five Jenkins development pipeline results](docs/screenshots/117-jenkins-five-dev-deployment-builds.png)](docs/screenshots/117-jenkins-five-dev-deployment-builds.png) | [![UI pipeline publishes and deploys](docs/screenshots/118-jenkins-ui-dev-deployment-stages.png)](docs/screenshots/118-jenkins-ui-dev-deployment-stages.png) |

2. Open Docker Hub and check the five image repositories. In Slack, open `#build-notifications` and match each application message to its Jenkins build number and result.

   | Docker Hub repositories | Slack build notifications |
   | :---: | :---: |
   | [![Five application image repositories](docs/screenshots/119-docker-hub-dev-release-images.png)](docs/screenshots/119-docker-hub-dev-release-images.png) | [![Notifications for the five application builds](docs/screenshots/120-slack-dev-pipeline-notifications.png)](docs/screenshots/120-slack-dev-pipeline-notifications.png) |

3. Check the `dev` Deployments, pods, image digests, and rollout status using the commands in the verification steps below. Compare each Deployment's image digest with `release-images.txt` from that same application's build. The recorded Kubernetes output shows the five Deployments available, their pods running, and all five rollouts complete.

   [![Development Deployments, pods, and successful rollouts](docs/screenshots/121-jenkins-dev-kubernetes-rollouts.png)](docs/screenshots/121-jenkins-dev-kubernetes-rollouts.png)

### 6.14 Verify the full merchant journey

Check the delivery chain, then submit a fictional merchant request and verify it in the orders database. Keep the Jenkins tunnel open, sign in to Docker Hub and Slack, and use a terminal with access to the intended EKS cluster. The temporary development address uses HTTP, so enter fictional business and test billing details only.

1. **Check Jenkins.** Start at the Jenkins dashboard and open each of the five application jobs. Check the latest row in its **Stage View**, including **Deploy and verify**, and note the build number and result. Select that build number and open its archived `release-images.txt` to note the digest for the comparison below. Review the archived Trivy report for any unstable result.

2. **Check Docker Hub.** Open the five application repositories and check their recent image pushes. Open the relevant tags to check the commit-tagged images.

3. **Check Slack.** Open `#build-notifications` and find the five messages. Match the job names, build numbers, and results to Jenkins.

4. **Check Kubernetes.** In the terminal, check that the current context is the intended `loreon-pay` cluster:

   ```powershell
   kubectl config current-context
   ```

   List the Deployments and their image digests, then the pods:

   ```powershell
   kubectl get deployments -n dev -o wide
   kubectl get pods -n dev -o wide
   ```

   Confirm that all five application Deployments are ready and available and their pods are running. Compare each image digest with the `release-images.txt` artifact from that application's selected Jenkins build.

   Check each rollout:

   ```powershell
   kubectl rollout status deployment/ui -n dev
   kubectl rollout status deployment/catalog -n dev
   kubectl rollout status deployment/carts -n dev
   kubectl rollout status deployment/checkout -n dev
   kubectl rollout status deployment/orders -n dev
   ```

   Each command should say **successfully rolled out**. If a rollout fails or the digest differs, investigate before treating the deployment as successful.

5. **Open the live development application.** Find its address:

   ```powershell
   kubectl get ingress loreon-pay-ui -n dev
   ```

   Open `http://<ADDRESS>/` using the value in the `ADDRESS` column. Check that the homepage loads and open **Payment Products**.

6. **Complete a fictional request.** Add one or more products to the activation basket, open the basket, and select **Request go-live**. Complete **Business Details**, choose a **Settlement Account** option, and complete **Billing Method** with fictional test details. For example, use `Alex Example`, `merchant@example.com`, `123 Example Street`, `Anytown`, state `CA`, and ZIP `11111`. The demonstration billing form accepts the test number `1234567890123456`, expiry `01/35`, and CVC `123`. Select **Purchase**, check the **Go-live requested** confirmation, and copy its **Order ID**.

7. **Verify the same order in PostgreSQL.** Return to the terminal and open the development orders database pod:

   ```powershell
   kubectl exec -it -n dev orders-db-0 -c postgres -- sh
   ```

   At the pod's shell prompt, open PostgreSQL. The password is read from the mounted file and is not displayed:

   ```bash
   PGPASSWORD="$(cat /mnt/orders-secrets/app-password)" psql -h 127.0.0.1 -U orders_user -d orders -w
   ```

   At the `orders=>` prompt, list the orders with their merchant names and item details:

   ```sql
   SELECT o.id AS order_id, i.product_id, o.created_date,
          s.first_name, s.last_name, s.email,
          i.quantity, i.unit_cost, i.total_cost
   FROM public.orders AS o
   LEFT JOIN public.shipping_addresses AS s ON s.order_id = o.id
   LEFT JOIN public.order_items AS i ON i.order_id = o.id
   ORDER BY o.created_date DESC;
   ```

   Find the fictional merchant's name and compare the order and item details with the confirmation. An order with multiple items appears on multiple rows. If no matching row appears, investigate before treating the test as successful. If a pager shows `(END)`, press `q`. Enter `\q` to leave PostgreSQL, then `exit` to leave the pod.

</details>

## Full project demonstration

Select the image to watch the completed deployment and fictional merchant journey.

[![Watch the Loreon Pay end-to-end demonstration](docs/assets/loreon-pay-video-thumbnail.png)](https://drive.google.com/file/d/1ZoXSrOATSH4NFuTV_FlcUqYZo_CKNyuQ/view?usp=sharing)

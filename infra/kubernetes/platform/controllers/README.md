# Platform controllers

This directory contains configuration for two components that support the cluster:

- [load-balancer-controller.yaml](load-balancer-controller.yaml) deploys the AWS Load Balancer Controller. It manages AWS load balancers for Kubernetes resources such as Ingress.
- [karpenter-nodepool.yaml](karpenter-nodepool.yaml) defines the NodePool and EC2NodeClass used by Karpenter to provision additional workers. The Karpenter controller is installed separately.

For example, an Ingress can ask the load balancer controller to create an ALB, while Karpenter can add a worker when a pod needs capacity that is not available on existing nodes.

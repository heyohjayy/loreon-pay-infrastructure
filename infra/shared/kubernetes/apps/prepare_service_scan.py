#!/usr/bin/env python3
"""Select one application's rendered Kubernetes resources for CI scanning."""

import argparse
import sys
from pathlib import Path

import yaml


def matches_selector(selector, labels):
    """Evaluate Kubernetes NetworkPolicy pod selectors against pod labels."""
    if selector is None:
        selector = {}
    if not isinstance(selector, dict):
        raise ValueError("A NetworkPolicy podSelector must be a mapping")
    if set(selector) - {"matchLabels", "matchExpressions"}:
        raise ValueError("A NetworkPolicy podSelector contains unsupported fields")

    match_labels = selector.get("matchLabels") or {}
    expressions = selector.get("matchExpressions") or []
    if not isinstance(match_labels, dict) or not isinstance(expressions, list):
        raise ValueError("Invalid NetworkPolicy selector labels or expressions")
    for key, value in match_labels.items():
        if labels.get(key) != value:
            return False

    for requirement in expressions:
        key = requirement["key"]
        operator = requirement["operator"]
        values = requirement.get("values") or []
        if not isinstance(values, list):
            raise ValueError("NetworkPolicy selector values must be a list")
        if operator == "In":
            if not values:
                raise ValueError("An In selector must contain values")
            if key not in labels or labels[key] not in values:
                return False
        elif operator == "NotIn":
            if not values:
                raise ValueError("A NotIn selector must contain values")
            if key in labels and labels[key] in values:
                return False
        elif operator == "Exists":
            if values:
                raise ValueError("An Exists selector must not contain values")
            if key not in labels:
                return False
        elif operator == "DoesNotExist":
            if values:
                raise ValueError("A DoesNotExist selector must not contain values")
            if key in labels:
                return False
        else:
            raise ValueError(f"Unsupported NetworkPolicy selector operator: {operator}")
    return True


def load_resources(paths):
    resources = []
    for path in paths:
        with Path(path).open(encoding="utf-8") as stream:
            resources.extend(doc for doc in yaml.safe_load_all(stream) if isinstance(doc, dict))
    return resources


def service_resources(service, resources):
    deployments = [
        resource for resource in resources
        if resource.get("kind") == "Deployment"
        and resource.get("metadata", {}).get("name") == service
    ]
    if len(deployments) != 1:
        raise ValueError(f"Expected exactly one Deployment named {service}; found {len(deployments)}")

    deployment = deployments[0]
    namespace = deployment.get("metadata", {}).get("namespace") or "default"
    template = deployment["spec"]["template"]
    labels = template.get("metadata", {}).get("labels") or {}
    pod_spec = template["spec"]
    account = pod_spec.get("serviceAccountName") or "default"

    # Include referenced configuration when it is present in the supplied files.
    configmaps = set()
    secret_classes = set()
    for volume in pod_spec.get("volumes") or []:
        if volume.get("configMap", {}).get("name"):
            configmaps.add(volume["configMap"]["name"])
        secret_class = volume.get("csi", {}).get("volumeAttributes", {}).get("secretProviderClass")
        if secret_class:
            secret_classes.add(secret_class)
    for container in (pod_spec.get("containers") or []) + (pod_spec.get("initContainers") or []):
        for entry in container.get("env") or []:
            reference = entry.get("valueFrom", {}).get("configMapKeyRef", {}).get("name")
            if reference:
                configmaps.add(reference)
        for entry in container.get("envFrom") or []:
            reference = entry.get("configMapRef", {}).get("name")
            if reference:
                configmaps.add(reference)

    selected = []
    account_found = False
    service_found = False
    for resource in resources:
        kind = resource.get("kind")
        metadata = resource.get("metadata") or {}
        if (metadata.get("namespace") or "default") != namespace:
            continue
        name = metadata.get("name")
        spec = resource.get("spec") or {}

        if resource is deployment:
            selected.append(resource)
        elif kind == "ServiceAccount" and name == account:
            if account_found:
                raise ValueError(f"Duplicate ServiceAccount {namespace}/{account}")
            account_found = True
            selected.append(resource)
        elif kind == "Service" and name == service:
            if service_found:
                raise ValueError(f"Duplicate Service {namespace}/{service}")
            service_found = True
            selected.append(resource)
        elif kind == "ConfigMap" and name in configmaps:
            selected.append(resource)
        elif kind == "SecretProviderClass" and name in secret_classes:
            selected.append(resource)
        elif kind == "HorizontalPodAutoscaler":
            target = spec.get("scaleTargetRef") or {}
            if target.get("kind") == "Deployment" and target.get("name") == service:
                selected.append(resource)
        elif kind == "NetworkPolicy" and matches_selector(spec.get("podSelector"), labels):
            selected.append(resource)

    if not account_found:
        raise ValueError(f"ServiceAccount {namespace}/{account} was not provided for scanning")
    if not service_found:
        raise ValueError(f"Service {namespace}/{service} was not provided for scanning")
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", help="Application Deployment and Service name")
    parser.add_argument("manifests", nargs="+", help="Rendered workloads and account manifests")
    args = parser.parse_args()
    try:
        selected = service_resources(args.service, load_resources(args.manifests))
        yaml.safe_dump_all(selected, sys.stdout, explicit_start=True, sort_keys=False)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        print(f"Unable to prepare Kubernetes scan: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

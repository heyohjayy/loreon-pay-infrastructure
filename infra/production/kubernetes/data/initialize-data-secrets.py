#!/usr/bin/env python3
"""Initialize production data-service passwords without printing or rotating them.

Terraform must create the secret entries first. The script preserves current
values and stops if a missing password could belong to existing production data.
RabbitMQ's administrator secret is initialized separately for its operator.
"""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile


NAMESPACE = "production"
SECRET_NAMES = ("orders-db-admin", "orders-db", "checkout-redis", "orders-rabbitmq")
KUBECTL_READS = {
    "statefulsets", "persistentvolumeclaims", "pods",
    "rabbitmqclusters.rabbitmq.com", "jobs",
}


def run(command):
    """Capture CLI output so secret values cannot be printed accidentally."""
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=60,
            env={**os.environ, "AWS_PAGER": ""},
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required command not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{command[0]} request timed out. Stop here.") from exc
    if result.returncode:
        # These read-only kubectl checks contain no passwords; their errors help
        # identify connection, permission, or missing-resource problems. AWS
        # output stays private because its commands can handle secret values.
        is_resource_check = (len(command) > 2 and command[:2] == ["kubectl", "get"]
                             and command[2] in KUBECTL_READS)
        is_context_check = command[:3] == ["kubectl", "config", "current-context"]
        if is_resource_check or is_context_check:
            check = command[2] if is_resource_check else "current-context"
            detail = result.stderr.strip()
            raise RuntimeError(f"kubectl {check} check failed: {detail or 'No error details returned.'}")
        raise RuntimeError(f"{command[0]} request failed. Check access and stop here.")
    return result.stdout


def aws_json(arguments, options):
    output = run([
        "aws", *arguments, "--profile", options.profile, "--region", options.region,
        "--output", "json", "--no-cli-pager",
    ])
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AWS returned an unexpected response. Stop here.") from exc


def kube_items(resource):
    output = run(["kubectl", "get", resource, "-n", NAMESPACE, "-o", "json"])
    try:
        result = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Could not inspect production {resource}. Stop here.") from exc
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise RuntimeError(f"Could not inspect production {resource}. Stop here.")
    return result["items"]


def names(items):
    return {item.get("metadata", {}).get("name", "") for item in items}


def initialize(options):
    # Never initialize secrets against a different AWS account or cluster.
    cluster_arn = aws_json([
        "eks", "describe-cluster", "--name", options.cluster_name,
        "--query", "cluster.arn",
    ], options)
    if not cluster_arn or run(["kubectl", "config", "current-context"]).strip() != cluster_arn:
        raise RuntimeError("The Kubernetes context does not match the AWS cluster.")

    existing = {}
    pending = []
    for suffix in SECRET_NAMES:
        secret_id = f"{options.cluster_name}/{NAMESPACE}/{suffix}"
        metadata = aws_json(["secretsmanager", "describe-secret", "--secret-id", secret_id], options)
        if not isinstance(metadata, dict) or metadata.get("Name") != secret_id:
            raise RuntimeError(f"The production secret entry is unavailable: {suffix}")
        versions = metadata.get("VersionIdsToStages") or {}
        if not isinstance(versions, dict):
            raise RuntimeError(f"Could not inspect secret versions: {suffix}")
        if any("AWSCURRENT" in stages for stages in versions.values()):
            value = aws_json([
                "secretsmanager", "get-secret-value", "--secret-id", secret_id,
                "--query", "SecretString",
            ], options)
            if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
                raise RuntimeError(f"The existing production secret needs review: {suffix}")
            existing[suffix] = value
        elif versions:
            raise RuntimeError(f"The production secret has versions but no current value: {suffix}")
        else:
            pending.append(suffix)

    if ("orders-db-admin" in existing and "orders-db" in existing
            and secrets.compare_digest(existing["orders-db-admin"], existing["orders-db"])):
        raise RuntimeError("The production PostgreSQL administrator and application passwords must differ.")

    if pending:
        statefulsets = names(kube_items("statefulsets"))
        claims = names(kube_items("persistentvolumeclaims"))
        pods = names(kube_items("pods"))
        brokers = names(kube_items("rabbitmqclusters.rabbitmq.com"))
        jobs = names(kube_items("jobs"))
        postgres_exists = "orders-db" in statefulsets or any(
            name.startswith("data-orders-db-") for name in claims
        ) or any(
            name.startswith("orders-db-") for name in pods
        )
        redis_exists = "checkout-redis" in statefulsets or any(
            name.startswith("data-checkout-redis-") for name in claims
        ) or any(
            name.startswith("checkout-redis-") for name in pods
        )
        rabbitmq_exists = (
            "rabbitmq" in brokers
            or "rabbitmq-server" in statefulsets
            or "orders-rabbitmq-user-setup" in jobs
            or any(name.startswith("persistence-rabbitmq-server-") for name in claims)
            or any(name.startswith("rabbitmq-server-") for name in pods)
        )
        if postgres_exists and any(name in pending for name in ("orders-db-admin", "orders-db")):
            raise RuntimeError("Production PostgreSQL data exists without all passwords. Stop for review.")
        if redis_exists and "checkout-redis" in pending:
            raise RuntimeError("Production Redis data exists without its password. Stop for review.")
        if rabbitmq_exists and "orders-rabbitmq" in pending:
            raise RuntimeError("Production RabbitMQ exists without its application password. Stop for review.")

    # Write only new values. A retry preserves any values initialized earlier.
    for suffix in pending:
        password = secrets.token_hex(32)
        while password in existing.values():
            password = secrets.token_hex(32)
        fd, path = tempfile.mkstemp(prefix="loreon-production-data-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
                secret_file.write(password)
            secret_id = f"{options.cluster_name}/{NAMESPACE}/{suffix}"
            aws_json([
                "secretsmanager", "put-secret-value", "--secret-id", secret_id,
                "--secret-string", f"file://{path}",
            ], options)
        finally:
            os.remove(path)
        existing[suffix] = password
        print(f"Production password initialized: {suffix}")

    for suffix in SECRET_NAMES:
        if suffix not in pending:
            print(f"Existing production password kept: {suffix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="Project cluster name")
    initialize(parser.parse_args())


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(f"Production password setup failed: {error}", file=sys.stderr)
        sys.exit(1)

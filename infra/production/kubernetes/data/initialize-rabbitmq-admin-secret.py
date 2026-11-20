#!/usr/bin/env python3
"""Initialize the production RabbitMQ administrator password and Kubernetes Secret.

Terraform must first create the Secrets Manager entry. The RabbitMQ operator
needs the same password in a Kubernetes Secret. This script preserves existing
credentials and does not print passwords or put them in Terraform state.
"""

import argparse
import base64
import json
import os
import secrets
import subprocess
import sys
import tempfile


def run(command, input_text=None):
    """Run a CLI without printing secret values or their error output."""
    try:
        result = subprocess.run(
            command, input=input_text, capture_output=True, text=True,
            check=True, env={**os.environ, "AWS_PAGER": ""},
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{command[0]} was not found. Stop here.") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"{command[0]} request failed. Check access and stop here.") from exc
    return result.stdout


def parse_json(value, description):
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read {description}. Stop here.") from exc


def main():
    # Readers can override these project defaults on their own machines.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="EKS cluster name")
    options = parser.parse_args()
    secret_name = f"{options.cluster_name}/production/orders-rabbitmq-admin"

    def aws(*args):
        return parse_json(run([
            "aws", *args, "--profile", options.profile, "--region", options.region,
            "--output", "json", "--no-cli-pager",
        ]), "the AWS response")

    def kubernetes_json(*args):
        output = run(["kubectl", *args])
        return parse_json(output, "the Kubernetes response") if output.strip() else None

    # Ensure AWS and kubectl refer to the same cluster before making changes.
    cluster = aws("eks", "describe-cluster", "--name", options.cluster_name)
    expected_context = cluster.get("cluster", {}).get("arn")
    if not expected_context or run(["kubectl", "config", "current-context"]).strip() != expected_context:
        raise RuntimeError("AWS and kubectl do not point to the same cluster. Stop here.")

    # Inspect existing resources before generating or copying credentials.
    metadata = aws("secretsmanager", "describe-secret", "--secret-id", secret_name)
    versions = metadata.get("VersionIdsToStages") or {}
    if not isinstance(versions, dict):
        raise RuntimeError("Could not inspect the password versions. Stop here.")
    current = any("AWSCURRENT" in stages for stages in versions.values())
    kube_secret = kubernetes_json("get", "secret", "rabbitmq-admin-credentials", "-n", "production",
                                  "--ignore-not-found", "-o", "json")
    broker = kubernetes_json("get", "rabbitmqclusters.rabbitmq.com", "rabbitmq", "-n", "production",
                            "--ignore-not-found", "-o", "json")
    claims = kubernetes_json("get", "pvc", "-n", "production", "-o", "json")
    if not isinstance(claims, dict) or not isinstance(claims.get("items"), list):
        raise RuntimeError("Could not inspect RabbitMQ storage. Stop here.")
    has_storage = any(item.get("metadata", {}).get("name", "").startswith("persistence-rabbitmq-server-")
                      for item in claims["items"])
    if not current and (versions or kube_secret or broker or has_storage):
        raise RuntimeError("Existing RabbitMQ credentials or data need review. Stop here.")
    if not kube_secret and (broker or has_storage):
        raise RuntimeError("RabbitMQ data exists without its Kubernetes Secret. Stop here.")

    # Only create a password for a new, empty Secrets Manager entry.
    if not current:
        fd, path = tempfile.mkstemp(prefix="loreon-rabbitmq-admin-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
                secret_file.write(secrets.token_hex(32))
            aws("secretsmanager", "put-secret-value", "--secret-id", secret_name,
                "--secret-string", f"file://{path}")
        finally:
            os.remove(path)

    # Read the active password privately and check its format before placing it
    # in RabbitMQ's configuration. The password never appears in CLI arguments.
    value = aws("secretsmanager", "get-secret-value", "--secret-id", secret_name).get("SecretString")
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise RuntimeError("Unexpected RabbitMQ password format. Stop here.")
    config = f"default_user = rabbitmq-admin\ndefault_pass = {value}\n"

    if kube_secret:
        # Do not overwrite a Secret: a running broker may use its credentials.
        try:
            data = kube_secret["data"]
            username = base64.b64decode(data["username"], validate=True).decode("utf-8")
            stored = base64.b64decode(data["password"], validate=True).decode("utf-8")
            stored_config = base64.b64decode(data["default_user.conf"], validate=True).decode("utf-8")
        except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("The existing Kubernetes Secret needs review. Stop here.") from exc
        if username != "rabbitmq-admin" or not secrets.compare_digest(stored, value) or stored_config != config:
            raise RuntimeError("The existing Kubernetes and AWS credentials differ. Stop here.")
        print("Existing RabbitMQ administrator credentials kept.")
        return

    # The operator consumes this Kubernetes Secret; AWS remains the source for
    # the password. Create rather than overwrite it, and send data via stdin.
    secret = {
        "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
        "metadata": {"name": "rabbitmq-admin-credentials", "namespace": "production"},
        "stringData": {
            "default_user.conf": config, "username": "rabbitmq-admin", "password": value,
            "host": "rabbitmq.production.svc", "port": "5672", "provider": "rabbitmq", "type": "rabbitmq",
        },
    }
    run(["kubectl", "create", "-f", "-"], input_text=json.dumps(secret))
    print("RabbitMQ administrator credentials ready.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)

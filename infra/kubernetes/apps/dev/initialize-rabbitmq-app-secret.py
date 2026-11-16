#!/usr/bin/env python3
"""Initialize the dev orders RabbitMQ password without printing it.

Terraform creates the Secrets Manager entry first. An existing current password
is kept; this script does not rotate an account or modify the RabbitMQ broker.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile


def aws(arguments, profile, region):
    """Read a JSON AWS CLI response without displaying secret values."""
    command = [
        "aws", *arguments, "--profile", profile, "--region", region,
        "--output", "json", "--no-cli-pager",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True,
                                env={**os.environ, "AWS_PAGER": ""})
        return json.loads(result.stdout)
    except (FileNotFoundError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        raise RuntimeError("AWS request failed. Check access and stop here.") from exc


def main():
    # The defaults match this project; readers may provide different values.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="Project cluster name")
    options = parser.parse_args()
    name = f"{options.cluster_name}/dev/orders-rabbitmq"

    # Refuse to replace existing versions or silently rotate a password.
    metadata = aws(["secretsmanager", "describe-secret", "--secret-id", name],
                   options.profile, options.region)
    versions = metadata.get("VersionIdsToStages") or {}
    if not isinstance(versions, dict):
        raise RuntimeError("Could not inspect the secret versions. Stop here.")
    if any("AWSCURRENT" in stages for stages in versions.values()):
        print(f"Existing password kept: {name}")
        return
    if versions:
        raise RuntimeError("The secret has versions but no current password. Stop here.")

    # AWS reads the value from a temporary file, not from the command line.
    fd, path = tempfile.mkstemp(prefix="loreon-orders-rabbitmq-", suffix=".txt")
    try:
        # Generate a random 64-character hexadecimal password for the new entry.
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
            secret_file.write(secrets.token_hex(32))
        aws(["secretsmanager", "put-secret-value", "--secret-id", name,
             "--secret-string", f"file://{path}"], options.profile, options.region)
        print(f"Password initialized: {name}")
    finally:
        # Remove the temporary file even if the AWS request fails.
        os.remove(path)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)

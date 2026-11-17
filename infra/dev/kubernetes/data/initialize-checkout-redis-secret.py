#!/usr/bin/env python3
"""Initialize the development checkout Redis password in Secrets Manager.

Terraform creates the secret entry first. An existing current password is kept;
the script does not rotate it. The generated value is not printed or stored in
Terraform state. Python and the AWS CLI are the only local dependencies.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile


def aws(args, profile, region):
    """Run the AWS CLI and read its JSON response without printing secrets."""
    command = ["aws", *args, "--profile", profile, "--region", region, "--output", "json"]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=True,
            env={**os.environ, "AWS_PAGER": ""},
        )
        return json.loads(result.stdout)
    except FileNotFoundError as exc:
        raise RuntimeError("AWS CLI was not found. Install it and sign in, then retry.") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("AWS request failed. Check the profile, sign-in, and permissions.") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("AWS CLI returned an unexpected response. Stop here.") from exc


def main():
    # The defaults match this project; readers can supply their own settings.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="Project cluster name")
    options = parser.parse_args()
    secret_name = f"{options.cluster_name}/dev/checkout-redis"

    # Keep an existing password: changing the secret does not rotate Redis.
    metadata = aws(["secretsmanager", "describe-secret", "--secret-id", secret_name],
                   options.profile, options.region)
    versions = metadata.get("VersionIdsToStages") or {}
    if not isinstance(versions, dict):
        raise RuntimeError("Could not inspect the secret versions. Stop here.")
    if any("AWSCURRENT" in stages for stages in versions.values()):
        print(f"Existing password kept: {secret_name}")
        return

    # Write a new random password to a temporary file rather than the command
    # line. Close it before AWS CLI reads it, which also works on Windows.
    fd, path = tempfile.mkstemp(prefix="loreon-checkout-redis-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
            secret_file.write(secrets.token_hex(32))
        aws(["secretsmanager", "put-secret-value", "--secret-id", secret_name,
             "--secret-string", f"file://{path}"], options.profile, options.region)
        print(f"Password initialized: {secret_name}")
    finally:
        # Remove the local file whether the AWS request succeeds or fails.
        os.remove(path)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)

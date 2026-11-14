#!/usr/bin/env python3
"""Initialize the development orders database passwords in Secrets Manager.

Terraform must create the two secret entries first. Existing current passwords
are kept, so rerunning the script does not rotate credentials. Passwords are
not printed or put into Terraform state. The AWS CLI reads each new password
from a temporary file, which is removed after the request.
"""

# These modules are included with Python; no extra Python packages are needed.
import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile


def aws(args, profile, region):
    """Run AWS CLI without passing secret values as process arguments."""
    # Use the selected AWS profile and region, and disable the interactive pager.
    command = ["aws", *args, "--profile", profile, "--region", region, "--output", "json"]
    environment = {**os.environ, "AWS_PAGER": ""}
    try:
        result = subprocess.run(command, capture_output=True, text=True, env=environment, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError("AWS CLI was not found. Install it and sign in, then retry.") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("AWS request failed. Check the profile, sign-in, and permissions.") from exc

    # Turn the AWS CLI's JSON response into a value Python can inspect.
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AWS CLI returned an unexpected response. Stop here.") from exc


def initialize(secret_name, profile, region):
    # Read the secret's metadata to see whether it already has a current value.
    # describe-secret does not retrieve or print the password itself.
    metadata = aws(["secretsmanager", "describe-secret", "--secret-id", secret_name], profile, region)
    versions = metadata.get("VersionIdsToStages") or {}
    if not isinstance(versions, dict):
        raise RuntimeError(f"Could not inspect versions for {secret_name}. Stop here.")

    # AWSCURRENT identifies the active version. Keep it to avoid changing an
    # existing database password when this script is run again.
    if any("AWSCURRENT" in stages for stages in versions.values()):
        print(f"Existing password kept: {secret_name}")
        return

    # Close the file before AWS CLI opens it; Windows does not allow the same
    # sharing behavior as Linux for every kind of temporary file.
    fd, path = tempfile.mkstemp(prefix="loreon-orders-", suffix=".txt")
    try:
        # Generate a separate secure password for this secret: 32 random bytes,
        # written as 64 hexadecimal characters to the temporary file.
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
            secret_file.write(secrets.token_hex(32))

        # AWS CLI reads the file; the password is not included in the command.
        aws(["secretsmanager", "put-secret-value", "--secret-id", secret_name,
             "--secret-string", f"file://{path}"], profile, region)
        print(f"Password initialized: {secret_name}")
    finally:
        # Remove the temporary password file whether the AWS request succeeds or fails.
        os.remove(path)


def main():
    # These optional arguments default to this project but can be changed by a reader.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="Project cluster name")
    options = parser.parse_args()

    # Initialize the administrator and application secrets independently.
    for suffix in ("orders-db-admin", "orders-db"):
        initialize(f"{options.cluster_name}/dev/{suffix}", options.profile, options.region)


# Run only when this file is started as a script, and return an error on failure.
if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)

#!/usr/bin/env python3
"""Prepare the production catalog database on the dedicated production RDS.

Terraform must create the production secret entry first. A temporary MariaDB client
pod must be ready in production with the AWS regional CA at /tmp/rds-ca.pem.
The script initializes an empty secret once, preserves an existing password, and
grants the production login access to its own database. It does not rotate or
modify the dev catalog login.

Credentials are kept out of command arguments and normal output. Temporary
credential files are removed after use; a failed database setup can leave the
production secret, database, or login in place for a later retry.
"""

import argparse
import base64
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile


NAMESPACE = "production"
DATABASE = "catalogdb"
USERNAME = "catalog_user"
CLIENT_POD = "catalog-rds-client"
CLIENT_IMAGE = "mariadb:10.11"
SAFE_CLIENT_ERRORS = {
    "Production catalog login creation failed.",
    "The production catalog login does not match its secret. Stop for review.",
    "Production catalog database setup failed.",
}


def run(command, *, input_bytes=None):
    """Capture output and avoid printing secrets or SQL from failed commands."""
    try:
        result = subprocess.run(
            command,
            input=input_bytes,
            capture_output=True,
            env={**os.environ, "AWS_PAGER": ""},
            check=False,
            timeout=60,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required command not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{command[0]} request timed out. Stop here.") from exc
    if result.returncode:
        # Only display a database error code, never the statement or credentials.
        for line in result.stderr.decode("utf-8", errors="replace").splitlines():
            if line in SAFE_CLIENT_ERRORS or re.fullmatch(r"ERROR [0-9]+ \([A-Z0-9]+\)", line):
                print(line, file=sys.stderr)
        raise RuntimeError(f"{command[0]} request failed. Check access and stop here.")
    return result.stdout.decode("utf-8")


def aws_json(arguments, options):
    output = run([
        "aws", *arguments, "--profile", options.profile, "--region", options.region,
        "--output", "json", "--no-cli-pager",
    ])
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AWS returned an unexpected response. Stop here.") from exc


def secret_json(secret_id, options):
    value = aws_json([
        "secretsmanager", "get-secret-value", "--secret-id", secret_id,
        "--query", "SecretString",
    ], options)
    try:
        secret = json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("A database secret has an unexpected format.") from exc
    if not isinstance(secret, dict):
        raise RuntimeError("A database secret has an unexpected format.")
    return secret


def client_config(user, password, host, port):
    """Use a private option file and verify the RDS certificate and hostname."""
    if "\r" in password or "\n" in password:
        raise RuntimeError("A database password has an unsupported format.")
    escaped = password.replace("\\", "\\\\").replace('"', '\\"')
    return (
        f'[client]\nhost={host}\nport={port}\nuser={user}\npassword="{escaped}"\n'
        'protocol=tcp\nssl-ca=/tmp/rds-ca.pem\nssl-verify-server-cert\n'
    )


def encode(value):
    """Base64 keeps stdin well formed; it does not encrypt credentials."""
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def production_password(secret_id, options):
    """Keep an existing current secret, or initialize an empty entry once."""
    metadata = aws_json(["secretsmanager", "describe-secret", "--secret-id", secret_id], options)
    if not isinstance(metadata, dict) or metadata.get("Name") != secret_id:
        raise RuntimeError("The production catalog secret is unavailable. Stop here.")
    versions = metadata.get("VersionIdsToStages") or {}
    if not isinstance(versions, dict):
        raise RuntimeError("Could not inspect production secret versions. Stop here.")
    if any("AWSCURRENT" in stages for stages in versions.values()):
        existing = secret_json(secret_id, options)
        password = existing.get("password")
        if existing.get("username") != USERNAME or not isinstance(password, str) or not re.fullmatch(r"[0-9a-f]{64}", password):
            raise RuntimeError("The existing production catalog secret needs review.")
        return password
    if versions:
        raise RuntimeError("The production secret has versions but no current value.")

    password = secrets.token_hex(32)
    fd, path = tempfile.mkstemp(prefix="loreon-production-catalog-", suffix=".json")
    try:
        # Close the private local file before AWS CLI opens it, including on Windows.
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
            json.dump({"username": USERNAME, "password": password}, secret_file)
        aws_json([
            "secretsmanager", "put-secret-value", "--secret-id", secret_id,
            "--secret-string", f"file://{path}", "--query", "VersionId",
        ], options)
    finally:
        os.remove(path)
    return password


REMOTE_SCRIPT = r"""set -eu
umask 077
workdir="$(mktemp -d /tmp/loreon-production-rds-XXXXXX)"
trap 'rm -rf "$workdir"' EXIT
printf '%s' '__ADMIN_CONFIG__' | base64 -d > "$workdir/admin.cnf"
printf '%s' '__APP_CONFIG__' | base64 -d > "$workdir/app.cnf"
printf '%s' '__CREATE_USER__' | base64 -d > "$workdir/create-user.sql"
printf '%s' '__SETUP_SQL__' | base64 -d > "$workdir/setup.sql"

show_error_code() {
  sed -n 's/^\(ERROR [0-9][0-9]* ([A-Z0-9][A-Z0-9]*)\).*/\1/p' "$1" >&2
}

if ! mariadb --defaults-file="$workdir/admin.cnf" < "$workdir/create-user.sql" > "$workdir/user.out" 2> "$workdir/user.err"; then
  show_error_code "$workdir/user.err"
  echo 'Production catalog login creation failed.' >&2
  exit 1
fi

# If the login already exists, verify its password before changing permissions.
if ! mariadb --defaults-file="$workdir/app.cnf" --batch --skip-column-names -e 'SELECT 1' > "$workdir/login.out" 2> "$workdir/login.err"; then
  show_error_code "$workdir/login.err"
  echo 'The production catalog login does not match its secret. Stop for review.' >&2
  exit 1
fi
grep -qx '1' "$workdir/login.out"

if ! mariadb --defaults-file="$workdir/admin.cnf" < "$workdir/setup.sql" > "$workdir/setup.out" 2> "$workdir/setup.err"; then
  show_error_code "$workdir/setup.err"
  echo 'Production catalog database setup failed.' >&2
  exit 1
fi
echo 'PRODUCTION_CATALOG_READY'
"""


def prepare(options):
    # Never send credentials to a pod in an unexpected cluster.
    cluster_arn = aws_json(["eks", "describe-cluster", "--name", options.cluster_name,
                            "--query", "cluster.arn"], options)
    context = run(["kubectl", "config", "current-context"]).strip()
    if not cluster_arn or context != cluster_arn:
        raise RuntimeError("The Kubernetes context does not match the AWS cluster.")

    rds = aws_json([
        "rds", "describe-db-instances", "--db-instance-identifier",
        f"{options.cluster_name}-production-catalog", "--query",
        "DBInstances[0].{Host:Endpoint.Address,Port:Endpoint.Port,MasterSecret:MasterUserSecret.SecretArn}",
    ], options)
    if (not isinstance(rds, dict)
            or not re.fullmatch(r"[a-z0-9.-]+\.rds\.amazonaws\.com", rds.get("Host") or "")
            or not isinstance(rds.get("Port"), int)
            or not 1 <= rds["Port"] <= 65535
            or not rds.get("MasterSecret")):
        raise RuntimeError("The RDS endpoint or administrator secret is unavailable.")

    try:
        pod = json.loads(run([
            "kubectl", "get", "pod", CLIENT_POD, "-n", NAMESPACE, "-o", "json",
        ]))
    except json.JSONDecodeError as exc:
        raise RuntimeError("Could not inspect the production catalog client pod.") from exc
    containers = pod.get("spec", {}).get("containers", [])
    ready = any(item.get("type") == "Ready" and item.get("status") == "True"
                for item in pod.get("status", {}).get("conditions", []))
    if (pod.get("metadata", {}).get("name") != CLIENT_POD
            or pod.get("metadata", {}).get("namespace") != NAMESPACE
            or len(containers) != 1
            or containers[0].get("name") != "client"
            or containers[0].get("image") != CLIENT_IMAGE
            or containers[0].get("command") != ["sleep", "7200"]
            or not ready):
        raise RuntimeError("The expected production catalog client pod is not ready.")
    run([
        "kubectl", "exec", "-n", NAMESPACE, CLIENT_POD, "-c", "client", "--",
        "sh", "-c", "test -s /tmp/rds-ca.pem && command -v mariadb >/dev/null",
    ])

    master = secret_json(rds["MasterSecret"], options)
    if (not isinstance(master.get("username"), str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", master["username"])
            or not isinstance(master.get("password"), str)
            or not master["password"]):
        raise RuntimeError("The RDS administrator credentials are incomplete.")
    # Validate the administrator config before initializing the production secret.
    admin_config = client_config(master["username"], master["password"], rds["Host"], rds["Port"])

    secret_id = f"{options.cluster_name}/production/catalog-db"
    password = production_password(secret_id, options)
    app_config = client_config(USERNAME, password, rds["Host"], rds["Port"])
    create_user = (
        f"CREATE USER IF NOT EXISTS '{USERNAME}'@'%' "
        f"IDENTIFIED BY '{password}' REQUIRE SSL;\n"
    )
    setup_sql = (
        f"CREATE DATABASE IF NOT EXISTS {DATABASE} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
        f"ALTER USER '{USERNAME}'@'%' REQUIRE SSL;\n"
        "GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES, "
        f"CREATE TEMPORARY TABLES ON {DATABASE}.* TO '{USERNAME}'@'%';\n"
    )
    remote = REMOTE_SCRIPT.replace("__ADMIN_CONFIG__", encode(admin_config))
    remote = remote.replace("__APP_CONFIG__", encode(app_config))
    remote = remote.replace("__CREATE_USER__", encode(create_user))
    remote = remote.replace("__SETUP_SQL__", encode(setup_sql))

    # Bytes avoid Windows newline conversion; no password appears in arguments.
    output = run([
        "kubectl", "exec", "-i", "-n", NAMESPACE, CLIENT_POD, "-c", "client", "--", "sh",
    ], input_bytes=remote.encode("utf-8"))
    if "PRODUCTION_CATALOG_READY" not in output.splitlines():
        raise RuntimeError("Production catalog setup did not complete. Review before retrying.")
    print("Production catalog database and login are ready.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="Project cluster name")
    prepare(parser.parse_args())


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(f"Production catalog setup failed: {error}", file=sys.stderr)
        sys.exit(1)

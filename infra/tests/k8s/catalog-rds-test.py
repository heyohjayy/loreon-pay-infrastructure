#!/usr/bin/env python3
"""Configure and test the development catalog application's RDS login.

Start the catalog-rds-client pod and place the RDS CA bundle at
/tmp/rds-ca.pem in that pod first. This script checks the AWS cluster against
the kubectl context, configures catalog_user, and verifies a temporary
read/write operation over TLS. It creates or updates the application secret
only after the test succeeds. A failed run may still have changed the database
login; correct the error before deploying the application.

Credentials are not intentionally printed or put in command arguments.
Temporary credential files are used in the pod and, if the application secret
must be updated, on the local computer. Normal cleanup removes those files.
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


def run(command, *, input_text=None):
    """Capture command output so credentials cannot be printed accidentally."""
    try:
        return subprocess.run(command, input=input_text, capture_output=True, text=True,
                              env={**os.environ, "AWS_PAGER": ""}, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required command not found: {command[0]}") from exc
    except subprocess.CalledProcessError as exc:
        # SQL error codes help diagnose permission failures without echoing SQL
        # or credentials. Other command output is kept private.
        for line in (exc.stderr or "").splitlines():
            if re.fullmatch(r"ERROR [0-9]+ \([A-Z0-9]+\)", line):
                print(line, file=sys.stderr)
        raise RuntimeError(f"{command[0]} request failed. Check access and retry.") from exc


def aws_json(args, options):
    result = run(["aws", *args, "--profile", options.profile, "--region", options.region,
                  "--output", "json"])
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AWS returned an unexpected response. Stop here.") from exc


def secret_json(secret_id, options):
    value = aws_json(["secretsmanager", "get-secret-value", "--secret-id", secret_id,
                      "--query", "SecretString"], options)
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("A database secret has an unexpected format. Stop here.") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("A database secret has an unexpected format. Stop here.")
    return parsed


def client_config(user, password, host):
    # MariaDB reads a private option file instead of credentials in arguments.
    if "\n" in password or "\r" in password:
        raise RuntimeError("The administrator password has an unsupported format.")
    escaped = password.replace("\\", "\\\\").replace('"', '\\"')
    return (f'[client]\nhost={host}\nuser={user}\npassword="{escaped}"\n'
            'protocol=tcp\nssl-ca=/tmp/rds-ca.pem\nssl-verify-server-cert\n')


def encode(value):
    # Base64 safely transports text through stdin; it is not encryption.
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


REMOTE_SCRIPT = r'''set -eu
umask 077
workdir="$(mktemp -d /tmp/loreon-rds-XXXXXX)"
trap 'rm -rf "$workdir"' EXIT
printf '%s' '__ADMIN_CONFIG__' | base64 -d > "$workdir/admin.cnf"
printf '%s' '__APP_CONFIG__' | base64 -d > "$workdir/app.cnf"
printf '%s' '__SETUP_SQL__' | base64 -d > "$workdir/setup.sql"

show_error_code() {
  sed -n 's/^\(ERROR [0-9][0-9]* ([A-Z0-9][A-Z0-9]*)\).*/\1/p' "$1" >&2
}

if ! mariadb --defaults-file="$workdir/admin.cnf" < "$workdir/setup.sql" > "$workdir/setup.out" 2> "$workdir/setup.err"; then
  show_error_code "$workdir/setup.err"
  echo 'Catalog login setup failed.' >&2
  exit 1
fi

if ! mariadb --defaults-file="$workdir/app.cnf" --database=catalogdb --batch --skip-column-names > "$workdir/test.out" 2> "$workdir/test.err" <<'SQL'
CREATE TEMPORARY TABLE loreon_catalog_test (message VARCHAR(30));
INSERT INTO loreon_catalog_test VALUES ('CATALOG_RDS_TEST_OK');
SELECT message FROM loreon_catalog_test;
SQL
then
  show_error_code "$workdir/test.err"
  echo 'Catalog read/write test failed.' >&2
  exit 1
fi

grep -qx 'CATALOG_RDS_TEST_OK' "$workdir/test.out"
echo 'CATALOG_RDS_TEST_OK'
'''


def configure_and_test(options):
    # Do not send credentials to a pod in an unexpected Kubernetes cluster.
    cluster_arn = aws_json(["eks", "describe-cluster", "--name", options.cluster_name,
                            "--query", "cluster.arn"], options)
    context = run(["kubectl", "config", "current-context"]).stdout.strip()
    if not cluster_arn or context != cluster_arn:
        raise RuntimeError("The Kubernetes context does not match the AWS cluster. Stop here.")

    rds = aws_json(["rds", "describe-db-instances", "--db-instance-identifier",
                    f"{options.cluster_name}-dev-catalog", "--query",
                    "DBInstances[0].{Host:Endpoint.Address,MasterSecret:MasterUserSecret.SecretArn}"], options)
    if not isinstance(rds, dict) or not re.fullmatch(r"[a-z0-9.-]+\.rds\.amazonaws\.com", rds.get("Host") or "") or not rds.get("MasterSecret"):
        raise RuntimeError("The RDS endpoint or administrator secret is unavailable. Stop here.")
    master = secret_json(rds["MasterSecret"], options)
    if not isinstance(master.get("username"), str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", master["username"]) or not isinstance(master.get("password"), str) or not master["password"]:
        raise RuntimeError("The administrator credentials are incomplete. Stop here.")

    app_secret_id = f"{options.cluster_name}/dev/catalog-db"
    metadata = aws_json(["secretsmanager", "describe-secret", "--secret-id", app_secret_id], options)
    versions = metadata.get("VersionIdsToStages") or {}
    if not isinstance(versions, dict):
        raise RuntimeError("The catalog secret versions are invalid. Stop here.")
    has_current = any("AWSCURRENT" in stages for stages in versions.values())
    write_secret = True
    if has_current:
        current = secret_json(app_secret_id, options)
        app_password = current.get("password")
        if not isinstance(app_password, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", app_password):
            raise RuntimeError("The existing catalog password has an unexpected format. Stop here.")
        write_secret = current.get("username") != "catalog_user" or set(current) != {"username", "password"}
    else:
        app_password = secrets.token_hex(32)

    setup_sql = ("CREATE USER IF NOT EXISTS 'catalog_user'@'%' IDENTIFIED BY '" + app_password + "' REQUIRE SSL;\n"
                 "ALTER USER 'catalog_user'@'%' IDENTIFIED BY '" + app_password + "' REQUIRE SSL;\n"
                 "GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES, CREATE TEMPORARY TABLES ON catalogdb.* TO 'catalog_user'@'%';\n")
    remote = REMOTE_SCRIPT.replace("__ADMIN_CONFIG__", encode(client_config(master["username"], master["password"], rds["Host"])))
    remote = remote.replace("__APP_CONFIG__", encode(client_config("catalog_user", app_password, rds["Host"])))
    remote = remote.replace("__SETUP_SQL__", encode(setup_sql))
    result = run(["kubectl", "exec", "-i", "-n", "dev", "catalog-rds-client", "-c", "client", "--", "sh"], input_text=remote)
    if "CATALOG_RDS_TEST_OK" not in result.stdout.splitlines():
        raise RuntimeError("The catalog test failed. The application secret was not updated.")

    if write_secret:
        # Close the local file before AWS CLI opens it, including on Windows.
        fd, path = tempfile.mkstemp(prefix="loreon-catalog-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as secret_file:
                json.dump({"username": "catalog_user", "password": app_password}, secret_file)
            aws_json(["secretsmanager", "put-secret-value", "--secret-id", app_secret_id,
                      "--secret-string", f"file://{path}", "--query", "VersionId"], options)
        except RuntimeError as exc:
            raise RuntimeError("The login was configured, but its application secret could not be updated. Fix AWS access and rerun.") from exc
        finally:
            os.remove(path)

    print("CATALOG_RDS_TEST_OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="loreon-pay", help="AWS CLI profile")
    parser.add_argument("--region", default="eu-west-1", help="AWS region")
    parser.add_argument("--cluster-name", default="loreon-pay", help="Project cluster name")
    configure_and_test(parser.parse_args())


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)

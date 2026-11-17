"""Offline safety checks for the staging catalog initialization script."""

import base64
import contextlib
import importlib.util
import io
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "infra" / "staging-qa" / "kubernetes" / "data" / "initialize-catalog.py"
spec = importlib.util.spec_from_file_location("staging_catalog_setup", SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)

OPTIONS = SimpleNamespace(profile="loreon-pay", region="eu-west-1", cluster_name="loreon-pay")
SECRET_ID = "loreon-pay/staging-qa/catalog-db"
PASSWORD = "a" * 64


class StagingSecretTests(unittest.TestCase):
    def test_existing_password_is_preserved(self):
        metadata = {"Name": SECRET_ID, "VersionIdsToStages": {"v1": ["AWSCURRENT"]}}
        with mock.patch.object(setup, "aws_json", return_value=metadata) as aws:
            with mock.patch.object(setup, "secret_json", return_value={
                "username": setup.USERNAME, "password": PASSWORD,
            }):
                self.assertEqual(setup.staging_password(SECRET_ID, OPTIONS), PASSWORD)
        self.assertEqual(aws.call_count, 1)
        self.assertEqual(aws.call_args.args[0][:2], ["secretsmanager", "describe-secret"])

    def test_secret_with_no_current_version_is_not_overwritten(self):
        metadata = {"Name": SECRET_ID, "VersionIdsToStages": {"v1": ["AWSPREVIOUS"]}}
        with mock.patch.object(setup, "aws_json", return_value=metadata) as aws:
            with self.assertRaisesRegex(RuntimeError, "no current value"):
                setup.staging_password(SECRET_ID, OPTIONS)
        self.assertEqual(aws.call_count, 1)

    def test_unexpected_existing_username_is_not_overwritten(self):
        metadata = {"Name": SECRET_ID, "VersionIdsToStages": {"v1": ["AWSCURRENT"]}}
        with mock.patch.object(setup, "aws_json", return_value=metadata) as aws:
            with mock.patch.object(setup, "secret_json", return_value={
                "username": "other_user", "password": PASSWORD,
            }):
                with self.assertRaisesRegex(RuntimeError, "needs review"):
                    setup.staging_password(SECRET_ID, OPTIONS)
        self.assertEqual(aws.call_count, 1)

    def test_new_password_is_not_a_process_argument_and_file_is_removed(self):
        observed = {}

        def fake_aws(args, options):
            if args[:2] == ["secretsmanager", "describe-secret"]:
                return {"Name": SECRET_ID, "VersionIdsToStages": None}
            self.assertEqual(args[:2], ["secretsmanager", "put-secret-value"])
            self.assertNotIn(PASSWORD, args)
            file_arg = args[args.index("--secret-string") + 1]
            self.assertTrue(file_arg.startswith("file://"))
            observed["path"] = Path(file_arg[len("file://"):])
            observed["value"] = json.loads(observed["path"].read_text(encoding="utf-8"))
            return "version-id"

        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup.secrets, "token_hex", return_value=PASSWORD):
                self.assertEqual(setup.staging_password(SECRET_ID, OPTIONS), PASSWORD)
        self.assertEqual(observed["value"], {"username": setup.USERNAME, "password": PASSWORD})
        self.assertFalse(observed["path"].exists())

    def test_temporary_secret_file_is_removed_when_aws_write_fails(self):
        observed = {}

        def fake_aws(args, options):
            if args[:2] == ["secretsmanager", "describe-secret"]:
                return {"Name": SECRET_ID, "VersionIdsToStages": None}
            file_arg = args[args.index("--secret-string") + 1]
            self.assertTrue(file_arg.startswith("file://"))
            observed["path"] = Path(file_arg[len("file://"):])
            raise RuntimeError("AWS write failed")

        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with self.assertRaisesRegex(RuntimeError, "AWS write failed"):
                setup.staging_password(SECRET_ID, OPTIONS)
        self.assertFalse(observed["path"].exists())


class StagingSetupTests(unittest.TestCase):
    def test_command_timeout_is_reported_without_output(self):
        error = setup.subprocess.TimeoutExpired(cmd=["kubectl"], timeout=60, output=b"private-value")
        with mock.patch.object(setup.subprocess, "run", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "request timed out") as raised:
                setup.run(["kubectl", "exec"])
        self.assertNotIn("private-value", str(raised.exception))

    def test_failed_command_reports_safe_error_without_echoing_credentials(self):
        result = SimpleNamespace(
            returncode=1,
            stdout=b"",
            stderr=(b"ERROR 1045 (28000)\npassword=private-value\n"
                    b"The staging catalog login does not match its secret. Stop for review.\n"),
        )
        captured = io.StringIO()
        with mock.patch.object(setup.subprocess, "run", return_value=result):
            with contextlib.redirect_stderr(captured):
                with self.assertRaisesRegex(RuntimeError, "kubectl request failed"):
                    setup.run(["kubectl", "exec"])
        self.assertIn("ERROR 1045 (28000)", captured.getvalue())
        self.assertIn("does not match its secret", captured.getvalue())
        self.assertNotIn("private-value", captured.getvalue())

    def test_cluster_mismatch_stops_before_rds_or_secrets(self):
        with mock.patch.object(setup, "aws_json", return_value="expected-cluster") as aws:
            with mock.patch.object(setup, "run", return_value="other-cluster"):
                with self.assertRaisesRegex(RuntimeError, "context does not match"):
                    setup.prepare(OPTIONS)
        self.assertEqual(aws.call_count, 1)
        self.assertEqual(aws.call_args.args[0][:2], ["eks", "describe-cluster"])

    def test_unexpected_client_pod_stops_before_fetching_secrets(self):
        cluster = "arn:aws:eks:eu-west-1:123456789012:cluster/loreon-pay"
        rds = {"Host": "db.eu-west-1.rds.amazonaws.com", "Port": 3306, "MasterSecret": "secret-arn"}
        pod = {
            "metadata": {"name": setup.CLIENT_POD, "namespace": setup.NAMESPACE},
            "spec": {"containers": [{"name": "client", "image": setup.CLIENT_IMAGE,
                                     "command": ["unexpected"]}]},
            "status": {"conditions": [{"type": "Ready", "status": "True"}]},
        }
        with mock.patch.object(setup, "aws_json", side_effect=[cluster, rds]):
            with mock.patch.object(setup, "run", side_effect=[cluster, json.dumps(pod)]):
                with mock.patch.object(setup, "secret_json") as secret:
                    with mock.patch.object(setup, "staging_password") as password:
                        with self.assertRaisesRegex(RuntimeError, "client pod is not ready"):
                            setup.prepare(OPTIONS)
        secret.assert_not_called()
        password.assert_not_called()

    def test_password_file_config_rejects_newlines_and_requires_verified_tls(self):
        with self.assertRaisesRegex(RuntimeError, "unsupported format"):
            setup.client_config("admin", "bad\npassword", "db.eu-west-1.rds.amazonaws.com", 3306)
        config = setup.client_config("admin", 'quote"slash\\', "db.eu-west-1.rds.amazonaws.com", 3306)
        self.assertIn('password="quote\\"slash\\\\"', config)
        self.assertIn("ssl-ca=/tmp/rds-ca.pem", config)
        self.assertIn("ssl-verify-server-cert", config)

    def test_setup_targets_staging_and_sends_credentials_only_on_stdin(self):
        cluster = "arn:aws:eks:eu-west-1:123456789012:cluster/loreon-pay"
        pod = {
            "metadata": {"name": setup.CLIENT_POD, "namespace": setup.NAMESPACE},
            "spec": {"containers": [{"name": "client", "image": setup.CLIENT_IMAGE,
                                     "command": ["sleep", "7200"]}]},
            "status": {"conditions": [{"type": "Ready", "status": "True"}]},
        }
        rds = {"Host": "db.eu-west-1.rds.amazonaws.com", "Port": 3306, "MasterSecret": "secret-arn"}
        commands = []
        remote_input = {}

        def fake_run(command, *, input_bytes=None):
            commands.append(command)
            if command[:3] == ["kubectl", "config", "current-context"]:
                return cluster
            if command[:3] == ["kubectl", "get", "pod"]:
                return json.dumps(pod)
            if command[:3] == ["kubectl", "exec", "-i"]:
                remote_input["value"] = input_bytes
                return "STAGING_CATALOG_READY\n"
            return ""

        with mock.patch.object(setup, "aws_json", side_effect=[cluster, rds]):
            with mock.patch.object(setup, "run", side_effect=fake_run):
                with mock.patch.object(setup, "secret_json", return_value={
                    "username": "catalog_admin", "password": "admin-secret",
                }):
                    with mock.patch.object(setup, "staging_password", return_value=PASSWORD):
                        with contextlib.redirect_stdout(io.StringIO()):
                            setup.prepare(OPTIONS)

        for command in commands:
            self.assertNotIn(PASSWORD, command)
            self.assertNotIn("admin-secret", command)
        remote = remote_input["value"].decode("utf-8")
        self.assertNotIn("\r\n", remote)
        self.assertNotIn(PASSWORD, remote)
        self.assertNotIn("admin-secret", remote)

        def decoded_sql(filename):
            pattern = r"printf '%s' '([A-Za-z0-9+/=]+)' \| base64 -d > \"\$workdir/" + re.escape(filename) + r"\""
            match = re.search(pattern, remote)
            self.assertIsNotNone(match)
            return base64.b64decode(match.group(1)).decode("utf-8")

        create_user = decoded_sql("create-user.sql")
        sql = decoded_sql("setup.sql")
        self.assertIn("'catalog_staging'@'%'", create_user)
        self.assertIn("CREATE DATABASE IF NOT EXISTS catalogdb_staging_qa", sql)
        self.assertIn("ON catalogdb_staging_qa.*", sql)
        self.assertNotIn("'catalog_user'@'%'", create_user + sql)
        self.assertNotIn("IDENTIFIED BY", sql)


if __name__ == "__main__":
    unittest.main()

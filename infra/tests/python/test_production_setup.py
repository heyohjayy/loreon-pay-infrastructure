"""Offline checks for production credential and catalog isolation."""

import contextlib
import importlib.util
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "infra" / "production" / "kubernetes" / "data"
OPTIONS = SimpleNamespace(profile="loreon-pay", region="eu-west-1", cluster_name="loreon-pay")
CLUSTER = "arn:aws:eks:eu-west-1:123456789012:cluster/loreon-pay"
PASSWORD = "a" * 64


def load_script(name, filename):
    spec = importlib.util.spec_from_file_location(name, DATA / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


catalog = load_script("production_catalog", "initialize-catalog.py")
data_secrets = load_script("production_data_secrets", "initialize-data-secrets.py")
rabbit_admin = load_script("production_rabbit_admin", "initialize-rabbitmq-admin-secret.py")


class ProductionSetupTests(unittest.TestCase):
    def test_catalog_uses_production_rds_and_secret(self):
        rds = {"Host": "db.eu-west-1.rds.amazonaws.com", "Port": 3306, "MasterSecret": "master-arn"}
        pod = {
            "metadata": {"name": "catalog-rds-client", "namespace": "production"},
            "spec": {"containers": [{"name": "client", "image": "mariadb:10.11",
                                     "command": ["sleep", "7200"]}]},
            "status": {"conditions": [{"type": "Ready", "status": "True"}]},
        }
        aws_calls = []
        kubectl_calls = []

        def fake_aws(arguments, options):
            aws_calls.append(arguments)
            return CLUSTER if arguments[:2] == ["eks", "describe-cluster"] else rds

        def fake_run(command, *, input_bytes=None):
            kubectl_calls.append(command)
            if command[:3] == ["kubectl", "config", "current-context"]:
                return CLUSTER
            if command[:3] == ["kubectl", "get", "pod"]:
                return json.dumps(pod)
            if command[:3] == ["kubectl", "exec", "-i"]:
                self.assertIsNotNone(input_bytes)
                return "PRODUCTION_CATALOG_READY\n"
            return ""

        with mock.patch.object(catalog, "aws_json", side_effect=fake_aws):
            with mock.patch.object(catalog, "run", side_effect=fake_run):
                with mock.patch.object(catalog, "secret_json", return_value={
                    "username": "catalog_admin", "password": "test-admin-password",
                }):
                    with mock.patch.object(catalog, "production_password", return_value=PASSWORD) as secret:
                        with contextlib.redirect_stdout(io.StringIO()):
                            catalog.prepare(OPTIONS)

        self.assertIn("loreon-pay-production-catalog", aws_calls[1])
        secret.assert_called_once_with("loreon-pay/production/catalog-db", OPTIONS)
        self.assertEqual((catalog.NAMESPACE, catalog.DATABASE, catalog.USERNAME),
                         ("production", "catalogdb", "catalog_user"))
        for command in kubectl_calls:
            self.assertNotIn(PASSWORD, command)
            self.assertNotIn("test-admin-password", command)
            if "-n" in command:
                self.assertEqual(command[command.index("-n") + 1], "production")

    def test_current_data_passwords_are_preserved_in_production(self):
        calls = []
        values = {name: character * 64 for name, character in zip(data_secrets.SECRET_NAMES, "abcd")}

        def fake_aws(arguments, options):
            calls.append(arguments)
            if arguments[:2] == ["eks", "describe-cluster"]:
                return CLUSTER
            secret_id = arguments[arguments.index("--secret-id") + 1]
            self.assertTrue(secret_id.startswith("loreon-pay/production/"))
            if arguments[:2] == ["secretsmanager", "describe-secret"]:
                return {"Name": secret_id, "VersionIdsToStages": {"v1": ["AWSCURRENT"]}}
            if arguments[:2] == ["secretsmanager", "get-secret-value"]:
                return values[secret_id.rsplit("/", 1)[-1]]
            raise AssertionError("An existing secret must not be overwritten.")

        with mock.patch.object(data_secrets, "aws_json", side_effect=fake_aws):
            with mock.patch.object(data_secrets, "run", return_value=CLUSTER):
                with mock.patch.object(data_secrets, "kube_items") as kubernetes:
                    with contextlib.redirect_stdout(io.StringIO()):
                        data_secrets.initialize(OPTIONS)
        kubernetes.assert_not_called()
        self.assertFalse(any(call[:2] == ["secretsmanager", "put-secret-value"] for call in calls))

    def test_existing_production_volume_blocks_missing_database_password(self):
        writes = []

        def fake_aws(arguments, options):
            if arguments[:2] == ["eks", "describe-cluster"]:
                return CLUSTER
            secret_id = arguments[arguments.index("--secret-id") + 1]
            suffix = secret_id.rsplit("/", 1)[-1]
            if arguments[:2] == ["secretsmanager", "describe-secret"]:
                versions = None if suffix == "orders-db" else {"v1": ["AWSCURRENT"]}
                return {"Name": secret_id, "VersionIdsToStages": versions}
            if arguments[:2] == ["secretsmanager", "get-secret-value"]:
                return PASSWORD
            writes.append(arguments)
            raise AssertionError("A password must not be initialized for existing data.")

        def fake_items(resource):
            if resource == "persistentvolumeclaims":
                return [{"metadata": {"name": "data-orders-db-0"}}]
            return []

        with mock.patch.object(data_secrets, "aws_json", side_effect=fake_aws):
            with mock.patch.object(data_secrets, "run", return_value=CLUSTER):
                with mock.patch.object(data_secrets, "kube_items", side_effect=fake_items):
                    with self.assertRaisesRegex(RuntimeError, "PostgreSQL data exists"):
                        data_secrets.initialize(OPTIONS)
        self.assertEqual(writes, [])

    def test_rabbitmq_admin_secret_is_created_only_in_production(self):
        created = []

        def fake_run(command, input_text=None):
            if command[:3] == ["aws", "eks", "describe-cluster"]:
                return json.dumps({"cluster": {"arn": CLUSTER}})
            if command[:3] == ["kubectl", "config", "current-context"]:
                return CLUSTER
            if command[:3] == ["aws", "secretsmanager", "describe-secret"]:
                self.assertIn("loreon-pay/production/orders-rabbitmq-admin", command)
                return json.dumps({"VersionIdsToStages": {"v1": ["AWSCURRENT"]}})
            if command[:3] == ["aws", "secretsmanager", "get-secret-value"]:
                self.assertIn("loreon-pay/production/orders-rabbitmq-admin", command)
                return json.dumps({"SecretString": PASSWORD})
            if command[:3] == ["kubectl", "get", "pvc"]:
                self.assertEqual(command[command.index("-n") + 1], "production")
                return json.dumps({"items": []})
            if command[:2] == ["kubectl", "get"]:
                self.assertEqual(command[command.index("-n") + 1], "production")
                return ""
            if command[:2] == ["kubectl", "create"]:
                self.assertNotIn(PASSWORD, command)
                created.append(json.loads(input_text))
                return ""
            raise AssertionError(f"Unexpected command: {command[:3]}")

        with mock.patch.object(rabbit_admin, "run", side_effect=fake_run):
            with mock.patch("sys.argv", ["initialize-rabbitmq-admin-secret.py"]):
                with contextlib.redirect_stdout(io.StringIO()):
                    rabbit_admin.main()
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["metadata"]["namespace"], "production")
        self.assertEqual(created[0]["stringData"]["host"], "rabbitmq.production.svc")


if __name__ == "__main__":
    unittest.main()

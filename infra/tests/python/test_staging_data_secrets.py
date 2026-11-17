"""Offline safety checks for staging data-service secret initialization."""

import contextlib
import importlib.util
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "infra" / "staging-qa" / "kubernetes" / "data" / "initialize-data-secrets.py"
spec = importlib.util.spec_from_file_location("staging_data_secrets", SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)

OPTIONS = SimpleNamespace(profile="loreon-pay", region="eu-west-1", cluster_name="loreon-pay")
CLUSTER = "arn:aws:eks:eu-west-1:123456789012:cluster/loreon-pay"
VALUES = {
    "orders-db-admin": "a" * 64,
    "orders-db": "b" * 64,
    "checkout-redis": "c" * 64,
    "orders-rabbitmq": "d" * 64,
}


def objects(*object_names):
    return [{"metadata": {"name": name}} for name in object_names]


def aws_fixture(pending=(), versions_without_current=(), same_postgres=False):
    calls = []
    written_paths = []

    def fake_aws(arguments, options):
        calls.append(arguments)
        if arguments[:2] == ["eks", "describe-cluster"]:
            return CLUSTER
        secret_id = arguments[arguments.index("--secret-id") + 1]
        suffix = secret_id.rsplit("/", 1)[-1]
        if arguments[:2] == ["secretsmanager", "describe-secret"]:
            if suffix in versions_without_current:
                versions = {"v1": ["AWSPREVIOUS"]}
            elif suffix in pending:
                versions = None
            else:
                versions = {"v1": ["AWSCURRENT"]}
            return {"Name": secret_id, "VersionIdsToStages": versions}
        if arguments[:2] == ["secretsmanager", "get-secret-value"]:
            return VALUES["orders-db-admin"] if same_postgres and suffix == "orders-db" else VALUES[suffix]
        if arguments[:2] == ["secretsmanager", "put-secret-value"]:
            file_arg = arguments[arguments.index("--secret-string") + 1]
            if not file_arg.startswith("file://"):
                raise AssertionError("secret was not passed through a file")
            path = Path(file_arg[len("file://"):])
            value = path.read_text(encoding="utf-8")
            if value in arguments:
                raise AssertionError("password appeared in process arguments")
            written_paths.append((path, value))
            return {"VersionId": "v1"}
        raise AssertionError(f"unexpected AWS call: {arguments[:2]}")

    return fake_aws, calls, written_paths


class StagingDataSecretTests(unittest.TestCase):
    def test_kubectl_preflight_reports_which_check_failed(self):
        result = SimpleNamespace(returncode=1, stderr="Unable to connect to the server", stdout="")
        with mock.patch.object(setup.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "statefulsets check failed: Unable to connect"):
                setup.run(["kubectl", "get", "statefulsets", "-n", "staging-qa", "-o", "json"])

    def test_failed_aws_command_does_not_expose_its_output(self):
        result = SimpleNamespace(returncode=1, stderr="sensitive-value", stdout="sensitive-value")
        with mock.patch.object(setup.subprocess, "run", return_value=result):
            with self.assertRaises(RuntimeError) as error:
                setup.run(["aws", "secretsmanager", "get-secret-value"])
        self.assertNotIn("sensitive-value", str(error.exception))

    def test_existing_current_passwords_are_preserved(self):
        fake_aws, calls, _ = aws_fixture()
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items") as kube:
                    with contextlib.redirect_stdout(io.StringIO()):
                        setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))
        kube.assert_not_called()

    def test_previous_version_without_current_is_not_overwritten(self):
        fake_aws, calls, _ = aws_fixture(versions_without_current={"checkout-redis"})
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with self.assertRaisesRegex(RuntimeError, "no current value"):
                    setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))

    def test_existing_postgres_data_blocks_missing_password_initialization(self):
        fake_aws, calls, _ = aws_fixture(pending={"orders-db"})
        resources = {
            "statefulsets": [],
            "persistentvolumeclaims": objects("data-orders-db-0"),
            "pods": [],
            "rabbitmqclusters.rabbitmq.com": [],
            "jobs": [],
        }
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items", side_effect=lambda name: resources[name]):
                    with self.assertRaisesRegex(RuntimeError, "PostgreSQL data exists"):
                        setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))

    def test_existing_redis_workload_blocks_missing_password_initialization(self):
        fake_aws, calls, _ = aws_fixture(pending={"checkout-redis"})
        resources = {
            "statefulsets": objects("checkout-redis"),
            "persistentvolumeclaims": [],
            "pods": [],
            "rabbitmqclusters.rabbitmq.com": [],
            "jobs": [],
        }
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items", side_effect=lambda name: resources[name]):
                    with self.assertRaisesRegex(RuntimeError, "Redis data exists"):
                        setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))

    def test_existing_rabbitmq_setup_blocks_missing_app_password(self):
        fake_aws, calls, _ = aws_fixture(pending={"orders-rabbitmq"})
        resources = {
            "statefulsets": [],
            "persistentvolumeclaims": [],
            "pods": [],
            "rabbitmqclusters.rabbitmq.com": [],
            "jobs": objects("orders-rabbitmq-user-setup"),
        }
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items", side_effect=lambda name: resources[name]):
                    with self.assertRaisesRegex(RuntimeError, "RabbitMQ exists"):
                        setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))

    def test_existing_pod_blocks_missing_password_initialization(self):
        fake_aws, calls, _ = aws_fixture(pending={"orders-db"})
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items", side_effect=lambda name: objects("orders-db-0") if name == "pods" else []):
                    with self.assertRaisesRegex(RuntimeError, "PostgreSQL data exists"):
                        setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))

    def test_new_passwords_are_distinct_private_and_temporary_files_removed(self):
        fake_aws, calls, written_paths = aws_fixture(pending=set(setup.SECRET_NAMES))
        generated = iter(["e" * 64, "f" * 64, "1" * 64, "2" * 64])
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items", return_value=[]):
                    with mock.patch.object(setup.secrets, "token_hex", side_effect=lambda _: next(generated)):
                        with contextlib.redirect_stdout(io.StringIO()) as output:
                            setup.initialize(OPTIONS)
        self.assertEqual(len(written_paths), 4)
        self.assertEqual(len({value for _, value in written_paths}), 4)
        for path, value in written_paths:
            self.assertFalse(path.exists())
            self.assertNotIn(value, output.getvalue())
        self.assertEqual(sum(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls), 4)

    def test_secret_file_is_removed_when_write_fails(self):
        fake_aws, _, written_paths = aws_fixture(pending={"checkout-redis"})

        def failed_write(arguments, options):
            result = fake_aws(arguments, options)
            if arguments[:2] == ["secretsmanager", "put-secret-value"]:
                raise RuntimeError("simulated AWS failure")
            return result

        with mock.patch.object(setup, "aws_json", side_effect=failed_write):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with mock.patch.object(setup, "kube_items", return_value=[]):
                    with self.assertRaisesRegex(RuntimeError, "simulated AWS failure"):
                        setup.initialize(OPTIONS)
        self.assertEqual(len(written_paths), 1)
        self.assertFalse(written_paths[0][0].exists())

    def test_duplicate_postgres_passwords_are_rejected(self):
        fake_aws, calls, _ = aws_fixture(same_postgres=True)
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value=CLUSTER):
                with self.assertRaisesRegex(RuntimeError, "passwords must differ"):
                    setup.initialize(OPTIONS)
        self.assertFalse(any(c[:2] == ["secretsmanager", "put-secret-value"] for c in calls))

    def test_cluster_mismatch_stops_before_secret_access(self):
        fake_aws, calls, _ = aws_fixture()
        with mock.patch.object(setup, "aws_json", side_effect=fake_aws):
            with mock.patch.object(setup, "run", return_value="another-cluster"):
                with self.assertRaisesRegex(RuntimeError, "context does not match"):
                    setup.initialize(OPTIONS)
        self.assertEqual(calls, [["eks", "describe-cluster", "--name", "loreon-pay", "--query", "cluster.arn"]])


if __name__ == "__main__":
    unittest.main()

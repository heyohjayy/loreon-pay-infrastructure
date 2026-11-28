"""Check that CI scans one application's real rendered Kubernetes resources."""

import importlib.util
import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "infra/shared/kubernetes/apps/prepare_service_scan.py"
SPEC = importlib.util.spec_from_file_location("prepare_service_scan", SCRIPT)
scanner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scanner)


class ServiceScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(
            ["kubectl", "kustomize", "infra/production/kubernetes/apps/workloads"],
            cwd=ROOT,
            text=True,
        )
        cls.resources = [doc for doc in yaml.safe_load_all(rendered) if isinstance(doc, dict)]
        cls.resources += scanner.load_resources([
            ROOT / "infra/production/kubernetes/apps/catalog-secret-access.yaml",
            ROOT / "infra/production/kubernetes/apps/application-secret-access.yaml",
        ])

    def test_each_scan_contains_only_its_deployment_and_its_service_account(self):
        for service in ("ui", "catalog", "carts", "checkout", "orders"):
            with self.subTest(service=service):
                selected = scanner.service_resources(service, self.resources)
                names = [(item["kind"], item["metadata"]["name"]) for item in selected]
                self.assertIn(("Deployment", service), names)
                self.assertIn(("Service", service), names)
                self.assertIn(("ServiceAccount", service), names)
                self.assertEqual([name for kind, name in names if kind == "Deployment"], [service])
                deployment = next(item for item in selected if item["kind"] == "Deployment")
                self.assertEqual(deployment["metadata"]["namespace"], "production")
                self.assertIn("@sha256:", deployment["spec"]["template"]["spec"]["containers"][0]["image"])

    def test_image_accounts_match_all_rendered_deployments(self):
        # The same base Deployment is used in all three environments. Keep its
        # runtime IDs aligned with the account created by each service's image.
        services = {"ui": "ui", "catalog": "catalog", "carts": "cart", "checkout": "checkout", "orders": "orders"}
        for environment in ("dev", "staging-qa", "production"):
            rendered = subprocess.check_output(
                ["kubectl", "kustomize", f"infra/{environment}/kubernetes/apps/workloads"],
                cwd=ROOT,
                text=True,
            )
            deployments = {
                item["metadata"]["name"]: item
                for item in yaml.safe_load_all(rendered)
                if isinstance(item, dict) and item.get("kind") == "Deployment"
            }
            for service, directory in services.items():
                with self.subTest(environment=environment, service=service):
                    pod = deployments[service]["spec"]["template"]["spec"]
                    image_recipe = (ROOT / "src" / directory / "Dockerfile").read_text(encoding="utf-8")
                    self.assertIn(f'ENV APPUID={pod["securityContext"]["runAsUser"]}', image_recipe)
                    self.assertIn(f'ENV APPGID={pod["securityContext"]["runAsGroup"]}', image_recipe)
                    self.assertTrue(pod["securityContext"]["runAsNonRoot"])
                    self.assertEqual(str(pod["containers"][0]["resources"]["limits"]["cpu"]), "1")
                    self.assertFalse(pod["automountServiceAccountToken"])

        checkout_recipe = (ROOT / "src/checkout/Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY --chown=appuser:appuser --from=build /usr/src/app/node_modules", checkout_recipe)
        self.assertIn("COPY --chown=appuser:appuser --from=build /usr/src/app/dist", checkout_recipe)

    def test_network_policies_are_selected_for_the_target_service(self):
        ui = scanner.service_resources("ui", self.resources)
        orders = scanner.service_resources("orders", self.resources)
        ui_policies = {item["metadata"]["name"] for item in ui if item["kind"] == "NetworkPolicy"}
        self.assertEqual(ui_policies, {"application-metrics-from-prometheus"})
        names = {item["metadata"]["name"] for item in orders if item["kind"] == "NetworkPolicy"}
        self.assertEqual(names, {
            "application-backends-from-ui",
            "application-metrics-from-prometheus",
            "orders-from-checkout",
        })

    def test_referenced_configuration_is_included_without_other_services(self):
        carts = scanner.service_resources("carts", self.resources)
        orders = scanner.service_resources("orders", self.resources)
        carts_names = {(item["kind"], item["metadata"]["name"]) for item in carts}
        orders_names = {(item["kind"], item["metadata"]["name"]) for item in orders}
        self.assertTrue(any(kind == "ConfigMap" and name.startswith("app-runtime-") for kind, name in carts_names))
        self.assertIn(("SecretProviderClass", "orders-app-secrets"), orders_names)
        self.assertNotIn(("SecretProviderClass", "catalog-app-secrets"), orders_names)

    def test_other_service_changes_do_not_enter_the_ui_scan(self):
        changed = copy.deepcopy(self.resources)
        orders = next(item for item in changed if item.get("kind") == "Deployment" and item["metadata"]["name"] == "orders")
        orders["spec"]["template"]["spec"]["securityContext"]["runAsUser"] = 0
        self.assertEqual(
            scanner.service_resources("ui", self.resources),
            scanner.service_resources("ui", changed),
        )

    def test_policy_in_another_namespace_does_not_enter_the_ui_scan(self):
        policy = {
            "kind": "NetworkPolicy",
            "metadata": {"name": "other-namespace", "namespace": "staging-qa"},
            "spec": {"podSelector": {}},
        }
        selected = scanner.service_resources("ui", self.resources + [policy])
        self.assertNotIn(policy, selected)

    def test_missing_service_account_stops_the_scan(self):
        without_carts = [
            item for item in self.resources
            if not (item.get("kind") == "ServiceAccount" and item.get("metadata", {}).get("name") == "carts")
        ]
        with self.assertRaisesRegex(ValueError, "ServiceAccount production/carts"):
            scanner.service_resources("carts", without_carts)

    def test_command_writes_valid_yaml_for_one_service(self):
        with tempfile.TemporaryDirectory() as directory:
            rendered_path = Path(directory) / "rendered.yaml"
            with rendered_path.open("w", encoding="utf-8") as stream:
                yaml.safe_dump_all(self.resources, stream)
            output = subprocess.check_output(
                [sys.executable, str(SCRIPT), "ui", str(rendered_path)],
                cwd=ROOT,
                text=True,
            )
        selected = [item for item in yaml.safe_load_all(output) if isinstance(item, dict)]
        self.assertEqual([item["metadata"]["name"] for item in selected if item["kind"] == "Deployment"], ["ui"])
        self.assertEqual(
            [item["metadata"]["name"] for item in selected if item["kind"] == "NetworkPolicy"],
            ["application-metrics-from-prometheus"],
        )

    def test_selector_requires_all_label_and_expression_conditions(self):
        selector = {
            "matchLabels": {"part": "app"},
            "matchExpressions": [
                {"key": "name", "operator": "In", "values": ["orders", "carts"]},
                {"key": "environment", "operator": "NotIn", "values": ["dev"]},
                {"key": "name", "operator": "Exists"},
                {"key": "disabled", "operator": "DoesNotExist"},
            ],
        }
        self.assertTrue(scanner.matches_selector(selector, {"part": "app", "name": "orders"}))
        self.assertFalse(scanner.matches_selector(selector, {"part": "app", "name": "ui"}))
        self.assertFalse(scanner.matches_selector(selector, {"part": "app", "name": "orders", "environment": "dev"}))
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            scanner.matches_selector({"matchExpressions": [{"key": "name", "operator": "Unknown"}]}, {})


if __name__ == "__main__":
    unittest.main()

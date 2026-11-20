#!/usr/bin/env python3
"""Create the production orders service login and its RabbitMQ permissions.

The Job mounts the existing broker administrator password from Kubernetes and
the application password from Secrets Manager. No password is printed or sent
as a command-line argument. The management API uses HTTP inside the production cluster.
"""

import base64
import hashlib
import hmac
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener


API = "http://rabbitmq:15672/api"
USER = "orders-app"
RESOURCES = "^(orders-exchange|orders-orders-queue)$"
# Broker management is an internal service; do not send its credentials to a
# proxy inherited from the container's environment.
OPENER = build_opener(ProxyHandler({}))


def password_matches(user, password):
    """Check an existing RabbitMQ password hash without changing the user."""
    algorithms = {
        "rabbit_password_hashing_sha256": hashlib.sha256,
        "rabbit_password_hashing_sha512": hashlib.sha512,
    }
    algorithm = algorithms.get(user.get("hashing_algorithm"))
    if not algorithm:
        return False
    # RabbitMQ stores a four-byte salt followed by the password digest.
    try:
        value = base64.b64decode(user["password_hash"], validate=True)
    except (KeyError, ValueError, TypeError):
        return False
    if len(value) != 4 + algorithm().digest_size:
        return False
    # Compare digests without printing or replacing the existing password.
    return hmac.compare_digest(value[4:], algorithm(value[:4] + password.encode()).digest())


def request(method, path, admin_password, payload=None):
    """Call the broker without including credentials in process arguments."""
    authorization = base64.b64encode(f"rabbitmq-admin:{admin_password}".encode()).decode()
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(API + path, data=data, method=method, headers={
        "Authorization": "Basic " + authorization,
        "Content-Type": "application/json",
    })
    try:
        with OPENER.open(req, timeout=10) as response:
            body = response.read()
            return json.loads(body) if body else {}
    except HTTPError as exc:
        if method == "GET" and exc.code == 404:
            return None
        raise RuntimeError(f"RabbitMQ management request failed (HTTP {exc.code}).") from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError("Could not read the RabbitMQ management response.") from exc


def main():
    # The Job mounts the administrator and application passwords separately.
    admin = Path("/mnt/rabbitmq-admin/password").read_text(encoding="utf-8")
    password = Path("/mnt/rabbitmq-app/rabbitmqpassword").read_text(encoding="utf-8")
    if not admin or not password:
        raise RuntimeError("A RabbitMQ password file is empty.")

    user_path = "/users/" + quote(USER, safe="")
    existing = request("GET", user_path, admin)
    if existing is None:
        # This account has no management or administrator tag.
        request("PUT", user_path, admin, {"password": password, "tags": ""})
    elif existing.get("tags") or not password_matches(existing, password):
        # Do not overwrite an existing account or silently rotate its password.
        raise RuntimeError("The existing RabbitMQ account needs review.")

    # Allow this account to declare, publish to, and consume only the orders
    # exchange and queue in the default virtual host (/).
    permissions_path = "/permissions/" + quote("/", safe="") + "/" + quote(USER, safe="")
    request("PUT", permissions_path, admin, {
        "configure": RESOURCES, "write": RESOURCES, "read": RESOURCES,
    })
    print("Orders RabbitMQ application account ready.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        print(f"RabbitMQ account setup failed: {error}", file=sys.stderr)
        sys.exit(1)

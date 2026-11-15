# Data services

The [dev](dev/) directory contains the development data-service configuration:

| File | Purpose |
| --- | --- |
| [orders-db.yaml](dev/orders-db.yaml) | Defines the development PostgreSQL pod, internal service, persistent storage, and Secrets Manager mounts. |
| [initialize-orders-secrets.py](dev/initialize-orders-secrets.py) | Initializes separate administrator and application passwords in Secrets Manager without printing them. |
| [checkout-redis.yaml](dev/checkout-redis.yaml) | Defines the checkout Redis pod, internal service, persistent storage, and Secrets Manager mount. |
| [initialize-checkout-redis-secret.py](dev/initialize-checkout-redis-secret.py) | Initializes the Redis password in Secrets Manager without printing it. |

The development PostgreSQL and Redis services each use one replica. Production availability requires separate replication and failover configurations.

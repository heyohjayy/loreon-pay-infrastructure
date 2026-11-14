# Data services

The [dev](dev/) directory contains the PostgreSQL configuration for the orders service:

| File | Purpose |
| --- | --- |
| [orders-db.yaml](dev/orders-db.yaml) | Defines the development PostgreSQL pod, internal service, persistent storage, and Secrets Manager mounts. |
| [initialize-orders-secrets.py](dev/initialize-orders-secrets.py) | Initializes separate administrator and application passwords in Secrets Manager without printing them. |

The development database uses one replica. Production availability requires a separate replication and failover configuration.

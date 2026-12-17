# Lab architecture

```mermaid
flowchart LR
  Orders[Orders API :8091] -->|direct baseline / PgBouncer after migration| Pool[PgBouncer :6432]
  Pool --> DB[(Lab PostgreSQL :55433)]
  Worker[Legacy Worker] -->|direct only| DB
  Orders -. optional OTLP .-> Collector[Configured TraceLens OTLP receiver]
  Collector --> Product[Existing TraceLens API + PostgreSQL + UI]
  Product --> Memory[Project-specific Hindsight bank, optional]
```

The Compose project is independent and names its database volume. It never mounts product source, connects to the product DB, runs product migrations, or starts another TraceLens UI/API. Operators provision the Lab project through the existing authenticated TraceLens UI. Sample services use PostgreSQL only and emit optional OpenTelemetry HTTP signals with `service.name` and synthetic markers.

PgBouncer is local demonstration infrastructure configured for transaction pooling. It is not production-hardened: authentication is trust-based on a private local Compose bridge and must not be exposed beyond loopback. Database host ports bind to `127.0.0.1`.

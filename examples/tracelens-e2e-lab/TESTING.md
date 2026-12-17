# Lab testing

From this directory:

```bash
python -m pip install -r requirements.txt pytest httpx
pytest -q
docker compose config --quiet
./scripts/prepare.sh
./scripts/test-app.sh
```

The example tests validate service contract/configuration and require no provider secrets. Compose smoke checks require Docker. TraceLens integration requires a separately running product API, a project provisioned in the correct organization, and optional configured OTLP ingress. Live Hindsight/Groq checks belong to the product's opt-in test paths and are not simulated here. Keep reports under `reports/`; no secrets or customer data belong there.

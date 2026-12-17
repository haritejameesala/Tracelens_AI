"""Small deterministic contracts for the example application; no TraceLens copy."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_orders_api_exposes_health_readiness_and_controlled_failure():
    source = (ROOT / "applications/orders-api/app.py").read_text()
    tree = ast.parse(source)
    routes = {decorator.args[0].value for node in ast.walk(tree)
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
              for decorator in node.decorator_list
              if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
              and decorator.func.attr == "get" and decorator.args
              and isinstance(decorator.args[0], ast.Constant)}
    assert {"/health", "/ready"} <= routes
    assert "ORDERS_FAIL_MODE" in source
    telemetry = (ROOT / "applications/telemetry.py").read_text()
    assert '"service.namespace": "tracelens-e2e-lab"' in telemetry
    assert '"tracelens.synthetic": True' in telemetry


def test_legacy_worker_uses_its_own_direct_database_configuration():
    source = (ROOT / "applications/legacy-worker/worker.py").read_text()
    assert 'os.getenv("DATABASE_URL"' in source
    assert '"database_path": "direct-postgresql"' in source
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "legacy-worker:" in compose and "LAB_WORKER_DATABASE_URL" in compose
    assert "LAB_ORDERS_POOLER_URL" in (ROOT / ".env.example").read_text()

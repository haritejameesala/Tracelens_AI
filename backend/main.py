import logging
from secrets import compare_digest

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api import router
from backend.config import get_settings
from backend.database import engine, get_db

settings = get_settings()
logger = logging.getLogger(__name__)
app = FastAPI(title=settings.app_name, version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(router)

@app.post("/v1/{signal}", tags=["telemetry"])
@app.post("/api/v1/otlp/v1/{signal}", tags=["telemetry"], include_in_schema=False)
async def ingest_otlp(signal: str, request: Request, db: Session = Depends(get_db)) -> dict:
    """Accept and persist OTLP/HTTP JSON exports."""
    from backend.services.otlp import persist_otlp
    try:
        ingest_token = settings.otlp_ingest_token
        if settings.app_env == "production" and ingest_token is None:
            raise HTTPException(status_code=503, detail="OTLP ingest credentials are not configured")
        if ingest_token:
            authorization = request.headers.get("authorization", "")
            scheme, _, supplied = authorization.partition(" ")
            if scheme.lower() != "bearer" or not compare_digest(
                supplied, ingest_token.get_secret_value(),
            ):
                raise HTTPException(status_code=401, detail="Invalid OTLP ingest credentials")
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise HTTPException(status_code=415, detail="OTLP/HTTP JSON requires application/json")
        payload = await request.json()
        if not isinstance(payload, dict):
            raise TypeError("OTLP body must be a JSON object")
        count = persist_otlp(db, payload, signal)
        return {"partialSuccess": {"rejectedSpans": 0, "errorMessage": ""}, "accepted": count}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HTTPException:
        raise
    except (ValueError, TypeError) as exc:
        logger.warning("Rejected OTLP %s payload: %s", signal, exc)
        raise HTTPException(status_code=400, detail=f"Invalid OTLP {signal} payload: {exc}") from exc

# Export server spans over standard OTLP/HTTP when configured. The app remains
# runnable offline and does not fabricate exported telemetry when no collector exists.
if settings.otel_exporter_otlp_endpoint:
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
    if not endpoint.endswith("/v1/traces"):
        endpoint += "/v1/traces"
    provider = TracerProvider(resource=Resource.create({"service.name": "tracelens-api"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="/api/v1/(health|ready)")


@app.get("/api/v1/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "tracelens-api"}


@app.get("/api/v1/ready", tags=["health"])
def readiness() -> dict[str, str]:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ready", "database": "postgresql"}

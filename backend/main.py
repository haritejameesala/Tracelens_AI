import hashlib
import logging

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api import router
from backend.config import get_settings
from backend.database import engine, get_db
from backend.models import OTLPIngestCredential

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
async def ingest_otlp(signal: str, request: Request, db: Session = Depends(get_db)) -> Response:
    """Accept OTLP/HTTP JSON or protobuf exports and persist them as scoped evidence."""
    from backend.services.otlp import persist_otlp
    try:
        authorization = request.headers.get("authorization", "")
        scheme, _, supplied = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied:
            raise HTTPException(status_code=401, detail="OTLP project credential required")
        credential = db.scalar(select(OTLPIngestCredential).where(
            OTLPIngestCredential.token_hash == hashlib.sha256(supplied.encode()).hexdigest(),
            OTLPIngestCredential.revoked_at.is_(None),
            OTLPIngestCredential.expires_at > func.now(),
        ))
        if credential is None:
            raise HTTPException(status_code=401, detail="Invalid OTLP project credential")
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        body = await request.body()
        response_types = {
            "traces": ("opentelemetry.proto.collector.trace.v1.trace_service_pb2",
                       "ExportTraceServiceRequest"),
            "metrics": ("opentelemetry.proto.collector.metrics.v1.metrics_service_pb2",
                        "ExportMetricsServiceRequest"),
            "logs": ("opentelemetry.proto.collector.logs.v1.logs_service_pb2",
                     "ExportLogsServiceRequest"),
        }
        response_names = {"traces": "ExportTraceServiceResponse",
                          "metrics": "ExportMetricsServiceResponse",
                          "logs": "ExportLogsServiceResponse"}
        if signal not in response_types:
            raise HTTPException(status_code=404, detail="Unsupported OTLP signal")
        if content_type == "application/json":
            import json
            payload = json.loads(body)
            response_content_type = "application/json"
        elif content_type in {"application/x-protobuf", "application/protobuf"}:
            from importlib import import_module

            from google.protobuf.json_format import MessageToDict
            from google.protobuf.message import DecodeError
            module_path, request_name = response_types[signal]
            module = import_module(module_path)
            request_message = getattr(module, request_name)()
            try:
                request_message.ParseFromString(body)
            except DecodeError as exc:
                raise ValueError("malformed OTLP protobuf body") from exc
            payload = MessageToDict(request_message, preserving_proto_field_name=False)
            response_message = getattr(module, response_names[signal])()
            response_bytes = response_message.SerializeToString()
            response_content_type = "application/x-protobuf"
        else:
            raise HTTPException(status_code=415, detail="OTLP/HTTP content type must be JSON or protobuf")
        if not isinstance(payload, dict):
            raise TypeError("OTLP body must be a JSON object")
        count = persist_otlp(db, payload, signal, organization_id=credential.organization_id,
                             project_id=credential.project_id)
        if content_type == "application/json":
            return Response(content=json.dumps({"partialSuccess": {}, "accepted": count}),
                            media_type=response_content_type,
                            headers={"X-TraceLens-Accepted": str(count), "X-TraceLens-Rejected": "0"})
        return Response(content=response_bytes, media_type=response_content_type,
                        headers={"X-TraceLens-Accepted": str(count), "X-TraceLens-Rejected": "0"})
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

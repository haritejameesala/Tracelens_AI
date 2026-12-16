import logging
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import exists, func, literal_column, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    ArchitectureEvent,
    AssumptionLifecycleEvent,
    AssumptionSource,
    Component,
    EvidenceRecord,
    Incident,
    IncidentOutcome,
    InvestigationRun,
    OperationalAssumption,
    Organization,
    Project,
    Remediation,
    User,
    VerificationResult,
)
from backend.schemas import (
    ArchitectureEventCreate,
    ArchitectureEventResponse,
    ArchitectureStateResponse,
    AssumptionCreate,
    AssumptionLifecycleResponse,
    AssumptionResponse,
    AssumptionTransitionRequest,
    ComponentCreate,
    ComponentResponse,
    EvidenceCreate,
    EvidenceResponse,
    IncidentCreate,
    IncidentOutcomeCreate,
    IncidentOutcomeResponse,
    IncidentResponse,
    InvestigationCreate,
    InvestigationResponse,
    LoginRequest,
    OrganizationResponse,
    ProjectCreate,
    ProjectResponse,
    RegisterRequest,
    RemediationCreate,
    RemediationResponse,
    TokenResponse,
    VerificationRequest,
    VerificationResponse,
)
from backend.security import current_user, hash_password, issue_token, verify_password
from backend.services.architecture import (
    REMOVED,
    ArchitectureScope,
    append_event,
    current_state,
    state_at,
)
from backend.services.assumptions import (
    create_assumption,
    create_remediation,
    transition_assumption,
)
from backend.services.evidence import record_untrusted_evidence
from backend.services.experience_memory import retain_outcome
from backend.services.investigation import run_investigation
from backend.services.telemetry import query_component_telemetry
from backend.services.verifier import verify_remediation

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)


def _assumption_response(db: Session, assumption: OperationalAssumption) -> AssumptionResponse:
    response = AssumptionResponse.model_validate(assumption)
    sources = list(db.scalars(select(AssumptionSource).where(
        AssumptionSource.assumption_id == assumption.id,
        AssumptionSource.organization_id == assumption.organization_id,
    ).order_by(AssumptionSource.recorded_at, AssumptionSource.id)))
    return response.model_copy(update={"sources": [
        {"id": str(source.id), "evidence_id": str(source.evidence_id) if source.evidence_id else None,
         "incident_id": str(source.incident_id) if source.incident_id else None,
         "source_ref": source.source_ref, "recorded_at": source.recorded_at}
        for source in sources
    ]})


@router.get("/organizations/me", response_model=OrganizationResponse, tags=["organizations"])
def current_organization(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Organization:
    organization = db.get(Organization, user.organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


@router.get("/auth/me", tags=["auth"])
def current_user_profile(user: User = Depends(current_user)) -> dict[str, str]:
    return {"id": str(user.id), "organization_id": str(user.organization_id),
            "email": user.email, "role": user.role}


@router.post("/auth/register", response_model=OrganizationResponse, status_code=201, tags=["auth"])
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> Organization:
    organization = Organization(name=payload.organization_name, slug=payload.organization_slug)
    db.add(organization)
    try:
        db.flush()
        db.add(User(organization_id=organization.id, email=str(payload.email).lower(),
                    password_hash=hash_password(payload.password), role="admin"))
        db.commit()
        db.refresh(organization)
        return organization
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Organization slug is already registered") from exc


@router.post("/auth/login", response_model=TokenResponse, tags=["auth"])
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).join(Organization).where(
        Organization.slug == payload.organization_slug,
        User.email == str(payload.email).lower(),
    ))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid organization, email, or password",
                            headers={"WWW-Authenticate": "Bearer"})
    token, expires = issue_token(user)
    return TokenResponse(access_token=token, expires_in=expires)


@router.post("/projects", response_model=ProjectResponse, status_code=201, tags=["projects"])
def create_project(payload: ProjectCreate, user: User = Depends(current_user),
                   db: Session = Depends(get_db)) -> Project:
    project = Project(organization_id=user.organization_id, name=payload.name, slug=payload.slug)
    db.add(project)
    try:
        db.commit()
        db.refresh(project)
        return project
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project slug already exists in this organization") from exc


@router.get("/projects", response_model=list[ProjectResponse], tags=["projects"])
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[Project]:
    return list(db.scalars(select(Project).where(Project.organization_id == user.organization_id)
                           .order_by(Project.name)))


@router.post("/incidents", response_model=IncidentResponse, status_code=201, tags=["incidents"])
def create_incident(payload: IncidentCreate, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> Incident:
    project = db.scalar(select(Project).where(Project.id == payload.project_id,
                                               Project.organization_id == user.organization_id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    incident = Incident(organization_id=user.organization_id, project_id=project.id,
                        title=payload.title, description=payload.description,
                        occurred_at=payload.occurred_at or datetime.now(timezone.utc))
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


@router.get("/incidents", response_model=list[IncidentResponse], tags=["incidents"])
def list_incidents(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[Incident]:
    return list(db.scalars(select(Incident).where(Incident.organization_id == user.organization_id)
                           .order_by(Incident.created_at.desc()).limit(100)))


def _retain_outcome(db: Session, record: IncidentOutcome) -> None:
    """Attempt external retention after local commit; never lose confirmed resolution."""
    from datetime import datetime, timezone

    from backend.config import get_settings

    if not get_settings().hindsight_api_key:
        record.memory_status = "not_configured"
        record.memory_error = None
        record.memory_attempted_at = datetime.now(timezone.utc)
        db.commit()
        return
    incident = db.get(Incident, record.incident_id)
    component = db.get(Component, record.component_id)
    content = (f"Confirmed incident: {incident.title if incident else record.incident_id}. "
               f"Service: {component.external_id if component else record.component_id}. "
               f"Root cause: {record.root_cause}. Remediation: {record.remediation}. "
               f"Outcome: {record.outcome}. Lessons: {record.lessons}")
    try:
        record.memory_id = retain_outcome(record.organization_id, content, document_id=record.id)
        record.memory_status = "retained"
        record.memory_error = None
    except (httpx.HTTPError, RuntimeError, ValueError, KeyError) as exc:  # provider failure is visible and retryable
        logger.warning("Hindsight outcome retention failed", extra={"outcome_id": str(record.id), "error": str(exc)[:300]})
        record.memory_status = "failed"
        record.memory_error = str(exc)[:1000]
    record.memory_attempted_at = datetime.now(timezone.utc)
    db.commit()


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentOutcomeResponse,
             status_code=201, tags=["incidents"])
def resolve_incident(incident_id: UUID, payload: IncidentOutcomeCreate,
                     user: User = Depends(current_user), db: Session = Depends(get_db)) -> IncidentOutcome:
    incident = db.scalar(select(Incident).where(
        Incident.id == incident_id, Incident.organization_id == user.organization_id
    ).with_for_update())
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if incident.status == "resolved":
        raise HTTPException(status_code=409, detail="Incident is already resolved")
    component = db.scalar(select(Component).where(
        Component.id == payload.component_id, Component.organization_id == user.organization_id,
        Component.project_id == incident.project_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    record = IncidentOutcome(
        organization_id=user.organization_id, project_id=incident.project_id,
        incident_id=incident.id, component_id=component.id, confirmed_by=user.id,
        root_cause=payload.root_cause, remediation=payload.remediation,
        outcome=payload.outcome, lessons=payload.lessons,
        memory_status="pending",
    )
    incident.status = "resolved"
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Incident outcome was already recorded") from exc
    _retain_outcome(db, record)
    db.refresh(record)
    return record


@router.get("/outcomes", response_model=list[IncidentOutcomeResponse], tags=["memory"])
def list_outcomes(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[IncidentOutcome]:
    return list(db.scalars(select(IncidentOutcome).where(
        IncidentOutcome.organization_id == user.organization_id
    ).order_by(IncidentOutcome.confirmed_at.desc()).limit(200)))


@router.post("/outcomes/{outcome_id}/retain", response_model=IncidentOutcomeResponse, tags=["memory"])
def retry_outcome_retention(outcome_id: UUID, user: User = Depends(current_user),
                            db: Session = Depends(get_db)) -> IncidentOutcome:
    record = db.scalar(select(IncidentOutcome).where(
        IncidentOutcome.id == outcome_id, IncidentOutcome.organization_id == user.organization_id
    ).with_for_update())
    if record is None:
        raise HTTPException(status_code=404, detail="Outcome not found")
    if record.memory_status == "retained":
        return record
    _retain_outcome(db, record)
    db.refresh(record)
    return record


@router.post("/memory/recall", tags=["memory"])
def recall_memory(payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    from backend.services.experience_memory import recall_experiences, recall_local_experiences
    query = str(payload.get("query", "")).strip()
    if not query or len(query) > 1000:
        raise HTTPException(status_code=422, detail="query must contain 1–1000 characters")
    local = recall_local_experiences(db, user.organization_id, query)
    try:
        memories = recall_experiences(user.organization_id, query)
        return {"status": "connected" if memories else "connected_empty", "memories": memories + local}
    except RuntimeError:
        return {"status": "local_only" if local else "not_configured", "memories": local}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("Hindsight recall failed", extra={"organization_id": str(user.organization_id), "error": str(exc)[:300]})
        return {"status": "unavailable_local" if local else "unavailable", "memories": local}


@router.post("/components", response_model=ComponentResponse, status_code=201, tags=["components"])
def create_component(payload: ComponentCreate, user: User = Depends(current_user),
                     db: Session = Depends(get_db)) -> Component:
    project = db.scalar(select(Project).where(Project.id == payload.project_id,
                                               Project.organization_id == user.organization_id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    component = Component(organization_id=user.organization_id, **payload.model_dump())
    db.add(component)
    try:
        db.commit()
        db.refresh(component)
        return component
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Component identifier already exists in this project") from exc


@router.get("/components", response_model=list[ComponentResponse], tags=["components"])
def list_components(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[Component]:
    return list(db.scalars(select(Component).where(Component.organization_id == user.organization_id)
                           .order_by(Component.name)))


@router.post("/evidence", response_model=EvidenceResponse, status_code=201, tags=["evidence"])
def create_evidence(payload: EvidenceCreate, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> EvidenceRecord:
    if payload.incident_id and db.scalar(select(Incident.id).where(
            Incident.id == payload.incident_id, Incident.organization_id == user.organization_id)) is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if payload.component_id and db.scalar(select(Component.id).where(
            Component.id == payload.component_id, Component.organization_id == user.organization_id)) is None:
        raise HTTPException(status_code=404, detail="Component not found")
    record = record_untrusted_evidence(
        db, organization_id=user.organization_id,
        component_id=payload.component_id, provider=payload.provider,
        source_ref=payload.source_ref, evidence_type=payload.evidence_type,
        payload=payload.payload, observed_at=payload.observed_at,
        authority=payload.authority, environment=payload.environment, region=payload.region,
        incident_id=payload.incident_id,
    )
    db.commit()
    db.refresh(record)
    return record


@router.get("/evidence", response_model=list[EvidenceResponse], tags=["evidence"])
def list_evidence(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[EvidenceRecord]:
    return list(db.scalars(select(EvidenceRecord).where(EvidenceRecord.organization_id == user.organization_id)
                           .order_by(EvidenceRecord.observed_at.desc()).limit(200)))


@router.post("/architecture/events", response_model=ArchitectureEventResponse,
             status_code=201, tags=["architecture"])
def create_architecture_event(payload: ArchitectureEventCreate,
                              user: User = Depends(current_user),
                              db: Session = Depends(get_db)) -> ArchitectureEvent:
    event = append_event(
        db, organization_id=user.organization_id, project_id=payload.project_id,
        component_id=payload.component_id,
        scope=ArchitectureScope(payload.environment, payload.region),
        event_kind=payload.event_kind, valid_from=payload.valid_from,
        evidence_id=payload.evidence_id, actor_user_id=user.id,
        attribute_path=payload.attribute_path, value=payload.value,
        related_component_id=payload.related_component_id,
        identity_value=payload.identity_value,
        supersedes_event_id=payload.supersedes_event_id, note=payload.note,
    )
    db.commit()
    db.refresh(event)
    return event


def _state_response(state) -> ArchitectureStateResponse:
    return ArchitectureStateResponse(
        component_id=state.component_id, environment=state.scope.environment,
        region=state.scope.region, valid_time=state.valid_time, known_at=state.known_at,
        attributes={key: item.value for key, item in state.attributes.items() if item.value is not REMOVED},
        dependencies=[component_id for component_id, item in state.dependencies.items() if item.value is True],
        identity=state.identity.value if state.identity else None,
        conflicts=state.conflicts, event_ids=state.event_ids,
    )


@router.get("/architecture/components/{component_id}/state",
            response_model=ArchitectureStateResponse, tags=["architecture"])
def architecture_state(
    component_id: UUID,
    environment: str = Query(min_length=1, max_length=100),
    region: str | None = Query(default=None, max_length=100),
    valid_time: datetime | None = None,
    known_at: datetime | None = None,
    user: User = Depends(current_user), db: Session = Depends(get_db),
) -> ArchitectureStateResponse:
    scope = ArchitectureScope(environment=environment, region=region)
    if any(value is not None and (value.tzinfo is None or value.utcoffset() is None)
           for value in (valid_time, known_at)):
        raise HTTPException(status_code=422, detail="Architecture query times must include a timezone")
    if valid_time is None and known_at is None:
        result = current_state(db, organization_id=user.organization_id,
                               component_id=component_id, scope=scope)
    else:
        now = db.scalar(select(func.clock_timestamp())) or datetime.now(timezone.utc)
        result = state_at(db, organization_id=user.organization_id,
                          component_id=component_id, scope=scope,
                          valid_time=valid_time or now, known_at=known_at or now)
    return _state_response(result)


@router.get("/architecture/components/{component_id}/events",
            response_model=list[ArchitectureEventResponse], tags=["architecture"])
def list_architecture_events(
    component_id: UUID, environment: str = Query(min_length=1, max_length=100),
    region: str | None = None, user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ArchitectureEvent]:
    component = db.scalar(select(Component).where(
        Component.id == component_id, Component.organization_id == user.organization_id
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    query = select(ArchitectureEvent).where(
        ArchitectureEvent.organization_id == user.organization_id,
        ArchitectureEvent.component_id == component_id,
        ArchitectureEvent.environment == environment,
        ArchitectureEvent.region.is_(None) if region is None else ArchitectureEvent.region == region,
    ).order_by(ArchitectureEvent.valid_from, ArchitectureEvent.sequence_no)
    return list(db.scalars(query))


@router.post("/remediations", response_model=RemediationResponse,
             status_code=201, tags=["remediations"])
def create_remediation_api(payload: RemediationCreate,
                           user: User = Depends(current_user),
                           db: Session = Depends(get_db)) -> Remediation:
    remediation = create_remediation(
        db, organization_id=user.organization_id, project_id=payload.project_id,
        title=payload.title, strategy=payload.strategy,
        root_cause_confidence=payload.root_cause_confidence,
        historical_success_rate=payload.historical_success_rate,
    )
    db.commit()
    db.refresh(remediation)
    return remediation


@router.get("/remediations/search", response_model=list[RemediationResponse], tags=["remediations"])
def search_remediations(
    project_id: UUID,
    component_id: UUID,
    environment: str = Query(min_length=1, max_length=100),
    region: str | None = Query(default=None, max_length=100),
    q: str = Query(default="", max_length=300),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[Remediation]:
    """Find historical strategies scoped to this tenant, project and service.

    Search only proposes historical candidates; callers must run deterministic
    verification before showing a strategy as applicable.
    """
    component = db.scalar(select(Component.id).where(
        Component.id == component_id,
        Component.project_id == project_id,
        Component.organization_id == user.organization_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")

    query = select(Remediation).where(
        Remediation.organization_id == user.organization_id,
        Remediation.project_id == project_id,
        exists(select(OperationalAssumption.id).where(
            OperationalAssumption.organization_id == user.organization_id,
            OperationalAssumption.remediation_id == Remediation.id,
            OperationalAssumption.component_id == component_id,
            OperationalAssumption.environment == environment,
            OperationalAssumption.region.is_(None) if region is None
            else OperationalAssumption.region == region,
        )),
    )
    search_text = q.strip()
    if search_text:
        document = func.to_tsvector(
            literal_column("'english'::regconfig"),
            Remediation.title + literal_column("' '") + Remediation.strategy,
        )
        terms = func.websearch_to_tsquery("english", search_text)
        query = query.where(document.op("@@")(terms)).order_by(
            func.ts_rank(document, terms).desc(), Remediation.created_at.desc()
        )
    else:
        query = query.order_by(Remediation.created_at.desc())
    return list(db.scalars(query.limit(limit)))


@router.post("/remediations/{remediation_id}/preconditions",
             response_model=AssumptionResponse, status_code=201, tags=["remediations"])
def create_precondition(remediation_id: UUID, payload: AssumptionCreate,
                         user: User = Depends(current_user),
                         db: Session = Depends(get_db)) -> AssumptionResponse:
    assumption = create_assumption(
        db, organization_id=user.organization_id, actor=user,
        remediation_id=remediation_id, **payload.model_dump(),
    )
    db.commit()
    db.refresh(assumption)
    return _assumption_response(db, assumption)


@router.get("/remediations/{remediation_id}/preconditions",
            response_model=list[AssumptionResponse], tags=["remediations"])
def list_preconditions(remediation_id: UUID, component_id: UUID,
                       user: User = Depends(current_user),
                       db: Session = Depends(get_db)) -> list[AssumptionResponse]:
    remediation = db.scalar(select(Remediation.id).where(
        Remediation.id == remediation_id, Remediation.organization_id == user.organization_id
    ))
    if remediation is None:
        raise HTTPException(status_code=404, detail="Remediation not found")
    assumptions = list(db.scalars(select(OperationalAssumption).where(
        OperationalAssumption.organization_id == user.organization_id,
        OperationalAssumption.remediation_id == remediation_id,
        OperationalAssumption.component_id == component_id,
    ).order_by(OperationalAssumption.created_at, OperationalAssumption.id)))
    return [_assumption_response(db, assumption) for assumption in assumptions]


@router.post("/assumptions/{assumption_id}/lifecycle",
             response_model=AssumptionResponse, tags=["assumptions"])
def transition_precondition(assumption_id: UUID, payload: AssumptionTransitionRequest,
                            user: User = Depends(current_user),
                            db: Session = Depends(get_db)) -> AssumptionResponse:
    assumption = transition_assumption(
        db, organization_id=user.organization_id, assumption_id=assumption_id,
        actor=user, to_status=payload.to_status, reason=payload.reason,
    )
    db.commit()
    db.refresh(assumption)
    return _assumption_response(db, assumption)


@router.get("/assumptions/{assumption_id}/lifecycle",
            response_model=list[AssumptionLifecycleResponse], tags=["assumptions"])
def assumption_lifecycle(assumption_id: UUID, user: User = Depends(current_user),
                         db: Session = Depends(get_db)) -> list[AssumptionLifecycleEvent]:
    assumption = db.scalar(select(OperationalAssumption.id).where(
        OperationalAssumption.id == assumption_id,
        OperationalAssumption.organization_id == user.organization_id,
    ))
    if assumption is None:
        raise HTTPException(status_code=404, detail="Assumption not found")
    return list(db.scalars(select(AssumptionLifecycleEvent).where(
        AssumptionLifecycleEvent.assumption_id == assumption_id,
        AssumptionLifecycleEvent.organization_id == user.organization_id,
    ).order_by(AssumptionLifecycleEvent.recorded_at, AssumptionLifecycleEvent.id)))


@router.post("/verification", response_model=VerificationResponse,
             status_code=201, tags=["verification"])
def verify_api(payload: VerificationRequest, user: User = Depends(current_user),
               db: Session = Depends(get_db)) -> VerificationResult:
    result = verify_remediation(
        db, organization_id=user.organization_id, actor=user,
        remediation_id=payload.remediation_id, component_id=payload.component_id,
        environment=payload.environment, region=payload.region,
        incident_id=payload.incident_id, valid_time=payload.valid_time,
        known_at=payload.known_at,
    )
    db.commit()
    db.refresh(result)
    return result


@router.get("/verification/{verification_id}", response_model=VerificationResponse,
            tags=["verification"])
def get_verification(verification_id: UUID, user: User = Depends(current_user),
                     db: Session = Depends(get_db)) -> VerificationResult:
    result = db.scalar(select(VerificationResult).where(
        VerificationResult.id == verification_id,
        VerificationResult.organization_id == user.organization_id,
    ))
    if result is None:
        raise HTTPException(status_code=404, detail="Verification result not found")
    return result


@router.post("/incidents/{incident_id}/investigations", response_model=InvestigationResponse,
             status_code=201, tags=["investigations"])
def investigate_incident(incident_id: UUID, payload: InvestigationCreate,
                         user: User = Depends(current_user),
                         db: Session = Depends(get_db)) -> InvestigationRun:
    incident = db.scalar(select(Incident).where(
        Incident.id == incident_id, Incident.organization_id == user.organization_id,
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    component = db.scalar(select(Component.id).where(
        Component.id == payload.component_id,
        Component.organization_id == user.organization_id,
        Component.project_id == incident.project_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    try:
        report = run_investigation(
            db=db, organization_id=user.organization_id, actor=user,
            incident_id=incident_id, component_id=payload.component_id,
            environment=payload.environment, region=payload.region, query=payload.query,
        )
        run = InvestigationRun(
            organization_id=user.organization_id, project_id=incident.project_id,
            incident_id=incident_id, component_id=payload.component_id,
            actor_user_id=user.id, status="completed", report=report,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Incident investigation failed", extra={
            "organization_id": str(user.organization_id), "incident_id": str(incident_id),
            "component_id": str(payload.component_id),
        })
        raise HTTPException(status_code=503, detail="Investigation could not be completed") from exc


@router.get("/incidents/{incident_id}/investigations", response_model=list[InvestigationResponse],
            tags=["investigations"])
def list_investigations(incident_id: UUID, user: User = Depends(current_user),
                        db: Session = Depends(get_db)) -> list[InvestigationRun]:
    if db.scalar(select(Incident.id).where(
        Incident.id == incident_id, Incident.organization_id == user.organization_id,
    )) is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return list(db.scalars(select(InvestigationRun).where(
        InvestigationRun.organization_id == user.organization_id,
        InvestigationRun.incident_id == incident_id,
    ).order_by(InvestigationRun.created_at.desc()).limit(50)))


@router.get("/investigations/{investigation_id}", response_model=InvestigationResponse,
            tags=["investigations"])
def get_investigation(investigation_id: UUID, user: User = Depends(current_user),
                      db: Session = Depends(get_db)) -> InvestigationRun:
    run = db.scalar(select(InvestigationRun).where(
        InvestigationRun.id == investigation_id,
        InvestigationRun.organization_id == user.organization_id,
    ))
    if run is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return run


@router.get("/telemetry/components/{component_id}", tags=["telemetry"])
def component_telemetry(
    component_id: UUID,
    start: datetime | None = None,
    end: datetime | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    component = db.scalar(select(Component).where(
        Component.id == component_id, Component.organization_id == user.organization_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    try:
        return query_component_telemetry(
            organization_id=user.organization_id, component=component, start=start, end=end,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

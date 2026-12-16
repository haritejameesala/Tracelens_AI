from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Component, EvidenceRecord, Incident, Organization, Project, User
from backend.schemas import (
    ComponentCreate,
    ComponentResponse,
    EvidenceCreate,
    EvidenceResponse,
    IncidentCreate,
    IncidentResponse,
    LoginRequest,
    OrganizationResponse,
    ProjectCreate,
    ProjectResponse,
    RegisterRequest,
    TokenResponse,
)
from backend.security import current_user, hash_password, issue_token, verify_password

router = APIRouter(prefix="/api/v1")


@router.get("/organizations/me", response_model=OrganizationResponse, tags=["organizations"])
def current_organization(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Organization:
    organization = db.get(Organization, user.organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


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
    record = EvidenceRecord(organization_id=user.organization_id, **payload.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/evidence", response_model=list[EvidenceResponse], tags=["evidence"])
def list_evidence(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[EvidenceRecord]:
    return list(db.scalars(select(EvidenceRecord).where(EvidenceRecord.organization_id == user.organization_id)
                           .order_by(EvidenceRecord.observed_at.desc()).limit(200)))

import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import exists, func, literal_column, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    Alert,
    AlertIngestKey,
    ArchitectureEvent,
    AssumptionLifecycleEvent,
    AssumptionSource,
    Component,
    EvidenceRecord,
    FollowUp,
    Incident,
    IncidentOutcome,
    InvestigationJob,
    InvestigationRun,
    OperationalAssumption,
    Organization,
    OTLPIngestCredential,
    OTLPIngestCredentialTrustEvent,
    Project,
    ProjectInvitation,
    ProjectMembership,
    Remediation,
    User,
    VerificationResult,
)
from backend.schemas import (
    AlertIngestCreate,
    AlertIngestKeyCreate,
    AlertIngestKeyResponse,
    AlertIngestKeySummary,
    AlertResponse,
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
    FollowUpCreate,
    FollowUpResponse,
    FollowUpUpdate,
    IncidentCreate,
    IncidentOutcomeCreate,
    IncidentOutcomeResponse,
    IncidentResponse,
    InvestigationCreate,
    InvestigationJobResponse,
    InvestigationResponse,
    LoginRequest,
    OrganizationMemberResponse,
    OrganizationResponse,
    OrganizationUpdate,
    OTLPIngestCredentialCreate,
    OTLPIngestCredentialResponse,
    OTLPIngestCredentialSummary,
    OTLPIngestCredentialTrustReview,
    ProjectCreate,
    ProjectInvitationAccept,
    ProjectInvitationCreate,
    ProjectInvitationResponse,
    ProjectInvitationSummary,
    ProjectMembershipResponse,
    ProjectMembershipUpdate,
    ProjectResponse,
    ProjectUpdate,
    RegisterRequest,
    RemediationCreate,
    RemediationResponse,
    SimulationInvestigationCreate,
    TokenResponse,
    VerificationRequest,
    VerificationResponse,
)
from backend.security import current_user, hash_password, issue_token, verify_password
from backend.services.analytics import project_analytics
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
from backend.services.authorization import project_role, require_project_role, visible_project_ids
from backend.services.evidence import record_untrusted_evidence
from backend.services.experience_memory import retain_outcome
from backend.services.investigation import run_investigation
from backend.services.simulation import run_controlled_adversarial
from backend.services.telemetry import query_component_telemetry
from backend.services.verifier import verify_remediation

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)
alert_bearer = HTTPBearer(auto_error=False)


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


@router.put("/organizations/me", response_model=OrganizationResponse, tags=["organizations"])
def update_organization(payload: OrganizationUpdate, user: User = Depends(current_user),
                        db: Session = Depends(get_db)) -> Organization:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Organization administrator role required")
    organization = db.scalar(select(Organization).where(Organization.id == user.organization_id).with_for_update())
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    organization.name = payload.name
    organization.slug = payload.slug
    try:
        db.commit()
        db.refresh(organization)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Organization slug already registered") from exc
    return organization


@router.get("/organizations/members", response_model=list[OrganizationMemberResponse], tags=["team"])
def list_organization_members(user: User = Depends(current_user),
                              db: Session = Depends(get_db)) -> list[OrganizationMemberResponse]:
    users = list(db.scalars(select(User).where(User.organization_id == user.organization_id)
                            .order_by(User.email)))
    memberships = db.execute(select(ProjectMembership, Project.name).join(
        Project, Project.id == ProjectMembership.project_id,
    ).where(ProjectMembership.organization_id == user.organization_id,
             ProjectMembership.user_id.in_([member.id for member in users]))
        .order_by(Project.name, ProjectMembership.user_id)) if users else []
    by_user: dict[UUID, list[ProjectMembershipResponse]] = {member.id: [] for member in users}
    for membership, project_name in memberships:
        by_user[membership.user_id].append(ProjectMembershipResponse(
            user_id=membership.user_id, email=next(m.email for m in users if m.id == membership.user_id),
            project_id=membership.project_id, role=membership.role, project_name=project_name,
        ))
    return [OrganizationMemberResponse(
        user_id=member.id, email=member.email, organization_role=member.role,
        project_memberships=by_user[member.id],
    ) for member in users]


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
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Organization administrator role required")
    project = Project(organization_id=user.organization_id, name=payload.name, slug=payload.slug)
    db.add(project)
    try:
        db.flush()
        db.add(ProjectMembership(organization_id=user.organization_id, project_id=project.id,
                                 user_id=user.id, role="project_admin"))
        db.commit()
        db.refresh(project)
        return project
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project slug already exists in this organization") from exc


@router.get("/projects", response_model=list[ProjectResponse], tags=["projects"])
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[ProjectResponse]:
    visible_ids = visible_project_ids(db, user)
    rows = db.execute(select(Project, ProjectMembership.role).outerjoin(
        ProjectMembership, (ProjectMembership.project_id == Project.id)
        & (ProjectMembership.user_id == user.id)
        & (ProjectMembership.organization_id == user.organization_id),
    ).where(Project.organization_id == user.organization_id, Project.id.in_(visible_ids))
        .order_by(Project.name, Project.id))
    return [ProjectResponse.model_validate(project).model_copy(update={
        "membership_role": "organization_admin" if user.role == "admin" else membership_role,
    }) for project, membership_role in rows]


@router.put("/projects/{project_id}", response_model=ProjectResponse, tags=["projects"])
def update_project(project_id: UUID, payload: ProjectUpdate, user: User = Depends(current_user),
                   db: Session = Depends(get_db)) -> ProjectResponse:
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.organization_id == user.organization_id,
    ).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    role = require_project_role(db, user, project_id, "project_admin")
    project.name = payload.name.strip()
    project.slug = payload.slug
    try:
        db.commit()
        db.refresh(project)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project slug already exists in this organization") from exc
    return ProjectResponse.model_validate(project).model_copy(update={"membership_role": role})


@router.get("/projects/{project_id}/members", response_model=list[ProjectMembershipResponse], tags=["team"])
def list_project_members(project_id: UUID, user: User = Depends(current_user),
                         db: Session = Depends(get_db)) -> list[ProjectMembershipResponse]:
    require_project_role(db, user, project_id, "project_admin")
    rows = db.execute(select(ProjectMembership, User.email).join(User, User.id == ProjectMembership.user_id)
                      .where(ProjectMembership.organization_id == user.organization_id,
                             ProjectMembership.project_id == project_id)
                      .order_by(User.email))
    return [ProjectMembershipResponse(user_id=m.user_id, email=email, project_id=project_id, role=m.role)
            for m, email in rows]


@router.patch("/projects/{project_id}/members/{member_user_id}",
              response_model=ProjectMembershipResponse, tags=["team"])
def update_project_member(project_id: UUID, member_user_id: UUID, payload: ProjectMembershipUpdate,
                          user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProjectMembershipResponse:
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.organization_id == user.organization_id,
    ).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    require_project_role(db, user, project_id, "project_admin")
    membership = db.scalar(select(ProjectMembership).where(
        ProjectMembership.organization_id == user.organization_id,
        ProjectMembership.project_id == project_id,
        ProjectMembership.user_id == member_user_id,
    ).with_for_update())
    target = db.scalar(select(User).where(User.id == member_user_id,
                                          User.organization_id == user.organization_id))
    if membership is None or target is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    if membership.role == "project_admin" and payload.role != "project_admin":
        admins = db.scalar(select(func.count()).select_from(ProjectMembership).where(
            ProjectMembership.organization_id == user.organization_id,
            ProjectMembership.project_id == project_id,
            ProjectMembership.role == "project_admin",
        )) or 0
        org_admin_exists = db.scalar(select(User.id).where(
            User.organization_id == user.organization_id, User.role == "admin",
        ).limit(1))
        if admins <= 1 and org_admin_exists is None:
            raise HTTPException(status_code=409, detail="Cannot demote the last project administrator")
    membership.role = payload.role
    db.commit()
    return ProjectMembershipResponse(user_id=target.id, email=target.email,
                                     project_id=project_id, role=membership.role)


@router.delete("/projects/{project_id}/members/{member_user_id}", status_code=204, tags=["team"])
def remove_project_member(project_id: UUID, member_user_id: UUID, user: User = Depends(current_user),
                          db: Session = Depends(get_db)) -> None:
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.organization_id == user.organization_id,
    ).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    require_project_role(db, user, project_id, "project_admin")
    membership = db.scalar(select(ProjectMembership).where(
        ProjectMembership.organization_id == user.organization_id,
        ProjectMembership.project_id == project_id,
        ProjectMembership.user_id == member_user_id,
    ).with_for_update())
    target = db.scalar(select(User).where(User.id == member_user_id,
                                          User.organization_id == user.organization_id))
    if membership is None or target is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    if membership.role == "project_admin":
        admins = db.scalar(select(func.count()).select_from(ProjectMembership).where(
            ProjectMembership.organization_id == user.organization_id,
            ProjectMembership.project_id == project_id,
            ProjectMembership.role == "project_admin",
        )) or 0
        org_admin_exists = db.scalar(select(User.id).where(
            User.organization_id == user.organization_id, User.role == "admin",
        ).limit(1))
        if admins <= 1 and org_admin_exists is None:
            raise HTTPException(status_code=409, detail="Cannot remove the last project administrator")
    db.delete(membership)
    db.commit()


@router.post("/projects/{project_id}/invitations", response_model=ProjectInvitationResponse,
             status_code=201, tags=["team"])
def create_project_invitation(project_id: UUID, payload: ProjectInvitationCreate,
                              user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    # Serialize invitation creation per project so concurrent requests cannot both
    # pass the active-invitation check for the same email.
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.organization_id == user.organization_id,
    ).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    require_project_role(db, user, project_id, "project_admin")
    if payload.project_id != project_id:
        raise HTTPException(status_code=422, detail="Invitation project does not match route")
    if db.scalar(select(ProjectInvitation.id).where(
        ProjectInvitation.project_id == project_id, ProjectInvitation.email == str(payload.email).lower(),
        ProjectInvitation.accepted_at.is_(None), ProjectInvitation.revoked_at.is_(None),
        ProjectInvitation.expires_at > datetime.now(timezone.utc),
    )):
        raise HTTPException(status_code=409, detail="An active invitation already exists for this email")
    token = secrets.token_urlsafe(36)
    invitation = ProjectInvitation(
        organization_id=user.organization_id, project_id=project_id,
        email=str(payload.email).lower(), role=payload.role,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=7),
        created_by=user.id,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    # The token is returned once for delivery by an organization's approved channel.
    return {"id": invitation.id, "email": invitation.email, "role": invitation.role,
            "project_id": project_id, "invitation_token": token, "expires_at": invitation.expires_at}


@router.get("/projects/{project_id}/invitations", response_model=list[ProjectInvitationSummary], tags=["team"])
def list_project_invitations(project_id: UUID, user: User = Depends(current_user),
                             db: Session = Depends(get_db)) -> list[dict]:
    require_project_role(db, user, project_id, "project_admin")
    rows = db.scalars(select(ProjectInvitation).where(
        ProjectInvitation.organization_id == user.organization_id,
        ProjectInvitation.project_id == project_id,
    ).order_by(ProjectInvitation.created_at.desc()))
    now = datetime.now(timezone.utc)
    results = []
    for row in rows:
        status = ("revoked" if row.revoked_at else "accepted" if row.accepted_at
                  else "expired" if row.expires_at <= now else "pending")
        results.append({"id": row.id, "organization_id": row.organization_id,
                        "project_id": row.project_id, "email": row.email, "role": row.role,
                        "expires_at": row.expires_at, "accepted_at": row.accepted_at,
                        "revoked_at": row.revoked_at, "created_at": row.created_at,
                        "status": status})
    return results


@router.delete("/projects/{project_id}/invitations/{invitation_id}", status_code=204, tags=["team"])
def revoke_project_invitation(project_id: UUID, invitation_id: UUID,
                              user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    require_project_role(db, user, project_id, "project_admin")
    invitation = db.scalar(select(ProjectInvitation).where(
        ProjectInvitation.id == invitation_id,
        ProjectInvitation.organization_id == user.organization_id,
        ProjectInvitation.project_id == project_id,
    ).with_for_update())
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invitation.accepted_at is not None or invitation.revoked_at is not None \
            or invitation.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="Only pending invitations can be revoked")
    invitation.revoked_at = datetime.now(timezone.utc)
    db.commit()


@router.post("/invitations/accept", status_code=204, tags=["team"])
def accept_project_invitation(payload: ProjectInvitationAccept, db: Session = Depends(get_db)) -> None:
    token_hash = hashlib.sha256(payload.invitation_token.encode()).hexdigest()
    invitation = db.scalar(select(ProjectInvitation).where(
        ProjectInvitation.token_hash == token_hash,
        ProjectInvitation.accepted_at.is_(None),
        ProjectInvitation.revoked_at.is_(None),
        ProjectInvitation.expires_at > datetime.now(timezone.utc),
    ).with_for_update())
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation is invalid, expired, or already accepted")
    user = db.scalar(select(User).where(User.organization_id == invitation.organization_id,
                                        User.email == invitation.email).with_for_update())
    if user is None:
        user = User(organization_id=invitation.organization_id, email=invitation.email,
                    password_hash=hash_password(payload.password), role="member")
        db.add(user)
        db.flush()
    membership = ProjectMembership(organization_id=invitation.organization_id,
                                   project_id=invitation.project_id, user_id=user.id,
                                   role=invitation.role)
    db.add(membership)
    invitation.accepted_at = datetime.now(timezone.utc)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="User already has access to this project") from exc


@router.post("/alert-ingest-keys", response_model=AlertIngestKeyResponse,
             status_code=201, tags=["alerts"])
def create_alert_ingest_key(payload: AlertIngestKeyCreate, user: User = Depends(current_user),
                            db: Session = Depends(get_db)) -> dict:
    require_project_role(db, user, payload.project_id, "project_admin")
    raw_key = "tl_alert_" + secrets.token_urlsafe(36)
    record = AlertIngestKey(organization_id=user.organization_id, project_id=payload.project_id,
                            name=payload.name, key_hash=hashlib.sha256(raw_key.encode()).hexdigest(),
                            created_by=user.id)
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An ingest key with this name already exists") from exc
    return {"id": record.id, "project_id": record.project_id, "name": record.name,
            "ingest_key": raw_key, "created_at": record.created_at}


@router.get("/alert-ingest-keys", response_model=list[AlertIngestKeySummary], tags=["alerts"])
def list_alert_ingest_keys(project_id: UUID = Query(...), user: User = Depends(current_user),
                           db: Session = Depends(get_db)) -> list[dict]:
    require_project_role(db, user, project_id, "project_admin")
    rows = db.scalars(select(AlertIngestKey).where(
        AlertIngestKey.organization_id == user.organization_id,
        AlertIngestKey.project_id == project_id,
    ).order_by(AlertIngestKey.created_at.desc()))
    return [{"id": row.id, "project_id": row.project_id, "name": row.name,
             "created_at": row.created_at, "created_by": row.created_by,
             "revoked_at": row.revoked_at, "status": "revoked" if row.revoked_at else "active"}
            for row in rows]


@router.post("/otlp-ingest-credentials", response_model=OTLPIngestCredentialResponse,
             status_code=201, tags=["telemetry"])
def create_otlp_credential(payload: OTLPIngestCredentialCreate, user: User = Depends(current_user),
                           db: Session = Depends(get_db)) -> dict:
    require_project_role(db, user, payload.project_id, "project_admin")
    raw = "tl_otlp_" + secrets.token_urlsafe(36)
    now = datetime.now(timezone.utc)
    production = payload.trust_classification == "production"
    review_note = payload.trust_review_note if production else None
    row = OTLPIngestCredential(organization_id=user.organization_id, project_id=payload.project_id,
                               name=payload.name, trust_classification=payload.trust_classification,
                               token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                               created_by=user.id,
                               expires_at=now + timedelta(days=payload.expires_in_days),
                               trust_reviewed_at=now if production else None,
                               trust_reviewed_by=user.id if production else None,
                               trust_review_note=review_note)
    db.add(row)
    try:
        db.flush()
        db.add(OTLPIngestCredentialTrustEvent(
            credential_id=row.id, reviewer_id=user.id,
            decision="created_production" if production else "created_synthetic_lab",
            note=review_note or "Explicit synthetic_lab classification at credential creation",
        ))
        db.commit()
        db.refresh(row)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Credential name already exists for this project") from exc
    return {"id": row.id, "project_id": row.project_id, "name": row.name,
            "trust_classification": row.trust_classification,
            "credential": raw, "created_at": row.created_at, "expires_at": row.expires_at,
            "trust_reviewed_at": row.trust_reviewed_at,
            "trust_reviewed_by": row.trust_reviewed_by}


@router.get("/otlp-ingest-credentials", response_model=list[OTLPIngestCredentialSummary],
            tags=["telemetry"])
def list_otlp_credentials(project_id: UUID = Query(...), user: User = Depends(current_user),
                          db: Session = Depends(get_db)) -> list[OTLPIngestCredential]:
    require_project_role(db, user, project_id, "project_admin")
    return list(db.scalars(select(OTLPIngestCredential).where(
        OTLPIngestCredential.organization_id == user.organization_id,
        OTLPIngestCredential.project_id == project_id,
    ).order_by(OTLPIngestCredential.created_at.desc())))


@router.post("/otlp-ingest-credentials/{credential_id}/approve-production",
             response_model=OTLPIngestCredentialSummary, tags=["telemetry"])
def approve_otlp_credential(credential_id: UUID, payload: OTLPIngestCredentialTrustReview,
                            user: User = Depends(current_user),
                            db: Session = Depends(get_db)) -> OTLPIngestCredential:
    row = db.scalar(select(OTLPIngestCredential).where(
        OTLPIngestCredential.id == credential_id,
        OTLPIngestCredential.organization_id == user.organization_id,
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="OTLP credential not found")
    require_project_role(db, user, row.project_id, "project_admin")
    now = datetime.now(timezone.utc)
    if row.trust_classification != "pending_review":
        raise HTTPException(status_code=409, detail="Only credentials pending review can be approved")
    if row.revoked_at is not None or row.expires_at <= now:
        raise HTTPException(status_code=409, detail="Revoked or expired credentials cannot be approved")
    row.trust_classification = "production"
    row.trust_reviewed_at = now
    row.trust_reviewed_by = user.id
    row.trust_review_note = payload.note
    db.add(OTLPIngestCredentialTrustEvent(
        credential_id=row.id, reviewer_id=user.id, decision="approved_production", note=payload.note,
    ))
    db.commit()
    db.refresh(row)
    return row


@router.delete("/otlp-ingest-credentials/{credential_id}", status_code=204, tags=["telemetry"])
def revoke_otlp_credential(credential_id: UUID, user: User = Depends(current_user),
                           db: Session = Depends(get_db)) -> None:
    row = db.scalar(select(OTLPIngestCredential).where(
        OTLPIngestCredential.id == credential_id,
        OTLPIngestCredential.organization_id == user.organization_id,
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="OTLP credential not found")
    require_project_role(db, user, row.project_id, "project_admin")
    row.revoked_at = datetime.now(timezone.utc)
    db.commit()


@router.delete("/alert-ingest-keys/{key_id}", status_code=204, tags=["alerts"])
def revoke_alert_ingest_key(key_id: UUID, user: User = Depends(current_user),
                            db: Session = Depends(get_db)) -> None:
    record = db.scalar(select(AlertIngestKey).where(
        AlertIngestKey.id == key_id, AlertIngestKey.organization_id == user.organization_id,
    ).with_for_update())
    if record is None:
        raise HTTPException(status_code=404, detail="Alert ingest key not found")
    require_project_role(db, user, record.project_id, "project_admin")
    record.revoked_at = datetime.now(timezone.utc)
    db.commit()


@router.post("/alerts/ingest", response_model=AlertResponse, status_code=202, tags=["alerts"])
def ingest_alert(payload: AlertIngestCreate,
                 credentials: HTTPAuthorizationCredentials | None = Depends(alert_bearer),
                 db: Session = Depends(get_db)) -> Alert:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Alert ingest bearer key required")
    token_hash = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    key = db.scalar(select(AlertIngestKey).where(
        AlertIngestKey.key_hash == token_hash, AlertIngestKey.revoked_at.is_(None),
    ))
    if key is None:
        raise HTTPException(status_code=401, detail="Invalid or revoked alert ingest key")
    component = db.scalar(select(Component).where(
        Component.id == payload.component_id, Component.project_id == key.project_id,
        Component.organization_id == key.organization_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component is outside this ingest key's project")
    existing = db.scalar(select(Alert).where(
        Alert.organization_id == key.organization_id, Alert.provider == key.name,
        Alert.external_id == payload.external_id,
    ).with_for_update())
    now = datetime.now(timezone.utc)
    if existing:
        existing.occurrence_count += 1
        existing.last_seen_at = now
        existing.payload = payload.payload
        if existing.status == "resolved":
            correlated = db.scalar(select(Alert).where(
                Alert.organization_id == key.organization_id,
                Alert.project_id == key.project_id,
                Alert.component_id == component.id,
                Alert.fingerprint == payload.fingerprint,
                Alert.status.in_(("active", "acknowledged")),
                Alert.id != existing.id,
            ).order_by(Alert.last_seen_at.desc()).limit(1).with_for_update())
            incident = db.get(Incident, correlated.incident_id) if correlated and correlated.incident_id else None
            if incident is None or incident.status == "resolved":
                incident = Incident(
                    organization_id=key.organization_id, project_id=key.project_id,
                    title=payload.title, description=payload.description, status="open",
                    occurred_at=payload.starts_at or now,
                )
                db.add(incident)
                db.flush()
            existing.status = "active"
            existing.incident_id = incident.id
        db.commit()
        db.refresh(existing)
        return existing

    correlated = db.scalar(select(Alert).where(
        Alert.organization_id == key.organization_id, Alert.project_id == key.project_id,
        Alert.component_id == component.id, Alert.fingerprint == payload.fingerprint,
        Alert.status.in_(("active", "acknowledged")),
    ).order_by(Alert.last_seen_at.desc()).limit(1).with_for_update())
    incident = db.get(Incident, correlated.incident_id) if correlated and correlated.incident_id else None
    if incident is None or incident.status == "resolved":
        incident = Incident(
            organization_id=key.organization_id, project_id=key.project_id,
            title=payload.title, description=payload.description, status="open",
            occurred_at=payload.starts_at or now,
        )
        db.add(incident)
        db.flush()
    record = Alert(
        organization_id=key.organization_id, project_id=key.project_id,
        component_id=component.id, incident_id=incident.id, provider=key.name,
        external_id=payload.external_id, fingerprint=payload.fingerprint,
        title=payload.title, description=payload.description, severity=payload.severity,
        status="active", occurrence_count=1, payload=payload.payload,
        last_seen_at=now,
    )
    db.add(record)
    if correlated:
        correlated.last_seen_at = now
    try:
        db.commit()
        db.refresh(record)
        return record
    except IntegrityError:
        # Provider retry raced another delivery. Re-read the idempotency row.
        db.rollback()
        winner = db.scalar(select(Alert).where(
            Alert.organization_id == key.organization_id, Alert.provider == key.name,
            Alert.external_id == payload.external_id,
        ).with_for_update())
        if winner is None:
            raise HTTPException(status_code=503, detail="Alert ingestion conflicted; retry safely")
        winner.occurrence_count += 1
        winner.last_seen_at = now
        db.commit()
        db.refresh(winner)
        return winner


@router.post("/alerts/alertmanager", status_code=202, tags=["alerts"])
def ingest_alertmanager(payload: dict,
                        credentials: HTTPAuthorizationCredentials | None = Depends(alert_bearer),
                        db: Session = Depends(get_db)) -> dict[str, int]:
    """Translate Alertmanager webhook groups into the existing incident workflow."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Alert ingest bearer key required")
    token_hash = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    key = db.scalar(select(AlertIngestKey).where(
        AlertIngestKey.key_hash == token_hash, AlertIngestKey.revoked_at.is_(None),
    ))
    if key is None:
        raise HTTPException(status_code=401, detail="Invalid or revoked alert ingest key")
    alerts = payload.get("alerts")
    if not isinstance(alerts, list):
        raise HTTPException(status_code=422, detail="Alertmanager payload must include an alerts array")

    accepted = resolved = ignored = 0
    for item in alerts:
        if not isinstance(item, dict) or not isinstance(item.get("labels"), dict):
            raise HTTPException(status_code=422, detail="Each Alertmanager alert must include labels")
        labels = item["labels"]
        service_name = next((labels.get(name) for name in
                             ("service.name", "service_name", "service", "app") if labels.get(name)), None)
        if not service_name:
            raise HTTPException(status_code=422, detail="Alertmanager labels must identify a service")
        component = db.scalar(select(Component).where(
            Component.organization_id == key.organization_id,
            Component.project_id == key.project_id,
            (Component.external_id == service_name) | (Component.name == service_name),
        ))
        if component is None:
            raise HTTPException(status_code=422, detail=f"Unknown service in Alertmanager labels: {service_name}")
        fingerprint = str(item.get("fingerprint") or hashlib.sha256(
            json.dumps(labels, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        external_id = f"alertmanager:{fingerprint}"
        status = item.get("status", payload.get("status", "firing"))
        if status == "resolved":
            existing = db.scalar(select(Alert).where(
                Alert.organization_id == key.organization_id,
                Alert.provider == key.name,
                Alert.external_id == external_id,
            ).with_for_update())
            if existing is None:
                ignored += 1
                continue
            existing.status = "resolved"
            existing.last_seen_at = datetime.now(timezone.utc)
            existing.payload = {"alertmanager": item, "group": payload.get("groupLabels", {})}
            resolved += 1
            continue
        if status != "firing":
            raise HTTPException(status_code=422, detail="Alertmanager status must be firing or resolved")
        severity_label = str(labels.get("severity", "warning")).lower()
        severity = "critical" if severity_label in {"critical", "page", "fatal", "error"} else (
            "warning" if severity_label in {"warning", "warn"} else "info")
        annotations = item.get("annotations") if isinstance(item.get("annotations"), dict) else {}
        starts_at = item.get("startsAt")
        normalized = AlertIngestCreate(
            external_id=external_id,
            component_id=component.id,
            fingerprint=fingerprint,
            title=str(annotations.get("summary") or item.get("name") or labels.get("alertname") or "Alertmanager alert"),
            description=str(annotations.get("description") or annotations.get("message") or ""),
            severity=severity,
            starts_at=starts_at,
            payload={"alertmanager": item, "group": payload.get("groupLabels", {})},
        )
        ingest_alert(normalized, credentials, db)
        accepted += 1
    if accepted or resolved:
        db.commit()
    return {"accepted": accepted, "resolved": resolved, "ignored": ignored}


@router.get("/alerts", response_model=list[AlertResponse], tags=["alerts"])
def list_alerts(project_id: UUID, user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> list[Alert]:
    project_role(db, user, project_id)
    return list(db.scalars(select(Alert).where(
        Alert.organization_id == user.organization_id, Alert.project_id == project_id,
    ).order_by(Alert.last_seen_at.desc()).limit(200)))


@router.post("/alerts/{alert_id}/{action}", response_model=AlertResponse, tags=["alerts"])
def update_alert(alert_id: UUID, action: str, user: User = Depends(current_user),
                 db: Session = Depends(get_db)) -> Alert:
    if action not in {"acknowledge", "resolve", "reopen"}:
        raise HTTPException(status_code=404, detail="Unsupported alert action")
    alert = db.scalar(select(Alert).where(Alert.id == alert_id,
                                          Alert.organization_id == user.organization_id).with_for_update())
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    require_project_role(db, user, alert.project_id, "engineer")
    if action == "acknowledge":
        alert.status = "acknowledged"
        alert.acknowledged_by = user.id
    elif action == "resolve":
        alert.status = "resolved"
    else:
        alert.status = "active"
    db.commit()
    db.refresh(alert)
    return alert


@router.get("/follow-ups", response_model=list[FollowUpResponse], tags=["follow-ups"])
def list_followups(project_id: UUID, user: User = Depends(current_user),
                   db: Session = Depends(get_db)) -> list[FollowUp]:
    project_role(db, user, project_id)
    return list(db.scalars(select(FollowUp).where(
        FollowUp.organization_id == user.organization_id, FollowUp.project_id == project_id,
    ).order_by(FollowUp.status, FollowUp.due_at.nulls_last(), FollowUp.created_at.desc()).limit(500)))


@router.post("/follow-ups", response_model=FollowUpResponse, status_code=201, tags=["follow-ups"])
def create_followup(payload: FollowUpCreate, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> FollowUp:
    incident = db.scalar(select(Incident).where(
        Incident.id == payload.incident_id, Incident.organization_id == user.organization_id,
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    require_project_role(db, user, incident.project_id, "engineer")
    if (payload.assignee_id
        and db.scalar(select(ProjectMembership.id).where(
            ProjectMembership.project_id == incident.project_id,
            ProjectMembership.user_id == payload.assignee_id,
        )) is None
        and not db.scalar(select(User.id).where(
            User.id == payload.assignee_id,
            User.organization_id == user.organization_id,
            User.role == "admin",
        ))):
        raise HTTPException(status_code=422, detail="Assignee must belong to the project")
    followup = FollowUp(organization_id=user.organization_id, project_id=incident.project_id,
                        incident_id=incident.id, title=payload.title, description=payload.description,
                        assignee_id=payload.assignee_id, due_at=payload.due_at, created_by=user.id)
    db.add(followup)
    db.commit()
    db.refresh(followup)
    return followup


@router.patch("/follow-ups/{followup_id}", response_model=FollowUpResponse, tags=["follow-ups"])
def update_followup(followup_id: UUID, payload: FollowUpUpdate, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> FollowUp:
    followup = db.scalar(select(FollowUp).where(
        FollowUp.id == followup_id, FollowUp.organization_id == user.organization_id,
    ).with_for_update())
    if followup is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    require_project_role(db, user, followup.project_id, "engineer")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(followup, key, value)
    followup.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(followup)
    return followup


@router.post("/incidents", response_model=IncidentResponse, status_code=201, tags=["incidents"])
def create_incident(payload: IncidentCreate, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> Incident:
    require_project_role(db, user, payload.project_id, "engineer")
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
    return list(db.scalars(select(Incident).where(Incident.organization_id == user.organization_id,
                                                   Incident.project_id.in_(visible_project_ids(db, user)))
                           .order_by(Incident.created_at.desc()).limit(100)))


@router.get("/projects/{project_id}/analytics", tags=["analytics"])
def project_analytics_endpoint(
    project_id: UUID,
    start: datetime | None = None,
    end: datetime | None = None,
    service_id: UUID | None = None,
    environment: str | None = Query(default=None, max_length=100),
    region: str | None = Query(default=None, max_length=100),
    classification: str = Query(default="production", pattern="^(production|synthetic|unverified|corroborated)$"),
    user: User = Depends(current_user), db: Session = Depends(get_db),
) -> dict:
    require_project_role(db, user, project_id, "viewer")
    upper = end or datetime.now(timezone.utc)
    lower = start or upper - timedelta(hours=1)
    try:
        return project_analytics(
            db, organization_id=user.organization_id, project_id=project_id,
            start=lower, end=upper, service_id=service_id, environment=environment,
            region=region, classification=classification,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/incidents/{incident_id}/workspace", tags=["incidents"])
def incident_workspace(incident_id: UUID, user: User = Depends(current_user),
                      db: Session = Depends(get_db)) -> dict:
    incident = db.scalar(select(Incident).where(
        Incident.id == incident_id, Incident.organization_id == user.organization_id,
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    project_role(db, user, incident.project_id)
    alerts = list(db.scalars(select(Alert).where(
        Alert.organization_id == user.organization_id, Alert.project_id == incident.project_id,
        Alert.incident_id == incident.id,
    ).order_by(Alert.received_at).limit(200)))
    evidence = list(db.scalars(select(EvidenceRecord).where(
        EvidenceRecord.organization_id == user.organization_id,
        EvidenceRecord.incident_id == incident.id,
    ).order_by(EvidenceRecord.observed_at).limit(500)))
    outcomes = list(db.scalars(select(IncidentOutcome).where(
        IncidentOutcome.organization_id == user.organization_id,
        IncidentOutcome.incident_id == incident.id,
    ).limit(1)))
    investigations = list(db.scalars(select(InvestigationRun).where(
        InvestigationRun.organization_id == user.organization_id,
        InvestigationRun.project_id == incident.project_id,
        InvestigationRun.incident_id == incident.id,
    ).order_by(InvestigationRun.created_at.desc()).limit(50)))
    followups = list(db.scalars(select(FollowUp).where(
        FollowUp.organization_id == user.organization_id, FollowUp.project_id == incident.project_id,
        FollowUp.incident_id == incident.id,
    ).order_by(FollowUp.created_at.desc()).limit(200)))
    linked_component_ids = {item.component_id for item in alerts if item.component_id}
    linked_component_ids.update(item.component_id for item in evidence if item.component_id)
    linked_component_ids.update(item.component_id for item in outcomes if item.component_id)
    components = list(db.scalars(select(Component).where(
        Component.organization_id == user.organization_id,
        Component.project_id == incident.project_id,
        Component.id.in_(linked_component_ids),
    ))) if linked_component_ids else []
    architecture_events = list(db.scalars(select(ArchitectureEvent).where(
        ArchitectureEvent.organization_id == user.organization_id,
        ArchitectureEvent.project_id == incident.project_id,
        ArchitectureEvent.component_id.in_(linked_component_ids),
    ).order_by(ArchitectureEvent.valid_from.desc()).limit(200))) if linked_component_ids else []
    timeline = [{"type": "incident_occurred", "at": incident.occurred_at.isoformat(),
                 "source": "persisted_incident", "description": incident.title}]
    timeline.extend({"type": "alert_received", "at": row.received_at.isoformat(),
                     "source": row.provider, "description": row.title,
                     "component_id": str(row.component_id)} for row in alerts)
    timeline.extend({"type": "evidence_recorded", "at": row.observed_at.isoformat(),
                     "source": row.provider, "description": row.evidence_type,
                     "evidence_id": str(row.id), "authority": row.authority}
                    for row in evidence)
    timeline.extend({"type": "architecture_event", "at": row.valid_from.isoformat(),
                     "source": "architecture_history", "description": row.event_kind,
                     "event_id": str(row.id), "evidence_id": str(row.evidence_id)}
                    for row in architecture_events)
    timeline.extend({"type": "investigation_run", "at": row.created_at.isoformat(),
                     "source": "saved_investigation", "description": row.status,
                     "investigation_id": str(row.id)} for row in investigations)
    timeline.extend({"type": "follow_up_created", "at": row.created_at.isoformat(),
                     "source": "follow_up", "description": row.title,
                     "follow_up_id": str(row.id)} for row in followups)
    timeline.extend({"type": "confirmed_outcome", "at": row.confirmed_at.isoformat(),
                     "source": "human_confirmed_postmortem", "description": row.remediation,
                     "outcome_id": str(row.id)} for row in outcomes)
    timeline.sort(key=lambda item: item["at"])
    return {
        "incident": IncidentResponse.model_validate(incident).model_dump(mode="json"),
        "affected_services": [ComponentResponse.model_validate(row).model_dump(mode="json")
                              for row in components],
        "alerts": [AlertResponse.model_validate(row).model_dump(mode="json") for row in alerts],
        "evidence": [EvidenceResponse.model_validate(row).model_dump(mode="json") for row in evidence],
        "architecture_events": [ArchitectureEventResponse.model_validate(row).model_dump(mode="json")
                                 for row in architecture_events],
        "investigations": [InvestigationResponse.model_validate(row).model_dump(mode="json")
                           for row in investigations],
        "follow_ups": [FollowUpResponse.model_validate(row).model_dump(mode="json") for row in followups],
        "outcomes": [IncidentOutcomeResponse.model_validate(row).model_dump(mode="json") for row in outcomes],
        "timeline": timeline,
    }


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
    content = json.dumps({
        "record_type": "confirmed_incident_experience", "outcome_id": str(record.id),
        "organization_id": str(record.organization_id), "project_id": str(record.project_id),
        "incident_id": str(record.incident_id), "component_id": str(record.component_id),
        "component": component.external_id if component else None,
        "environment": component.environment if component else None,
        "incident": incident.title if incident else None,
        "root_cause": record.root_cause, "remediation": record.remediation,
        "outcome": record.outcome, "lessons": record.lessons,
        "confirmed_at": record.confirmed_at.isoformat(),
        "assumptions": [], "assumptions_note": "No assumptions inferred from incident narrative.",
        "provenance": {"source": "postgresql_incident_outcome", "outcome_id": str(record.id)},
    }, sort_keys=True)
    try:
        record.memory_id = retain_outcome(record.organization_id, content,
                                          document_id=record.id, project_id=record.project_id)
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
    require_project_role(db, user, incident.project_id, "engineer")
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
        IncidentOutcome.organization_id == user.organization_id,
        IncidentOutcome.project_id.in_(visible_project_ids(db, user)),
    ).order_by(IncidentOutcome.confirmed_at.desc()).limit(200)))


@router.post("/outcomes/{outcome_id}/retain", response_model=IncidentOutcomeResponse, tags=["memory"])
def retry_outcome_retention(outcome_id: UUID, user: User = Depends(current_user),
                            db: Session = Depends(get_db)) -> IncidentOutcome:
    record = db.scalar(select(IncidentOutcome).where(
        IncidentOutcome.id == outcome_id, IncidentOutcome.organization_id == user.organization_id
    ).with_for_update())
    if record is None:
        raise HTTPException(status_code=404, detail="Outcome not found")
    require_project_role(db, user, record.project_id, "engineer")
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
    try:
        project_id = UUID(str(payload.get("project_id")))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="project_id is required for isolated memory recall") from exc
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.organization_id == user.organization_id,
    ))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    require_project_role(db, user, project_id, "viewer")
    local = recall_local_experiences(db, user.organization_id, query, project_id=project_id)
    try:
        memories = recall_experiences(user.organization_id, query, project_id=project_id)
        return {"status": "connected" if memories else "connected_empty", "memories": memories + local}
    except RuntimeError:
        return {"status": "local_only" if local else "not_configured", "memories": local}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("Hindsight recall failed", extra={"organization_id": str(user.organization_id), "error": str(exc)[:300]})
        return {"status": "unavailable_local" if local else "unavailable", "memories": local}


@router.post("/components", response_model=ComponentResponse, status_code=201, tags=["components"])
def create_component(payload: ComponentCreate, user: User = Depends(current_user),
                     db: Session = Depends(get_db)) -> Component:
    require_project_role(db, user, payload.project_id, "engineer")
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
    return list(db.scalars(select(Component).where(Component.organization_id == user.organization_id,
                                                    Component.project_id.in_(visible_project_ids(db, user)))
                           .order_by(Component.name)))


@router.post("/evidence", response_model=EvidenceResponse, status_code=201, tags=["evidence"])
def create_evidence(payload: EvidenceCreate, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> EvidenceRecord:
    incident = db.scalar(select(Incident).where(
        Incident.id == payload.incident_id, Incident.organization_id == user.organization_id
    )) if payload.incident_id else None
    if payload.incident_id and incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    component = db.scalar(select(Component).where(
        Component.id == payload.component_id, Component.organization_id == user.organization_id
    )) if payload.component_id else None
    if payload.component_id and component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    scoped_project_id = component.project_id if component else incident.project_id if incident else None
    if incident and component and incident.project_id != component.project_id:
        raise HTTPException(status_code=422, detail="Evidence incident and service must share a project")
    if scoped_project_id:
        require_project_role(db, user, scoped_project_id, "engineer")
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
    projects = visible_project_ids(db, user)
    return list(db.scalars(select(EvidenceRecord).where(
        EvidenceRecord.organization_id == user.organization_id,
        (EvidenceRecord.component_id.in_(select(Component.id).where(Component.project_id.in_(projects))) |
         EvidenceRecord.incident_id.in_(select(Incident.id).where(Incident.project_id.in_(projects)))),
    )
                           .order_by(EvidenceRecord.observed_at.desc()).limit(200)))


@router.post("/architecture/events", response_model=ArchitectureEventResponse,
             status_code=201, tags=["architecture"])
def create_architecture_event(payload: ArchitectureEventCreate,
                              user: User = Depends(current_user),
                              db: Session = Depends(get_db)) -> ArchitectureEvent:
    require_project_role(db, user, payload.project_id, "engineer")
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
    component = db.scalar(select(Component).where(
        Component.id == component_id, Component.organization_id == user.organization_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    project_role(db, user, component.project_id)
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
    project_role(db, user, component.project_id)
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
    require_project_role(db, user, payload.project_id, "engineer")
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
    project_role(db, user, project_id)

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
    component = db.scalar(select(Component).where(
        Component.id == payload.component_id, Component.organization_id == user.organization_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    require_project_role(db, user, component.project_id, "engineer")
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
    require_project_role(db, user, incident.project_id, "engineer")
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


@router.post("/projects/{project_id}/simulations/{scenario_key}/investigations",
             response_model=InvestigationResponse, status_code=201, tags=["simulations"])
def investigate_simulation(project_id: UUID, scenario_key: str, payload: SimulationInvestigationCreate,
                           user: User = Depends(current_user),
                           db: Session = Depends(get_db)) -> InvestigationRun:
    """Persist a server-defined synthetic report without provider writes or Hindsight calls."""
    from backend.services.simulation import SCENARIO_KEY

    if scenario_key != SCENARIO_KEY:
        raise HTTPException(status_code=404, detail="Simulation scenario not found")
    require_project_role(db, user, project_id, "engineer")
    try:
        report = run_controlled_adversarial(
            db, organization_id=user.organization_id, project_id=project_id,
            incident_id=payload.incident_id, component_id=payload.component_id,
            environment=payload.environment, region=payload.region,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    run = InvestigationRun(
        organization_id=user.organization_id, project_id=project_id,
        incident_id=payload.incident_id, component_id=payload.component_id,
        actor_user_id=user.id, status="completed", report=report,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.post("/incidents/{incident_id}/investigation-jobs", response_model=InvestigationJobResponse,
             status_code=202, tags=["investigations"])
def enqueue_investigation(incident_id: UUID, payload: InvestigationCreate,
                          user: User = Depends(current_user),
                          db: Session = Depends(get_db)) -> InvestigationJob:
    incident = db.scalar(select(Incident).where(
        Incident.id == incident_id, Incident.organization_id == user.organization_id,
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    require_project_role(db, user, incident.project_id, "engineer")
    component = db.scalar(select(Component.id).where(
        Component.id == payload.component_id, Component.organization_id == user.organization_id,
        Component.project_id == incident.project_id,
    ))
    if component is None:
        raise HTTPException(status_code=404, detail="Component not found")
    job = InvestigationJob(
        organization_id=user.organization_id, project_id=incident.project_id,
        incident_id=incident_id, component_id=payload.component_id, actor_user_id=user.id,
        request=payload.model_dump(mode="json"), status="queued", attempts=0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.get("/investigation-jobs/{job_id}", response_model=InvestigationJobResponse,
            tags=["investigations"])
def get_investigation_job(job_id: UUID, user: User = Depends(current_user),
                          db: Session = Depends(get_db)) -> InvestigationJob:
    job = db.scalar(select(InvestigationJob).where(
        InvestigationJob.id == job_id, InvestigationJob.organization_id == user.organization_id,
    ))
    if job is None:
        raise HTTPException(status_code=404, detail="Investigation job not found")
    project_role(db, user, job.project_id)
    return job


@router.get("/incidents/{incident_id}/investigations", response_model=list[InvestigationResponse],
            tags=["investigations"])
def list_investigations(incident_id: UUID, user: User = Depends(current_user),
                        db: Session = Depends(get_db)) -> list[InvestigationRun]:
    if db.scalar(select(Incident.id).where(
        Incident.id == incident_id, Incident.organization_id == user.organization_id,
    )) is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident = db.get(Incident, incident_id)
    project_role(db, user, incident.project_id)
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
    project_role(db, user, run.project_id)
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
    project_role(db, user, component.project_id)
    try:
        return query_component_telemetry(
            organization_id=user.organization_id, component=component, start=start, end=end, db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/projects/{project_id}/telemetry/services", tags=["telemetry"])
def telemetry_services(project_id: UUID, start: datetime | None = None, end: datetime | None = None,
                       user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Discover registered services only when project-scoped OTLP records exist."""
    require_project_role(db, user, project_id, "viewer")
    upper = end or datetime.now(timezone.utc)
    lower = start or upper - timedelta(hours=1)
    if lower.tzinfo is None or upper.tzinfo is None or lower >= upper:
        raise HTTPException(status_code=422, detail="Telemetry time range must be timezone-aware and start before end")
    rows = db.execute(select(EvidenceRecord, Component).join(
        Component, Component.id == EvidenceRecord.component_id,
    ).where(
        EvidenceRecord.organization_id == user.organization_id,
        Component.project_id == project_id,
        EvidenceRecord.provider == "otlp",
        EvidenceRecord.evidence_type.in_(("telemetry.traces", "telemetry.metrics", "telemetry.logs")),
        EvidenceRecord.observed_at >= lower,
        EvidenceRecord.observed_at <= upper,
    ).order_by(EvidenceRecord.observed_at.desc())).all()
    services: dict[UUID, dict] = {}
    for evidence, component in rows:
        item = services.setdefault(component.id, {
            "component_id": str(component.id), "project_id": str(component.project_id),
            "service_name": component.external_id, "environment": component.environment,
            "region": evidence.region or component.region,
            "counts": {"traces": 0, "metrics": 0, "logs": 0},
            "latest_observed_at": evidence.observed_at.isoformat(),
        })
        signal = evidence.source_metadata.get("signal")
        if evidence.region:
            item["region"] = evidence.region
        if signal in item["counts"]:
            item["counts"][signal] += 1
    return {"project_id": str(project_id), "start": lower.isoformat(), "end": upper.isoformat(),
            "status": "connected_with_data" if services else "connected_empty",
            "services": list(services.values())}

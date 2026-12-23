from app.modules.incidents.models import IncidentStatus
from app.modules.users.models import UserRole


INVESTIGATORS = (UserRole.ENGINEER, UserRole.INCIDENT_MANAGER)
REVIEWERS = (UserRole.ADMIN, UserRole.INCIDENT_MANAGER)
MANAGERS = (UserRole.INCIDENT_MANAGER,)

ALLOWED_TRANSITIONS = {
    (IncidentStatus.OPEN, IncidentStatus.INVESTIGATING): INVESTIGATORS,
    (IncidentStatus.INVESTIGATING, IncidentStatus.AWAITING_APPROVAL): INVESTIGATORS,
    (IncidentStatus.INVESTIGATING, IncidentStatus.INVESTIGATION_FAILED): INVESTIGATORS,
    (IncidentStatus.AWAITING_APPROVAL, IncidentStatus.APPROVED): REVIEWERS,
    (IncidentStatus.AWAITING_APPROVAL, IncidentStatus.REJECTED): REVIEWERS,
    (IncidentStatus.AWAITING_APPROVAL, IncidentStatus.INVESTIGATING): INVESTIGATORS,
    (IncidentStatus.REJECTED, IncidentStatus.INVESTIGATING): INVESTIGATORS,
    (IncidentStatus.INVESTIGATION_FAILED, IncidentStatus.INVESTIGATING): INVESTIGATORS,
    (IncidentStatus.APPROVED, IncidentStatus.INVESTIGATING): INVESTIGATORS,
    (IncidentStatus.APPROVED, IncidentStatus.RESOLVED): MANAGERS,
    (IncidentStatus.RESOLVED, IncidentStatus.CLOSED): MANAGERS,
    (IncidentStatus.RESOLVED, IncidentStatus.OPEN): MANAGERS,
    (IncidentStatus.CLOSED, IncidentStatus.OPEN): MANAGERS,
}

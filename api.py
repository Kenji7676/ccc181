from flask import Blueprint, current_app, request, url_for
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from models import STATUSES as STATUS_LIST, Service, Ticket, User, db
from queries import call_next, queue_position

STATUSES = set(STATUS_LIST)

# ===== API CONFIGURATION =====
api = Blueprint("api", __name__, url_prefix="/api/v1")


# ===== JSON ERROR RESPONSES =====

# Build a JSON error with its HTTP status.
def problem(status, title, errors=None):
    """Every API error has the same shape: {"title": ..., "status": ..., "errors": {...}}."""
    body = {"title": title, "status": status}
    if errors:
        body["errors"] = errors
    return body, status


# Serialize HTTP exceptions as JSON errors.
@api.errorhandler(HTTPException)
def http_error(e):
    return problem(e.code, e.name)


# Return JSON for API routing errors.
@api.app_errorhandler(404)
@api.app_errorhandler(405)
def routing_error(e):
    # A wrong URL or method never reaches the blueprint, so catch it app-wide
    # and answer in JSON only for API paths. Other pages keep Flask's HTML page.
    if request.path.startswith(api.url_prefix):
        return problem(e.code, e.name)
    return e


# Roll back failed requests and return 500.
@api.errorhandler(Exception)
def server_error(e):
    db.session.rollback()
    current_app.logger.exception(e)
    return problem(500, "Something went wrong.")


# ===== RESPONSE SERIALIZATION =====

# Serialize a service and its settings.
def service_json(s):
    return {"id": s.id, "name": s.name, "uses_stage": s.uses_stage,
            "is_active": s.is_active}

# Serialize a ticket, its queue position, and timestamps.
def ticket_json(t):
    position, in_line = queue_position(t.id)
    return {
        "id": t.id, "code": t.code, "status": t.status, "stage": t.stage,
        "service_id": t.service_id, "service": t.service.name,
        "position": position, "in_line": in_line,
        "created_at": t.created_at.isoformat(),
        "called_at": t.called_at.isoformat() if t.called_at else None,
        "served_at": t.served_at.isoformat() if t.served_at else None,
    }

# ===== SERVICE DISCOVERY =====

# GET: Retrieve active services by name.
@api.get("/services")
def list_services():
    stmt = db.select(Service).filter_by(is_active=True).order_by(Service.name)
    return [service_json(s) for s in db.session.scalars(stmt)]


STATUSES = {"waiting", "called", "served", "no-show", "left"}


# ===== TICKET ENDPOINTS =====

# GET: List tickets with filters and pagination.
@api.get("/tickets")
def list_tickets():
    # Validate the requested ticket status.
    status = request.args.get("status", "waiting")
    if status not in STATUSES:
        return problem(400, f"Unknown status '{status}'.")
    # Clamp pagination to supported limits.
    limit = min(max(request.args.get("limit", 20, type=int), 1), 100)
    offset = max(request.args.get("offset", 0, type=int), 0)
    base = db.select(Ticket).filter_by(status=status)
    # Apply the optional service filter.
    service_id = request.args.get("service_id", type=int)
    if service_id:
        base = base.filter_by(service_id=service_id)
    # Count filtered tickets before pagination.
    total = db.session.scalar(db.select(func.count()).select_from(base.subquery()))
    # Apply stable ordering, limit, and offset.
    items = db.session.scalars(
        base.order_by(Ticket.created_at, Ticket.id).limit(limit).offset(offset)).all()
    return {"items": [ticket_json(t) for t in items],
            "total": total, "limit": limit, "offset": offset}


# GET: Retrieve a specific ticket.
@api.get("/tickets/<int:ticket_id>")
def get_ticket(ticket_id):
    return ticket_json(db.get_or_404(Ticket, ticket_id))

import re

STUDENT_ID_RE = re.compile(r"^\d{4}-\d{4}$")
STAGES = {"browsing", "paying"}


# Validate ticket fields and resolve the active service.
def validate_ticket(data):
    errors, service = {}, None
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        errors["name"] = "Required, up to 80 characters."
    # Check the student ID format.
    student_id = data.get("student_id")
    if not isinstance(student_id, str) or not STUDENT_ID_RE.match(student_id.strip()):
        errors["student_id"] = "Use the format 2024-0001."
    sid = data.get("service_id")
    if not isinstance(sid, int) or isinstance(sid, bool):
        errors["service_id"] = "Required integer."
    else:
        # Look up the service and check availability.
        service = db.session.get(Service, sid)
        if service is None or not service.is_active:
            errors["service_id"] = "No such service."
            service = None
    # Require a valid stage for services that use it.
    if service is not None and service.uses_stage and data.get("stage") not in STAGES:
        errors["stage"] = "Must be 'browsing' or 'paying'."
    return errors, service


# POST: Create a ticket for an active service.
@api.post("/tickets")
def create_ticket():
    # Read the JSON body and require an object.
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")
    errors, service = validate_ticket(data)
    # Return 422 for invalid ticket fields.
    if errors:
        return problem(422, "Invalid ticket.", errors)
    student_id, name = data["student_id"].strip(), data["name"].strip()
    # Check for an active ticket for this student and service.
    held = db.session.scalar(
        db.select(Ticket).join(User).where(
            User.student_id == student_id, Ticket.service_id == service.id,
            Ticket.status.in_(("waiting", "called"))))
    # Return 409 for a duplicate active ticket.
    if held:
        return problem(409, "This student already has an active ticket for this service.")
    # Look up the existing student record.
    user = db.session.scalar(db.select(User).filter_by(student_id=student_id))
    if user is None:
        user = User(name=name, student_id=student_id)
    else:
        user.name = name
    t = Ticket(user=user, service=service,
               stage=data["stage"] if service.uses_stage else None)
    db.session.add(t)
    try:
        db.session.commit()
    # Roll back an insert that conflicts with existing data.
    except IntegrityError:
        db.session.rollback()
        return problem(409, "This student already has an active ticket for this service.")
    # Return 201 with the new ticket URL.
    return ticket_json(t), 201, {"Location": url_for("api.get_ticket", ticket_id=t.id)}


# Allowed next statuses for each active status.
NEXT = {"waiting": {"called", "no-show", "left"},
        "called": {"served", "no-show", "left"}}


# PATCH: Update a ticket's status.
@api.patch("/tickets/<int:ticket_id>")
def update_ticket(ticket_id):
    t = db.get_or_404(Ticket, ticket_id)
    # Read JSON and require a status field.
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "status" not in data:
        return problem(422, "Invalid change.", {"status": "Required."})
    new = data["status"]
    if new not in STATUSES:
        return problem(422, "Invalid change.", {"status": f"Must be one of {sorted(STATUSES)}."})
    # Return 409 for an invalid status transition.
    if new not in NEXT.get(t.status, set()):
        return problem(409, f"Cannot go from {t.status} to {new}.")
    # Record the status and any call or serve timestamp.
    t.status = new
    if new == "called":
        t.called_at = func.now()
    if new == "served":
        t.served_at = func.now()
    db.session.commit()
    return ticket_json(t)


# DELETE: Permanently delete a ticket.
@api.delete("/tickets/<int:ticket_id>")
def delete_ticket(ticket_id):
    db.session.delete(db.get_or_404(Ticket, ticket_id))
    db.session.commit()
    # Return 204 with an empty response body.
    return "", 204


# ===== SERVICE MANAGEMENT ENDPOINTS =====

# POST: Create a service.
@api.post("/services")
def create_service():
    # Read the JSON body and require an object.
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")

    # Validate the name and optional boolean settings.
    errors = {}
    name = data.get("name")
    uses_stage = data.get("uses_stage", False)
    is_active = data.get("is_active", True)

    if not isinstance(name, str) or not name.strip():
        errors["name"] = "Service name is required."

    if not isinstance(uses_stage, bool):
        errors["uses_stage"] = "Must be a boolean."

    if not isinstance(is_active, bool):
        errors["is_active"] = "Must be a boolean."

    if errors:
        return problem(422, "Invalid service.", errors)

    # Check for an existing service with this name.
    existing = db.session.scalar(
        db.select(Service).filter_by(name=name.strip())
    )

    if existing:
        return problem(409, "Service already exists.")

    service = Service(
        name=name.strip(),
        uses_stage=uses_stage,
        is_active=is_active
    )

    db.session.add(service)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return problem(409, "Service conflicts with existing data.")

    # Return the created service with HTTP 201.
    return service_json(service), 201


# POST: Call the next ticket for a service.
@api.post("/services/<int:service_id>/call-next")
def api_call_next(service_id):
    db.get_or_404(Service, service_id)
    # Claim the next waiting ticket under a row lock.
    t = call_next(service_id)
    # Return 409 when no waiting ticket is available.
    if t is None:
        return problem(409, "No one is waiting for this service.")
    return ticket_json(t)

# GET: Retrieve a specific service.
@api.get("/services/<int:service_id>")
def get_service(service_id):
    return service_json(db.get_or_404(Service, service_id))


# PATCH: Update the supplied service settings.
@api.patch("/services/<int:service_id>")
def update_service(service_id):
    service = db.get_or_404(Service, service_id)
    # Require a nonempty JSON object.
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data:
        return problem(400, "Body must be a non-empty JSON object.")

    # Validate editable fields and reject unknown fields.
    errors = {}

    if "name" in data:
        name = data["name"]

        if not isinstance(name, str) or not name.strip():
            errors["name"] = "Service name is required."

    for field in ("uses_stage", "is_active"):
        if field in data and not isinstance(data[field], bool):
            errors[field] = "Must be a boolean."

    for field in data:
        if field not in ("name", "uses_stage", "is_active"):
            errors[field] = "Unknown field."

    if errors:
        return problem(422, "Invalid service.", errors)

    # Apply only the supplied settings.
    if "name" in data:
        service.name = data["name"].strip()

    if "uses_stage" in data:
        service.uses_stage = data["uses_stage"]

    if "is_active" in data:
        service.is_active = data["is_active"]

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return problem(409, "Service conflicts with existing data.")

    return service_json(service), 200

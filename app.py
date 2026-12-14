import os
import re

from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from flask_migrate import Migrate
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from queries import (busiest_hours, daily_summary, queue_position, services_today,
                     waiting_list)
from queries import call_next as call_next_ticket  # alias: the route below is also named call_next

from models import Service, Ticket, User, db

# ===== APPLICATION CONFIGURATION =====
load_dotenv()

app = Flask(__name__)
app.secret_key = "dev-only-change-me"  # Week 11 moves this into an environment variable
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
app.config["SQLALCHEMY_ECHO"] = os.environ.get("SQLALCHEMY_ECHO") == "1"

db.init_app(app)
migrate = Migrate(app, db)

from api import api
app.register_blueprint(api)

from datetime import timedelta, timezone

STAGES = {"browsing", "paying"}
STUDENT_ID_RE = re.compile(r"^\d{4}-\d{4}$")

# ===== REGISTRATION HELPERS =====

# Retrieve active services for the join form.
def active_services():
    """Services shown on the join form (switched-off ones are hidden)."""
    return db.session.scalars(
        db.select(Service).where(Service.is_active).order_by(Service.name)
    ).all()

# Retrieve all services for the staff pages.
def all_services():
    """Every service, including switched-off ones (for the staff screens)."""
    return db.session.scalars(db.select(Service).order_by(Service.name)).all()

# Count waiting tickets by customer stage.
def queue_summary():
    """Counts for the Join page, computed from the tickets table."""
    rows = db.session.execute(
        db.select(Ticket.stage, func.count())
        .where(Ticket.status == "waiting")
        .group_by(Ticket.stage)
    ).all()
    counts = {stage: n for stage, n in rows}
    return {
        "total": sum(counts.values()),
        "paying": counts.get("paying", 0),
        "browsing": counts.get("browsing", 0),
    }

# Check whether the selected service uses stages.
def stage_question_shown(form):
    """True if the chosen service asks 'still browsing or ready to pay?'."""
    sid = str(form.get("service_id", ""))
    service = db.session.get(Service, int(sid)) if sid.isdigit() else None
    return bool(service and service.uses_stage)

# Render the join form with validation feedback.
def join_page(form, errors, code=200):
    return render_template(
        "join.html",
        form=form,
        errors=errors,
        services=active_services(),
        summary=queue_summary(),
        show_stage=stage_question_shown(form),
    ), code

# Find the student's waiting or called ticket.
def active_ticket(student_id, service_id):
    """The waiting or called ticket this student already holds for a service."""
    return db.session.scalar(
        db.select(Ticket)
        .join(User)
        .where(
            User.student_id == student_id,
            Ticket.service_id == service_id,
            Ticket.status.in_(("waiting", "called")),
        )
    )

# Look up a ticket or return 404.
def find_ticket(ticket_id):
    t = db.session.get(Ticket, ticket_id)
    if t is None:
        abort(404)
    return t

def redirect_to_ticket(ticket):
    """Remember tickets joined in this browser for the current customer."""
    if session.get("ticket_user_id") != ticket.user_id:
        session["ticket_user_id"] = ticket.user_id
        session["ticket_ids"] = []
    ids = session["ticket_ids"]
    if ticket.id not in ids:
        session["ticket_ids"] = [ticket.id, *ids]
    return redirect(url_for("ticket", ticket_id=ticket.id))


@app.context_processor
def ticket_links():
    """Show only remembered tickets that are still in the queue."""
    ids = session.get("ticket_ids", [])
    if not ids:
        return {"my_tickets": []}

    tickets = db.session.execute(
        db.select(Ticket.id, Service.name)
        .join(Service)
        .where(
            Ticket.id.in_(ids),
            Ticket.user_id == session["ticket_user_id"],
            Ticket.status.in_(("waiting", "called")),
        )
        .order_by(Ticket.id.desc())
    ).all()
    if not tickets:
        session.pop("ticket_ids")
        session.pop("ticket_user_id")
    elif len(tickets) != len(ids):
        session["ticket_ids"] = [t.id for t in tickets]
    return {"my_tickets": tickets}


#home
# ===== CUSTOMER ROUTES =====

# Display the Lang-Q-t home page.
@app.route("/")
def index():
    return render_template("index.html")

#join
# Display the customer registration form.
@app.get("/join")
def join_form():
    return join_page({}, {})

# Validate registration and create a queue ticket.
@app.post("/join")
def join():
    form = request.form
    name = form.get("name", "").strip()
    student_id = form.get("student_id", "").strip()
    # Look up the selected service and check availability.
    service_id = form.get("service_id", type=int)
    service = db.session.get(Service, service_id) if service_id else None
    if service is not None and not service.is_active:
        service = None

    errors = {}
    if not name or len(name) > 80:
        errors["name"] = "Enter your full name (up to 80 characters)."
    # Validate the student ID format.
    if not STUDENT_ID_RE.match(student_id):
        errors["student_id"] = "Enter your student ID like 2024-0001."
    if service is None:
        errors["service_id"] = "Choose a service."

    # The browsing / ready-to-pay question only applies to some services
    stage = None
    if service is not None and service.uses_stage:
        stage = form.get("stage", "")
        if stage not in STAGES:
            errors["stage"] = "Choose one option."

    if errors:
        flash("Please fix the highlighted fields.", "danger")
        return join_page(form, errors, 400)

    # Already holding an active ticket for this service? Show it, do not add another
    existing = active_ticket(student_id, service.id)
    if existing is not None:
        flash(f"You already have ticket {existing.code} for {service.name}.", "info")
        return redirect_to_ticket(existing)

    # Reuse the student's row if they have joined before
    user = db.session.scalar(db.select(User).filter_by(student_id=student_id))
    if user is None:
        user = User(name=name, student_id=student_id)
    else:
        user.name = name

    # Create and save the new queue ticket.
    ticket = Ticket(user=user, service=service, stage=stage)
    db.session.add(ticket)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        # A double tap or a second tab got there first: show the ticket that exists
        existing = active_ticket(student_id, service.id)
        if existing is not None:
            flash(f"You already have ticket {existing.code} for {service.name}.", "info")
            return redirect_to_ticket(existing)
        flash("Something went wrong saving your ticket. Please try again.", "danger")
        return join_page(form, {}, 409)

    flash(f"You joined the queue. Your ticket is {ticket.code}.", "success")
    return redirect_to_ticket(ticket)

# ===== TICKET MANAGEMENT =====

# Display the ticket and its queue position.
@app.get("/queue/<int:ticket_id>")
def ticket(ticket_id):
    t = find_ticket(ticket_id)
    position, in_line = queue_position(t.id)
    return render_template("ticket.html", ticket=t, service=t.service,
                           position=position, in_line=in_line)

# Move a waiting customer from browsing to paying.
@app.post("/queue/<int:ticket_id>/ready")
def ready(ticket_id):
    t = find_ticket(ticket_id)
    if t.status == "waiting" and t.stage == "browsing":
        t.stage = "paying"
        db.session.commit()
        flash("Got it! You’ll be called before customers who are still browsing.", "success")
    return redirect(url_for("ticket", ticket_id=ticket_id))


# Remove an active ticket from the queue.
@app.post("/queue/<int:ticket_id>/leave")
def leave(ticket_id):
    t = find_ticket(ticket_id)
    if t.status in ("waiting", "called"):
        t.status = "left"
        db.session.commit()
        flash(f"You left the queue. Ticket {t.code} is no longer active.", "info")
    return redirect(url_for("index"))


# Return ticket status and position for polling.
@app.get("/queue/<int:ticket_id>/status.json")
def ticket_status(ticket_id):
    t = find_ticket(ticket_id)
    position, in_line = queue_position(t.id)
    return {"status": t.status, "stage": t.stage,
            "position": position, "in_line": in_line}

#staff
# ===== STAFF ROUTES =====

# Display the staff dashboard for the selected service.
@app.get("/staff")
def staff_dashboard():
    service_id = request.args.get("service_id", type=int)
    # Load waiting and called tickets for the service filter.
    active = waiting_list(service_id)

    # Show the earliest called ticket as current.
    called = sorted((t for t in active if t["status"] == "called"),
                    key=lambda t: (t["called_at"] or t["created_at"], t["id"]))
    waiting = [t for t in active if t["status"] == "waiting"]
    # Group paying tickets and tickets without a stage.
    paying = [t for t in waiting if t["stage"] != "browsing"]
    browsing = [t for t in waiting if t["stage"] == "browsing"]

    services = all_services()
    return render_template(
        "staff.html",
        services=services,
        names={s.id: s.name for s in services},
        selected=service_id,
        called=called,
        current=called[0] if called else None,
        paying=paying,
        browsing=browsing,
        next_ticket=waiting[0] if waiting else None,
        total=len(waiting),
    )

# Call the next waiting customer by queue priority.
@app.post("/staff/call-next")
def call_next():
    service_id = request.form.get("service_id", type=int)
    t = call_next_ticket(service_id)  # locks the row with FOR UPDATE SKIP LOCKED (see queries.py)
    if t is None:
        flash("No one is waiting.", "warning")
    else:
        flash(f"Called ticket {t.code} · {t.user.name}.", "info")
    return redirect(url_for("staff_dashboard", service_id=service_id))

# Which current statuses each action may start from
ALLOWED_FROM = {
    "call": {"waiting"},
    "serve": {"called"},
    "no-show": {"waiting", "called"},
}

# Permanently delete a ticket from the staff dashboard.
@app.post("/staff/tickets/<int:ticket_id>/delete")
def delete_ticket(ticket_id):
    t = find_ticket(ticket_id)
    code = t.code
    db.session.delete(t)  # hard delete: the row is gone for good
    db.session.commit()
    flash(f"Ticket {code} was deleted.", "warning")
    return redirect(url_for("staff_dashboard",
                            service_id=request.form.get("service_id", type=int)))

# Call, serve, or mark a ticket as no-show.
@app.post("/staff/tickets/<int:ticket_id>/<action>")
def staff_action(ticket_id, action):
    new_status = {"call": "called", "serve": "served", "no-show": "no-show"}.get(action)
    if new_status is None:
        abort(404)
    t = find_ticket(ticket_id)

    # Check whether the ticket permits this transition.
    if t.status not in ALLOWED_FROM[action]:
        # a stale page or a double click: do not overwrite what already happened
        flash(f"Ticket {t.code} is already {t.status}.", "warning")
    else:
        t.status = new_status
        # Record timestamps for calls and completed service.
        if new_status == "served":
            t.served_at = func.now()
        if new_status == "called":
            t.called_at = func.now()
        db.session.commit()
        flash(f"Ticket {t.code} marked {new_status}.", "info")
    return redirect(url_for("staff_dashboard",
                            service_id=request.form.get("service_id", type=int)))

# ===== SERVICE MANAGEMENT =====

# Display all services and their settings.
@app.get("/staff/services")
def services_list():
    return render_template("services.html", services=all_services())

# Create a service from the staff form.
@app.post("/staff/services")
def service_create():
    name = request.form.get("name", "").strip()
    uses_stage = request.form.get("uses_stage") == "on"
    if not name or len(name) > 60:
        flash("Enter a service name (up to 60 characters).", "danger")
        return redirect(url_for("services_list"))
    db.session.add(Service(name=name, uses_stage=uses_stage))
    try:
        db.session.commit()
        flash(f"Service “{name}” added.", "success")
    except IntegrityError:
        db.session.rollback()
        flash(f"A service named “{name}” already exists.", "danger")
    return redirect(url_for("services_list"))

# Save service details and activation settings.
@app.post("/staff/services/<int:service_id>")
def service_edit(service_id):
    s = db.get_or_404(Service, service_id)
    name = request.form.get("name", "").strip()
    if not name or len(name) > 60:
        flash("Enter a service name (up to 60 characters).", "danger")
        return redirect(url_for("services_list"))
    s.name = name
    s.uses_stage = request.form.get("uses_stage") == "on"
    s.is_active = request.form.get("is_active") == "on"  # unticked boxes are not sent
    try:
        db.session.commit()
        flash(f"Service “{name}” saved.", "success")
    except IntegrityError:
        db.session.rollback()
        flash(f"A service named “{name}” already exists.", "danger")
    return redirect(url_for("services_list"))

# Delete a service with no associated tickets.
@app.post("/staff/services/<int:service_id>/delete")
def service_delete(service_id):
    s = db.get_or_404(Service, service_id)
    name = s.name  # read it before the row is gone
    # Protect services with ticket history.
    if s.tickets:
        flash(f"“{name}” has tickets, so it cannot be deleted. Turn it off instead.", "danger")
        return redirect(url_for("services_list"))
    db.session.delete(s)
    try:
        db.session.commit()
        flash(f"Service “{name}” deleted.", "warning")
    except IntegrityError:
        db.session.rollback()
        flash(f"“{name}” is still in use, so it cannot be deleted.", "danger")
    return redirect(url_for("services_list"))

# ===== REPORTS AND STATISTICS =====

# Display daily totals, service waits, and busiest hours.
@app.get("/staff/reports")
def staff_reports():
    return render_template("reports.html", days=daily_summary(),
                           services=services_today(), hours=busiest_hours())

#database
# ===== DATABASE SEEDING =====

# Add missing starter services.
@app.cli.command("seed")
def seed():
    """Add the starting services if they are not there yet."""
    starting = [
        ("Buy merch", True),         # asks "still browsing or ready to pay?"
        ("Claim pre-order", False),  # no browsing question
    ]
    for name, uses_stage in starting:
        exists = db.session.scalar(db.select(Service).filter_by(name=name))
        if exists is None:
            db.session.add(Service(name=name, uses_stage=uses_stage))
    db.session.commit()
    print("Services are ready.")

#time
# ===== TEMPLATE FILTERS =====
PH_TIME = timezone(timedelta(hours=8))  # Philippine time has no daylight saving


# Format database timestamps in Philippine time.
@app.template_filter("local")
def local_time(value):
    """Show a database time in Philippine time, e.g. Nov 05, 08:01 AM."""
    return value.astimezone(PH_TIME).strftime("%b %d, %I:%M %p") if value else ""

# Format a ticket ID as a display code.
@app.template_filter("code")
def ticket_code(ticket_id):
    return f"A-{ticket_id:03d}"
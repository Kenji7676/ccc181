from sqlalchemy import case, text

from models import Ticket, User, db


def queue_order():
    """Call order: paying customers first, then whoever joined earliest."""
    return (case((Ticket.stage == "paying", 0), else_=1), Ticket.created_at, Ticket.id)


WAITING_LIST = text("""
    SELECT t.id,
           u.name  AS person,
           s.name  AS service,
           t.service_id,
           t.status,
           t.stage,
           t.created_at,
           t.called_at
    FROM tickets t
    JOIN users u    ON u.id = t.user_id
    JOIN services s ON s.id = t.service_id
    WHERE t.status IN ('waiting', 'called')
      AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
    ORDER BY CASE WHEN t.stage = 'paying' THEN 0 ELSE 1 END, t.created_at, t.id
""")


def waiting_list(service_id=None):
    rows = db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()
    return [{**r, "code": f"A-{r['id']:03d}"} for r in rows]


POSITION = text("""
    WITH line AS (
        SELECT id,
               ROW_NUMBER() OVER (
                   PARTITION BY service_id
                   ORDER BY CASE WHEN stage = 'paying' THEN 0 ELSE 1 END, created_at, id
               ) AS position,
               COUNT(*) OVER (PARTITION BY service_id) AS in_line
        FROM tickets
        WHERE status = 'waiting'
    )
    SELECT position, in_line FROM line WHERE id = :ticket_id
""")


def queue_position(ticket_id):
    """Return (position, in_line) for a waiting ticket, or (None, None) if it is not waiting."""
    row = db.session.execute(POSITION, {"ticket_id": ticket_id}).first()
    return (row.position, row.in_line) if row else (None, None)
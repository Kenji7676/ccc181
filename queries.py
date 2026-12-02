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
    return db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()
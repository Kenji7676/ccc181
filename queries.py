from sqlalchemy import case, func, text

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
           t.created_at < now() - (
               SELECT AVG(called_at - created_at)
               FROM tickets
               WHERE called_at IS NOT NULL
           ) AS waiting_long,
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

DAILY_SUMMARY = text("""
    WITH daily AS (
        SELECT (created_at AT TIME ZONE 'Asia/Manila')::date AS day,
               COUNT(*)                                     AS joined,
               COUNT(*) FILTER (WHERE status = 'served')    AS served,
               COUNT(*) FILTER (WHERE status = 'no-show')   AS no_show,
               COUNT(*) FILTER (WHERE status = 'left')      AS left_queue
        FROM tickets
        GROUP BY 1
    )
    SELECT day, joined, served, no_show, left_queue,
           ROUND(100.0 * served / joined, 1) AS served_pct
    FROM daily
    ORDER BY day DESC
    LIMIT 7
""")


def daily_summary():
    return db.session.execute(DAILY_SUMMARY).mappings().all()


SERVICES_TODAY = text("""
    SELECT s.name,
           COUNT(t.id) AS tickets,
           AVG(t.called_at - t.created_at) AS avg_wait
    FROM services s
    LEFT JOIN tickets t
           ON t.service_id = s.id
          AND (t.created_at AT TIME ZONE 'Asia/Manila')::date
              = (now() AT TIME ZONE 'Asia/Manila')::date
    GROUP BY s.name
    ORDER BY tickets DESC, s.name
""")


def services_today():
    return db.session.execute(SERVICES_TODAY).mappings().all()

BUSIEST_HOURS = text("""
    SELECT EXTRACT(HOUR FROM created_at AT TIME ZONE 'Asia/Manila')::int AS hour,
           COUNT(*) AS joined
    FROM tickets
    WHERE created_at >= now() - INTERVAL '30 days'
    GROUP BY 1
    ORDER BY joined DESC, hour
    LIMIT 5
""")


def busiest_hours():
    return db.session.execute(BUSIEST_HOURS).mappings().all()

def call_next(service_id=None):
    """Call the next waiting ticket. Two staff can never get the same one."""
    stmt = (db.select(Ticket)
            .where(Ticket.status == "waiting")
            .order_by(*queue_order())
            .limit(1)
            .with_for_update(skip_locked=True))
    if service_id:
        stmt = stmt.where(Ticket.service_id == service_id)
    t = db.session.scalars(stmt).first()
    if t is None:
        return None
    t.status = "called"
    t.called_at = func.now()
    db.session.commit()
    return t
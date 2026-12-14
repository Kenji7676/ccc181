from sqlalchemy import case, func, text

from models import Ticket, User, db


# ===== QUEUE ORDER AND POSITION =====

# Rank browsing last, then sort by arrival and ID.
def queue_order():
    """Call order: paying customers first, then whoever joined earliest."""
    return (case((Ticket.stage == "browsing", 1), else_=0), Ticket.created_at, Ticket.id)


# Retrieve waiting and called tickets for the dashboard.
WAITING_LIST = text("""
    SELECT t.id,
           u.name  AS person,
           s.name  AS service,
           t.service_id,
           t.status,
           t.stage,
           t.created_at,
           -- Flag tickets older than the average wait before calling.
           t.created_at < now() - (
               SELECT AVG(called_at - created_at)
               FROM tickets
               WHERE called_at IS NOT NULL
           ) AS waiting_long,
           t.called_at
    FROM tickets t
    -- Look up customer and service names.
    JOIN users u    ON u.id = t.user_id
    JOIN services s ON s.id = t.service_id
    -- Keep active tickets and apply the optional service filter.
    WHERE t.status IN ('waiting', 'called')
      AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
    -- Rank browsing last, then sort by arrival and ID.
    ORDER BY CASE WHEN t.stage = 'browsing' THEN 1 ELSE 0 END, t.created_at, t.id
""")


# Load dashboard tickets and format their display codes.
def waiting_list(service_id=None):
    rows = db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()
    return [{**r, "code": f"A-{r['id']:03d}"} for r in rows]


# Calculate a waiting ticket's position within its service.
POSITION = text("""
    WITH line AS (
        SELECT id,
               -- Rank paying first, then sort by arrival and ID.
               ROW_NUMBER() OVER (
                   PARTITION BY service_id
                   ORDER BY CASE WHEN stage = 'paying' THEN 0 ELSE 1 END, created_at, id
               ) AS position,
               -- Count all waiting tickets in each service.
               COUNT(*) OVER (PARTITION BY service_id) AS in_line
        FROM tickets
        WHERE status = 'waiting'
    )
    -- Select the requested ticket after ranking the full queue.
    SELECT position, in_line FROM line WHERE id = :ticket_id
""")


# Retrieve the ticket's queue position and service total.
def queue_position(ticket_id):
    """Return (position, in_line) for a waiting ticket, or (None, None) if it is not waiting."""
    row = db.session.execute(POSITION, {"ticket_id": ticket_id}).first()
    return (row.position, row.in_line) if row else (None, None)

# ===== REPORT QUERIES =====

# Summarize ticket outcomes by Philippine calendar day.
DAILY_SUMMARY = text("""
    WITH daily AS (
        -- Convert creation times to Philippine dates.
        SELECT (created_at AT TIME ZONE 'Asia/Manila')::date AS day,
               COUNT(*)                                     AS joined,
               -- Count tickets by outcome.
               COUNT(*) FILTER (WHERE status = 'served')    AS served,
               COUNT(*) FILTER (WHERE status = 'no-show')   AS no_show,
               COUNT(*) FILTER (WHERE status = 'left')      AS left_queue
        FROM tickets
        GROUP BY 1
    )
    SELECT day, joined, served, no_show, left_queue,
           -- Calculate the share of joined tickets that were served.
           ROUND(100.0 * served / joined, 1) AS served_pct
    FROM daily
    ORDER BY day DESC
    -- Keep the seven most recent days with joins.
    LIMIT 7
""")


# Fetch daily ticket counts and served percentages.
def daily_summary():
    return db.session.execute(DAILY_SUMMARY).mappings().all()


# Summarize today's ticket volume and wait by service.
SERVICES_TODAY = text("""
    SELECT s.name,
           COUNT(t.id) AS tickets,
           -- Average the wait from joining to being called.
           AVG(t.called_at - t.created_at) AS avg_wait
    FROM services s
    -- Include services with zero tickets today.
    LEFT JOIN tickets t
           ON t.service_id = s.id
          -- Filter by today's date in Philippine time.
          AND (t.created_at AT TIME ZONE 'Asia/Manila')::date
              = (now() AT TIME ZONE 'Asia/Manila')::date
    GROUP BY s.name
    ORDER BY tickets DESC, s.name
""")


# Fetch today's volume and average wait per service.
def services_today():
    return db.session.execute(SERVICES_TODAY).mappings().all()

# Rank hours of the day by ticket volume.
BUSIEST_HOURS = text("""
    -- Group joins by hour in Philippine time.
    SELECT EXTRACT(HOUR FROM created_at AT TIME ZONE 'Asia/Manila')::int AS hour,
           COUNT(*) AS joined
    FROM tickets
    -- Include joins from the last 30 days.
    WHERE created_at >= now() - INTERVAL '30 days'
    GROUP BY 1
    ORDER BY joined DESC, hour
    -- Keep the five busiest hours.
    LIMIT 5
""")


# Fetch the five hours with the most joins.
def busiest_hours():
    return db.session.execute(BUSIEST_HOURS).mappings().all()

# ===== CALL NEXT TRANSACTION =====

# Claim and call the next eligible waiting ticket.
def call_next(service_id=None):
    """Call the next waiting ticket. Two staff can never get the same one."""
    # Select one waiting ticket in priority order.
    stmt = (db.select(Ticket)
            .where(Ticket.status == "waiting")
            .order_by(*queue_order())
            .limit(1)
            # Skip rows already locked by another transaction.
            .with_for_update(skip_locked=True))
    # Restrict the call to the selected service.
    if service_id:
        stmt = stmt.where(Ticket.service_id == service_id)
    t = db.session.scalars(stmt).first()
    if t is None:
        return None
    # Save the called status and timestamp together.
    t.status = "called"
    t.called_at = func.now()
    db.session.commit()
    return t
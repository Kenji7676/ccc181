## 2a. See the probpem

**Before:** The dashboard ran 4 SELECT statements per page load: one for the tickets, one for their services, one for their users, and one for the service dropdown. My Week 4 code already used `selectinload`, so it avoided the N+1 problem of one query per ticket. It still needed 3 queries just to build the list.

**After:** 2 SELECTs per dashboard load (the three-table join of tickets, users and services, and the service dropdown). The join returns each ticket's person, service and status in one round trip, so `selectinload` is no longer needed. That cuts the queries to fetch the list from 3 to 1.

**Row-count check:**

| Source | Count |
| --- | --- |
| psql: `SELECT count(*) FROM tickets WHERE status IN ('waiting', 'called');` | 5 |
| Rows on the dashboard (Called + Ready to pay + Waiting) | 5 |

## 4e Check the numbers

### Daily summary

```sql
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
```

### Today by service

```sql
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
```

### Busiest hours

```sql
SELECT EXTRACT(HOUR FROM created_at AT TIME ZONE 'Asia/Manila')::int AS hour,
       COUNT(*) AS joined
FROM tickets
WHERE created_at >= now() - INTERVAL '30 days'
GROUP BY 1
ORDER BY joined DESC, hour
LIMIT 5
```

### 

The counts match, so the join returned every active ticket exactly once.

| Query | Expected (by hand) | Actual | Match? |
| --- | --- | --- | --- |
| Daily summary, today | joined 5, served 2, left 1, 40.0% | joined 5, served 2, left 1 | Yes |
| Today by service | Buy merch 3, Claim pre-order 2, Test service 0 | Buy merch 3, Claim pre-order 2, Test service 0 | |
| Busiest hours (staff persona report) | All 5 tickets joined in the same hour, so that hour shows 5 | All 5 tickets joined at 13:00, so that hour shows 5 | Yes |
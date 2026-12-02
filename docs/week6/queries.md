## 2a. See the probpem

**Before:** The dashboard ran 4 SELECT statements per page load: one for the tickets, one for their services, one for their users, and one for the service dropdown. My Week 4 code already used `selectinload`, so it avoided the N+1 problem of one query per ticket. It still needed 3 queries just to build the list.

**After:** 2 SELECTs per dashboard load (the three-table join of tickets, users and services, and the service dropdown). The join returns each ticket's person, service and status in one round trip, so `selectinload` is no longer needed. That cuts the queries to fetch the list from 3 to 1.

**Row-count check:**

| Source | Count |
| --- | --- |
| psql: `SELECT count(*) FROM tickets WHERE status IN ('waiting', 'called');` | 5 |
| Rows on the dashboard (Called + Ready to pay + Waiting) | 5 |

The counts match, so the join returned every active ticket exactly once.
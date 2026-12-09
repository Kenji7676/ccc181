# Lang-Q-t: Queries, Concurrency, Performance and API Report

## Title details

| | |
| --- | --- |
| **App name** | Lang-Q-t |
| **Setting** | Langkit University Shop (virtual queue for buying merch and claiming pre-orders) |
| **Full name** | Kenneth Jerome C. Gloria |
| **Student ID** | 2024-0006 |
| **Section** | CS3B |
| **Date** | December 9, 2026 (confirm submission date) |
| **Pull request** | https://github.com/Kenji7676/ccc181/pull/7 |

## Plan

My app replaces the physical line at the Langkit University Shop with a virtual queue. Customers join a service, check their position and leave when necessary. Staff manage the queue, prioritize customers ready to pay, call the next customer and record the outcome of each ticket. The database also keeps historical tickets for staff reports.

For this activity, the proposed focus is to compute queue positions and reports using database queries, check the correctness of the results, protect queue operations against concurrent requests, measure query performance and expose the queue through a JSON REST API for the future Flutter app.

- [plan.md](plan.md)
- [docs/api.md](../api.md)

> TODO: Confirm this summary against the actual plan.md. Links assume this report is in a week-specific folder under docs.

## Queries

The SQL below is proposed PostgreSQL SQL based on the existing schema (`users`, `services`, `tickets`). Replace it with the exact SQL used by the application (or compiled SQLAlchemy statements) and attach the actual screenshots. Report 1 and Report 2 are proposed topics because the activity's plan was not supplied.

### Join

```sql
SELECT t.id, u.name AS customer, u.student_id,
       s.name AS service, t.stage, t.status, t.created_at
FROM tickets AS t
JOIN users AS u ON u.id = t.user_id
JOIN services AS s ON s.id = t.service_id
WHERE t.status IN ('waiting', 'called')
ORDER BY t.created_at, t.id;
```

**Requirement:** FR-04. Staff can see the queue together with the customer's details and service name without duplicating that information in the tickets table.

**App location:** Staff dashboard.

### Window function

```sql
SELECT id, service_id, stage,
       ROW_NUMBER() OVER (
           PARTITION BY service_id
           ORDER BY CASE WHEN stage = 'paying' THEN 0 ELSE 1 END,
                    created_at, id
       ) AS position,
       COUNT(*) OVER (PARTITION BY service_id) AS in_line
FROM tickets
WHERE status = 'waiting';
```

**Requirement:** FR-02 and FR-06. Customers can see their queue position, with ready-to-pay customers ahead of browsing customers. Each service has its own queue and ticket ID breaks timestamp ties.

**App location:** My place / queue page.

### Report 1: Ticket outcomes by service

```sql
SELECT s.id, s.name,
       COUNT(t.id) FILTER (WHERE t.status = 'served') AS served,
       COUNT(t.id) FILTER (WHERE t.status = 'no-show') AS no_shows,
       COUNT(t.id) FILTER (WHERE t.status = 'left') AS left_queue
FROM services AS s
LEFT JOIN tickets AS t ON t.service_id = s.id
GROUP BY s.id, s.name
ORDER BY s.name;
```

**Requirement served:** Staff need historical queue outcomes to assess service demand and customer departures. Confirm the exact reporting requirement ID against requirements.md.


### Report 2: Average waiting time by service

```sql
SELECT s.id, s.name,
       ROUND(AVG(EXTRACT(EPOCH FROM
           (t.called_at - t.created_at)) / 60), 2) AS avg_wait_minutes
FROM services AS s
LEFT JOIN tickets AS t ON t.service_id = s.id
GROUP BY s.id, s.name
ORDER BY s.name;
```

**Requirement served:** Staff can measure waiting time and identify services that need attention. Tickets never called are excluded from the average because their called_at is NULL. Confirm the exact requirement ID.


### Subquery

```sql
SELECT s.id, s.name
FROM services AS s
WHERE EXISTS (
    SELECT 1 FROM tickets AS t
    WHERE t.service_id = s.id AND t.status = 'waiting'
);
```

**Requirement:** Supports FR-04 and FR-05 by identifying services with customers waiting to be called.


### Persona report: Lola's daily service summary

Lola needs to know how many customers were served, were no-shows or left, and how long customers waited before being called. This follows the report proposed in my Week 4 reflection. The reporting date here is the date the ticket was created in Philippine local time.

```sql
SELECT (t.created_at AT TIME ZONE 'Asia/Manila')::date AS day,
       s.id, s.name AS service,
       COUNT(*) FILTER (WHERE t.status = 'served') AS served,
       COUNT(*) FILTER (WHERE t.status = 'no-show') AS no_shows,
       COUNT(*) FILTER (WHERE t.status = 'left') AS left_queue,
       ROUND(AVG(EXTRACT(EPOCH FROM
           (t.called_at - t.created_at)) / 60), 2) AS avg_wait_minutes
FROM tickets AS t
JOIN services AS s ON s.id = t.service_id
GROUP BY day, s.id, s.name
ORDER BY day DESC, s.name;
```

**Requirement served:** Lola's need to shorten queueing time and track daily outcomes for each service. Confirm the requirement ID.


## Correctness

Replace this suggested test matrix with the actual expected-versus-actual table from Part 4. The actual results are not available in the supplied report.

| Test | Expected | Actual | Result |
| --- | --- | --- | --- |
| Join | Each selected ticket has its matching customer and service | [Actual] | Pending |
| Window function | Paying tickets precede browsing tickets; ties use creation time and ID | [Actual] | Pending |
| Separate services | Position starts at 1 independently for each service | [Actual] | Pending |
| Report 1 | Outcome counts match the known test data | [Actual] | Pending |
| Report 2 | Average wait matches the manually calculated value | [Actual] | Pending |
| Subquery | Only services with waiting tickets appear | [Actual] | Pending |
| Persona report | Daily counts and average wait match the manually calculated values | [Actual] | Pending |

## Concurrency

### Two-terminal test

The race in Lang-Q-t happens when two staff members press Call next for the same service at nearly the same time. Without locking, both could select the same waiting ticket before either changes its status. Both staff members would then call the same customer.

The API documentation describes a solution using `FOR UPDATE SKIP LOCKED`. The selection and update must occur in the same database transaction. The following is an example reproduction; verify it against the real implementation in queries.py and use a test database with at least two waiting tickets for service 1.

**Terminal 1**

```sql
BEGIN;
SELECT id FROM tickets
WHERE service_id = 1 AND status = 'waiting'
ORDER BY CASE WHEN stage = 'paying' THEN 0 ELSE 1 END,
         created_at, id
LIMIT 1 FOR UPDATE SKIP LOCKED;
-- Keep the transaction open.
```

**Terminal 2** (while terminal 1 is still open)

```sql
BEGIN;
SELECT id FROM tickets
WHERE service_id = 1 AND status = 'waiting'
ORDER BY CASE WHEN stage = 'paying' THEN 0 ELSE 1 END,
         created_at, id
LIMIT 1 FOR UPDATE SKIP LOCKED;
```

**Expected:** Terminal 2 selects a different waiting ticket, or no row if no other ticket is available. In the application, each transaction updates its selected ticket to called before committing. Roll back both demonstration transactions when finished.


![Terminal 1](screenshots/first-terminal.png)
![Terminal 2](screenshots/second-terminal.png)

### Race in my setting

Another race is a student submitting the Join form twice or using two browser tabs. Both requests might pass the Flask check for an existing ticket before either inserts a row. My Week 4 schema includes the partial unique index `one_active_ticket_per_service` on `(user_id, service_id)` for waiting and called tickets. This protects FR-12 at the database level. The API catches an integrity error and returns 409 Conflict when a duplicate active ticket is rejected.

## Performance

### Before optimization

Proposed benchmark for the call-next selection query, if this is the query chosen in Part 6:

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM tickets
WHERE service_id = 1 AND status = 'waiting'
ORDER BY CASE WHEN stage = 'paying' THEN 0 ELSE 1 END,
         created_at, id
LIMIT 1;
```
```text
                                                  QUERY PLAN
----------------------------------------------------------------------------------------------------------------------------------------------
 Sort  (cost=113.73..113.80 rows=29 width=12) (actual time=0.439..0.441 rows=24 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 25kB
   ->  Bitmap Heap Scan on tickets  (cost=8.80..113.03 rows=29 width=12) (actual time=0.307..0.316 rows=24 loops=1)
         Recheck Cond: ((service_id = 2) AND ((status)::text = ANY ('{waiting,called}'::text[])))
         Filter: ((status)::text = 'waiting'::text)
         Heap Blocks: exact=3
         ->  Bitmap Index Scan on one_active_ticket_per_service  (cost=0.00..8.79 rows=29 width=0) (actual time=0.270..0.271 rows=24 loops=1)
               Index Cond: (service_id = 2)
 Planning Time: 0.977 ms
 Execution Time: 0.783 ms
(11 rows)
```

### After optimization

A candidate index that matches the service filter and queue ordering is:

```sql
CREATE INDEX idx_tickets_waiting_queue
ON tickets (service_id,
    (CASE WHEN stage = 'paying' THEN 0 ELSE 1 END),
    created_at, id)
WHERE status = 'waiting';
```
```text
                                                             QUERY PLAN
-----------------------------------------------------------------------------------------------------------------------------------
 Sort  (cost=109.30..109.37 rows=29 width=12) (actual time=0.437..0.439 rows=24 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 25kB
   ->  Bitmap Heap Scan on tickets  (cost=4.37..108.59 rows=29 width=12) (actual time=0.302..0.364 rows=24 loops=1)
         Recheck Cond: ((service_id = 2) AND ((status)::text = 'waiting'::text))
         Heap Blocks: exact=3
         ->  Bitmap Index Scan on ix_tickets_waiting  (cost=0.00..4.36 rows=29 width=0) (actual time=0.266..0.267 rows=24 loops=1)
               Index Cond: (service_id = 2)
 Planning Time: 4.784 ms
 Execution Time: 0.653 ms
(10 rows)
```

## API

**Base URL:** `http://127.0.0.1:5000/api/v1`

Full documentation: [docs/api.md](../api.md).

| Method and path | Purpose | Success | Errors |
| --- | --- | --- | --- |
| `GET /services` | List active services | 200 | |
| `GET /services/{id}` | One service | 200 | 404 |
| `POST /services` | Create a service | 201 | 400, 409, 422 |
| `PATCH /services/{id}` | Change a service's name or flags | 200 | 400, 404, 409, 422 |
| `GET /tickets` | List tickets, filtered and paged | 200 | 400 |
| `GET /tickets/{id}` | One ticket with its position | 200 | 404 |
| `POST /tickets` | Join the queue | 201 | 400, 409, 422 |
| `PATCH /tickets/{id}` | Change a ticket's status | 200 | 404, 409, 422 |
| `DELETE /tickets/{id}` | Remove a ticket | 204 | 404 |
| `POST /services/{id}/call-next` | Call the next waiting ticket for a service | 200 | 404, 409 |

The table follows the documented API contract; unexpected server failures may return 500. Service deactivation uses PATCH. PUT on an existing ticket route is unsupported and returns 405.

### Success response

`POST /api/v1/services` created the Washing service with ID 3 and returned 201 Created in the previously supplied Postman screenshot.

![Successful service creation in Postman](screenshots/api-success.png)

### Error response

Suggested evidence: `GET /api/v1/tickets/99999`, provided this ID does not exist, should return 404 Not Found with the JSON error format.

```json
{ "title": "Not Found", "status": 404 }
```
![Error service request in Postman](screenshots/api-failure.png)

## Tests

The collection should test successful requests as well as intentional errors, including invalid data, duplicate tickets, missing resources and unsupported methods. An expected error counts as a passing test when its assertion checks the correct response code.

**Result:** ![Postman resulta](screenshots/postman-results.png)

## Reflection

**Hardest this week:** One difficulty I encountered was getting Postman requests to match the routes registered in Flask. I received 405 errors when trying to create or update services because those methods were not supported by the original API. I also encountered 404 errors when requesting individual services and tickets, and 409 when trying to create another active ticket. Running the collection introduced another problem: some requests had empty URLs even though individual requests worked. These problems helped me understand the difference between a routing error, a missing resource, a database conflict and a collection configuration error. 

**One thing I would change before Flutter uses the API:** I would add authentication and role-based authorization for staff operations. Customers should be able to join the queue and access their own tickets, but only authorized staff should be able to call customers, change service settings or remove tickets. This would make it safer to expose the API to a mobile client.

## Declaration

| Tool | Purpose and sections assisted |
| --- | --- |
| ChatGPT (OpenAI) | Helped troubleshoot Flask and Postman, and restructure this report. |
| Claude (Anthropic) | Activity explanations, ERD, validation tests and report wording. |


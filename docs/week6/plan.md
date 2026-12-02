## 1a. The questions my app asks

| Question | Who asks | Requirement | Kind of query |
| --- | --- | --- | --- |
| Who is waiting, with name and service? | Staff (Lola) | FR-04 | JOIN of three tables |
| What number am I, out of how many? | Customer (Ben) | FR-02, FR-06 | Window function (paying first) |
| How many joined, were served, left or no-showed each day? | Staff (Lola) | FR-05 | Aggregate with FILTER, in a CTE |
| Which services had tickets today, including empty ones? | Staff (Lola) | FR-09 | LEFT JOIN with GROUP BY |
| Who has waited longer than average? | Staff (Lola) | FR-04 | Scalar subquery |
| Per service and day: served, no-show, left and average minutes to be called | Staff (Lola) | FR-05 | GROUP BY (my Week 4 reflection) |
| Can two staff call the same ticket? | Staff | NFR-02 | `FOR UPDATE SKIP LOCKED` |


## 1b. My API endpoints

| Method and path | Purpose | Success | Errors | Requirement |
| --- | --- | --- | --- | --- |
| `GET /api/v1/services` | List active services | 200 | | FR-01, FR-09 |
| `POST /api/v1/services` | Add a service (my own resource) | 201 | 400, 409, 422 | FR-09 |
| `PATCH /api/v1/services/{id}` | Rename or switch a service off | 200 | 404, 409, 422 | FR-09 |
| `GET /api/v1/tickets?status=waiting` | List tickets, filtered and paged, in queue order | 200 | 400 | FR-04 |
| `POST /api/v1/tickets` | Join the queue | 201 | 400, 409, 422 | FR-01, FR-08, FR-12 |
| `GET /api/v1/tickets/{id}` | One ticket with its position | 200 | 404 | FR-02 |
| `PATCH /api/v1/tickets/{id}` | Change status, or `stage` to `paying` | 200 | 400, 404, 409, 422 | FR-03, FR-05, FR-07 |
| `DELETE /api/v1/tickets/{id}` | Remove a mistaken ticket | 204 | 404 | FR-05 |
| `POST /api/v1/services/{id}/call-next` | Call the next ticket for a service | 200 | 404, 409 | FR-05, FR-06, NFR-02 |
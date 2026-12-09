
# Lang-Q-t API

A JSON API for the Lang-Q-t queue app. Other programs can list and manage services, join the queue, read tickets, change their status, remove tickets and call the next ticket.

**Base URL:** `http://127.0.0.1:5000/api/v1`

## Endpoints

All paths in the following table are relative to the base URL.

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

Unexpected server errors may return 500 for any endpoint.

## Conventions

- Requests with a body must send JSON with `Content-Type: application/json`.
- Keys are `snake_case`. Times are ISO 8601 strings with a time zone, for example `2026-12-09T01:15:02.481923+00:00`.
- A ticket's `status` is one of `waiting`, `called`, `served`, `no-show` or `left`.
- A ticket's `stage` is `browsing`, `paying`, or `null` for services that do not require a stage.
- Path parameters such as `{id}` must be replaced with an integer ID.
- Every error uses the same JSON shape. `errors` appears only when there are field-level messages:

```json
{
  "title": "Invalid ticket.",
  "status": 422,
  "errors": {
    "service_id": "No such service."
  }
}
```

| Code | Meaning in this API |
| --- | --- |
| 200 | OK |
| 201 | Created. Ticket creation includes a Location header pointing to the new ticket |
| 204 | Deleted. The body is empty |
| 400 | The request cannot be read, is not a JSON object, or contains an unknown filter value |
| 404 | No such item or URL |
| 405 | Wrong HTTP method for that URL |
| 409 | The request is valid but conflicts with the current state |
| 422 | Valid JSON, but a value is wrong. Field messages are in `errors` |
| 500 | Server error. The message never shows internal details |

**The ticket object** returned by the ticket endpoints:

```json
{
  "id": 12,
  "code": "A-012",
  "status": "waiting",
  "stage": "browsing",
  "service_id": 1,
  "service": "Buy merch",
  "position": 3,
  "in_line": 3,
  "created_at": "2026-12-09T01:15:02.481923+00:00",
  "called_at": null,
  "served_at": null
}
```

`position` and `in_line` are `null` unless the ticket is `waiting`.

**The service object** returned by the service endpoints:

```json
{
  "id": 1,
  "name": "Buy merch",
  "uses_stage": true,
  "is_active": true
}
```

---

## Services

### GET /services

List all active services, ordered by name.

**Parameters**

- Path parameters: None.
- Query parameters: None.
- Request body: None.

**Example request**

```http
GET /api/v1/services
```

**200 OK**

```json
[
  {
    "id": 1,
    "name": "Buy merch",
    "uses_stage": true,
    "is_active": true
  },
  {
    "id": 2,
    "name": "Claim pre-order",
    "uses_stage": false,
    "is_active": true
  }
]
```

If there are no active services, the endpoint returns an empty array with status 200.

**Example error request**

```http
GET /api/v1/services
```

If an unexpected database or server error occurs:

**500 Internal Server Error**

```json
{
  "title": "Something went wrong.",
  "status": 500
}
```

### GET /services/{id}

Get one service using its ID.

**Parameters**

| Parameter | Location | Required | Notes |
| --- | --- | --- | --- |
| `id` | Path | Yes | Integer ID of the service |

No query parameters or request body.

**Example request**

```http
GET /api/v1/services/3
```

**200 OK**

```json
{
  "id": 3,
  "name": "Washing",
  "uses_stage": false,
  "is_active": true
}
```

**Example error request**

```http
GET /api/v1/services/99999
```

**404 Not Found**

```json
{
  "title": "Not Found",
  "status": 404
}
```

### POST /services

Create a new service.

No path or query parameters.

**Body**

```json
{
  "name": "Washing",
  "uses_stage": false
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | Yes | Text, up to 60 characters, must be unique |
| `uses_stage` | No | `true` or `false`. Defaults to `false` |

**Example request**

```http
POST /api/v1/services
Content-Type: application/json

{
  "name": "Washing",
  "uses_stage": false
}
```

**201 Created**

```json
{
  "id": 3,
  "name": "Washing",
  "uses_stage": false,
  "is_active": true
}
```

**Example error request**

```http
POST /api/v1/services
Content-Type: application/json

{
  "name": ""
}
```

**422 Unprocessable Entity**

```json
{
  "title": "Invalid service.",
  "status": 422,
  "errors": {
    "name": "Required, up to 60 characters."
  }
}
```

**Example error request (duplicate service)**

```http
POST /api/v1/services
Content-Type: application/json

{
  "name": "Washing"
}
```

**409 Conflict** (the name already exists)

```json
{
  "title": "A service with that name already exists.",
  "status": 409
}
```

A body that is not a JSON object returns **400 Bad Request**:

```json
{
  "title": "Body must be a JSON object.",
  "status": 400
}
```

### PATCH /services/{id}

Change any of `name`, `uses_stage` and `is_active`. Fields that are left out stay as they are.

Setting `is_active` to `false` deactivates the service without permanently removing its record.

**Parameters**

| Parameter | Location | Required | Notes |
| --- | --- | --- | --- |
| `id` | Path | Yes | Integer ID of the service |

No query parameters.

**Body**

```json
{
  "is_active": false
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | No | New service name |
| `uses_stage` | No | Whether the service requires a stage |
| `is_active` | No | Whether the service is active |

At least one field must be provided.

**Example request**

```http
PATCH /api/v1/services/3
Content-Type: application/json

{
  "is_active": false
}
```

**200 OK**

```json
{
  "id": 3,
  "name": "Washing",
  "uses_stage": false,
  "is_active": false
}
```

**Example error request**

```http
PATCH /api/v1/services/3
Content-Type: application/json

{
  "is_active": "false"
}
```

**422 Unprocessable Entity**

```json
{
  "title": "Invalid service.",
  "status": 422,
  "errors": {
    "is_active": "Must be true or false."
  }
}
```

Other errors:

- **404 Not Found** if the service does not exist.
- **409 Conflict** if the new name is already taken.
- **400 Bad Request** if the body is empty or not a JSON object.

---

## Tickets

### GET /tickets

List tickets in chronological order (oldest first), with filtering and pagination.

No path parameters or request body.

**Query parameters**

| Query parameter | Default | Notes |
| --- | --- | --- |
| `status` | `waiting` | One of `waiting`, `called`, `served`, `no-show`, `left` |
| `service_id` | All services | Only tickets for this service |
| `limit` | 20 | From 1 to 100 |
| `offset` | 0 | How many tickets to skip |

**Example request**

```http
GET /api/v1/tickets?status=waiting&service_id=1&limit=2
```

**200 OK**

```json
{
  "items": [
    {
      "id": 6,
      "code": "A-006",
      "status": "waiting",
      "stage": "browsing",
      "service_id": 1,
      "service": "Buy merch",
      "position": 1,
      "in_line": 2,
      "created_at": "2026-12-09T01:07:41.714201+00:00",
      "called_at": null,
      "served_at": null
    },
    {
      "id": 8,
      "code": "A-008",
      "status": "waiting",
      "stage": "paying",
      "service_id": 1,
      "service": "Buy merch",
      "position": 2,
      "in_line": 2,
      "created_at": "2026-12-09T01:08:13.467330+00:00",
      "called_at": null,
      "served_at": null
    }
  ],
  "total": 2,
  "limit": 2,
  "offset": 0
}
```

| Response field | Description |
| --- | --- |
| `items` | Array of tickets matching the filters |
| `total` | Total number of matching tickets before pagination |
| `limit` | Maximum number of tickets returned |
| `offset` | Number of tickets skipped |

**Example error request**

```http
GET /api/v1/tickets?status=nope
```

**400 Bad Request**

```json
{
  "title": "Unknown status 'nope'.",
  "status": 400
}
```

### GET /tickets/{id}

Get one ticket, including its position in line.

**Parameters**

| Parameter | Location | Required | Notes |
| --- | --- | --- | --- |
| `id` | Path | Yes | Integer ID of the ticket |

No query parameters or request body.

**Example request**

```http
GET /api/v1/tickets/6
```

**200 OK**

```json
{
  "id": 6,
  "code": "A-006",
  "status": "waiting",
  "stage": "browsing",
  "service_id": 1,
  "service": "Buy merch",
  "position": 1,
  "in_line": 2,
  "created_at": "2026-12-09T01:07:41.714201+00:00",
  "called_at": null,
  "served_at": null
}
```

**Example error request**

```http
GET /api/v1/tickets/99999
```

**404 Not Found**

```json
{
  "title": "Not Found",
  "status": 404
}
```

### POST /tickets

Create a ticket and join the queue.

A student cannot have more than one waiting or called ticket for the same service.

No path or query parameters.

**Body**

```json
{
  "name": "Ana",
  "student_id": "2024-0001",
  "service_id": 1,
  "stage": "browsing"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | Yes | Text, up to 80 characters |
| `student_id` | Yes | Format `2024-0001` |
| `service_id` | Yes | Integer ID of an active service |
| `stage` | Only for services that require it | `browsing` or `paying` |

**Example request**

```http
POST /api/v1/tickets
Content-Type: application/json

{
  "name": "Ana",
  "student_id": "2024-0001",
  "service_id": 1,
  "stage": "browsing"
}
```

**201 Created**

`Location: /api/v1/tickets/12`

```json
{
  "id": 12,
  "code": "A-012",
  "status": "waiting",
  "stage": "browsing",
  "service_id": 1,
  "service": "Buy merch",
  "position": 3,
  "in_line": 3,
  "created_at": "2026-12-09T01:15:02.481923+00:00",
  "called_at": null,
  "served_at": null
}
```

**Example error request**

```http
POST /api/v1/tickets
Content-Type: application/json

{
  "name": "",
  "student_id": "invalid",
  "service_id": 99999
}
```

**422 Unprocessable Entity**

```json
{
  "title": "Invalid ticket.",
  "status": 422,
  "errors": {
    "name": "Required, up to 80 characters.",
    "student_id": "Use the format 2024-0001.",
    "service_id": "No such service."
  }
}
```

**Example error request (duplicate active ticket)**

```http
POST /api/v1/tickets
Content-Type: application/json

{
  "name": "Ana",
  "student_id": "2024-0001",
  "service_id": 1,
  "stage": "browsing"
}
```

**409 Conflict** (the student already has a waiting or called ticket for this service)

```json
{
  "title": "This student already has an active ticket for this service.",
  "status": 409
}
```

A body that is not a JSON object returns **400 Bad Request**:

```json
{
  "title": "Body must be a JSON object.",
  "status": 400
}
```

### PATCH /tickets/{id}

Change a ticket's status.

**Parameters**

| Parameter | Location | Required | Notes |
| --- | --- | --- | --- |
| `id` | Path | Yes | Integer ID of the ticket |

No query parameters.

**Body**

```json
{
  "status": "served"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `status` | Yes | The new status of the ticket |

Allowed changes:

| Current status | Can change to |
| --- | --- |
| `waiting` | `called`, `no-show`, `left` |
| `called` | `served`, `no-show`, `left` |
| `served`, `no-show`, `left` | Nothing (final) |

Changing to `called` sets `called_at`, and changing to `served` sets `served_at`.

**Example request**

The ticket must already have the `called` status.

```http
PATCH /api/v1/tickets/6
Content-Type: application/json

{
  "status": "served"
}
```

**200 OK**

```json
{
  "id": 6,
  "code": "A-006",
  "status": "served",
  "stage": "browsing",
  "service_id": 1,
  "service": "Buy merch",
  "position": null,
  "in_line": null,
  "created_at": "2026-12-09T01:07:41.714201+00:00",
  "called_at": "2026-12-09T01:20:10.102938+00:00",
  "served_at": "2026-12-09T01:24:55.730114+00:00"
}
```

**Example error request**

Attempt to change a served ticket back to waiting.

```http
PATCH /api/v1/tickets/6
Content-Type: application/json

{
  "status": "waiting"
}
```

**409 Conflict**

```json
{
  "title": "Cannot go from served to waiting.",
  "status": 409
}
```

**Example error request (invalid status)**

```http
PATCH /api/v1/tickets/6
Content-Type: application/json

{
  "status": "invalid"
}
```

**422 Unprocessable Entity**

```json
{
  "title": "Invalid change.",
  "status": 422,
  "errors": {
    "status": "Must be one of ['called', 'left', 'no-show', 'served', 'waiting']."
  }
}
```

A missing `status` also returns **422 Unprocessable Entity**:

```json
{
  "title": "Invalid change.",
  "status": 422,
  "errors": {
    "status": "Required."
  }
}
```

A ticket that does not exist returns **404 Not Found**.

### DELETE /tickets/{id}

Permanently remove a ticket from the database, for example one created by mistake.

**Parameters**

| Parameter | Location | Required | Notes |
| --- | --- | --- | --- |
| `id` | Path | Yes | Integer ID of the ticket |

No query parameters or request body.

**Example request**

```http
DELETE /api/v1/tickets/6
```

**204 No Content**

The response body is empty.

**Example error request**

```http
DELETE /api/v1/tickets/99999
```

**404 Not Found**

```json
{
  "title": "Not Found",
  "status": 404
}
```

---

## Call next

### POST /services/{id}/call-next

Call the next waiting ticket for a service.

Customers who are ready to pay come first, then whoever joined earliest. Concurrent requests are handled using row-level locking with `FOR UPDATE SKIP LOCKED` to prevent the same ticket from being called twice.

**Parameters**

| Parameter | Location | Required | Notes |
| --- | --- | --- | --- |
| `id` | Path | Yes | Integer ID of the service |

No query parameters or request body.

**Example request**

```http
POST /api/v1/services/1/call-next
```

**200 OK** (the ticket that was called)

```json
{
  "id": 6,
  "code": "A-006",
  "status": "called",
  "stage": "browsing",
  "service_id": 1,
  "service": "Buy merch",
  "position": null,
  "in_line": null,
  "created_at": "2026-12-09T01:07:41.714201+00:00",
  "called_at": "2026-12-09T01:20:10.102938+00:00",
  "served_at": null
}
```

**Example error request**

Send the following request when no tickets are waiting for the service.

```http
POST /api/v1/services/1/call-next
```

**409 Conflict**

```json
{
  "title": "No one is waiting for this service.",
  "status": 409
}
```

**Example error request (nonexistent service)**

```http
POST /api/v1/services/99999/call-next
```

**404 Not Found**

```json
{
  "title": "Not Found",
  "status": 404
}
```

---

## Errors for any URL

A wrong URL or unsupported HTTP method under `/api/v1` returns the same JSON error shape.

### 405 Method Not Allowed

The requested URL exists, but the HTTP method is not supported.

For example, tickets support PATCH for updates instead of PUT.

**Example request**

```http
PUT /api/v1/tickets/2
```

**405 Method Not Allowed**

```json
{
  "title": "Method Not Allowed",
  "status": 405
}
```

### 404 Not Found

The requested URL or resource does not exist.

**Example request**

```http
GET /api/v1/unknown
```

**404 Not Found**

```json
{
  "title": "Not Found",
  "status": 404
}
```

### 500 Internal Server Error

An unexpected server error returns the following response:

```json
{
  "title": "Something went wrong.",
  "status": 500
}
```

The API never exposes internal exception messages, stack traces or SQL statements to the client.

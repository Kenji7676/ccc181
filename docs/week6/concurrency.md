# Concurrency: two-terminal test

Setup: three tickets waiting for the same service (service id 1), with different student IDs. Both tests used two psql terminals, opened with `docker compose exec db psql -U langqt -d langqt`.

First Terminal
![Two-terminal test: FOR UPDATE and FOR UPDATE SKIP LOCKED](screenshots/first-terminal.png)
Second Terminal
![Two-terminal test: FOR UPDATE and FOR UPDATE SKIP LOCKED](screenshots/second-terminal.png)

The screenshot shows both tests: `FOR UPDATE` first, then `FOR UPDATE SKIP LOCKED`.

## FOR UPDATE

Run in the first terminal, then in the second terminal:

```sql
BEGIN;
SELECT id FROM tickets
WHERE service_id = 1 AND status = 'waiting'
ORDER BY created_at, id LIMIT 1 FOR UPDATE;
```

- **First terminal:** returned ticket `6` straight away and kept the row locked.
- **Second terminal:** ran the same query and **waited** with no output. After I ran `COMMIT;` in the first terminal, it continued and returned ticket `6`.

## FOR UPDATE SKIP LOCKED

Run in the first terminal, then in the second terminal:

```sql
BEGIN;
SELECT id FROM tickets
WHERE service_id = 1 AND status = 'waiting'
ORDER BY created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED;
```

- **First terminal:** returned ticket `6` and locked it.
- **Second terminal:** did **not** wait. It skipped the locked row and returned the next ticket, `8`. I ran `COMMIT;` in both terminals afterwards.
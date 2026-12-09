# Performance: indexes and EXPLAIN ANALYZE

## Test data

I added 50 test users and about `__` practice tickets spread over 90 days across my services, in my development database only. Then I ran `ANALYZE tickets;` so PostgreSQL had fresh statistics. After measuring, I rebuilt the database from my migrations.

## The query

This is the query behind the waiting line for one service:

```sql
EXPLAIN ANALYZE
SELECT id FROM tickets
WHERE service_id = 2 AND status = 'waiting'
ORDER BY created_at, id;
```

## Before: no new indexes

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

The plan does not use a Seq Scan, because my existing partial unique index `one_active_ticket_per_service` already covers the waiting and called tickets. PostgreSQL uses it to find the rows, then filters out the `called` ones and sorts what is left.

## Indexes I added

| Index | For which query | Why this shape |
| --- | --- | --- |
| `ix_tickets_user_id` | Joining tickets to users | Foreign keys are not indexed automatically |
| `ix_tickets_waiting` | The waiting line per service, and position in line | **Partial** (only `waiting` rows, so it stays small) and **composite** (equality column `service_id` first, then the sort column `created_at`) |
| `ix_tickets_created_at` | The daily summary | A range or grouping on a date |

They were added through the migrations `__` and `__` (`flask --app app db migrate`, then `flask --app app db upgrade`), not by hand in psql.

## After: with the new indexes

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

## Comparison

| | Before | After |
| --- | --- | --- |
| Index used | `one_active_ticket_per_service` | `ix_tickets_waiting` |
| Scan type | Bitmap Index Scan, then Bitmap Heap Scan | Bitmap Index Scan, then Bitmap Heap Scan |
| Extra `Filter` on status | Yes (`status = 'waiting'`) | No |
| Sort step | Yes | Yes |
| Estimated total cost | 113.73..113.80 | 109.30..109.37 |
| Execution time | 0.783 ms | 0.653 ms |

**What changed:** The plan switched from my unique index, which holds both `waiting` and `called` tickets, to `ix_tickets_waiting`, which holds only `waiting` ones. Because the index already matches `status = 'waiting'`, PostgreSQL no longer has to filter out called tickets after reading the rows, and the estimated cost dropped from 113.73 to 109.30. Execution time went from 0.783 ms to 0.653 ms, but at this size that difference is within normal run-to-run variation, so the plan shape and cost are the better evidence. The Sort step remains because the index is ordered by `service_id, created_at` while the query also sorts by `id`, and with only 24 rows PostgreSQL chose to sort them.

**Why the gain is small:** a waiting line is short by nature, and my existing unique index already narrowed the search to a few rows, so there was little left to save. The new index would matter more if the table had many more waiting and called rows per service, or if I ran this query very often.

**Cost of indexes:** each index takes disk space and makes every `INSERT` and `UPDATE` a little slower, so I only added indexes for queries my app actually runs.
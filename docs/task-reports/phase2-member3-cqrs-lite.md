# Phase 2 Member 3 — CQRS-lite Queries

## 1. Scope and architectural decision

Implemented CQRS-lite as an application-layer separation, not as distributed CQRS. The new
`app.application.queries` module owns read orchestration, authorization, filtering, pagination,
ordering and mapping to transport-neutral read DTOs. Existing event, booking and reservation
services now expose command use cases only.

`QueryContext` is a read-only port containing repository readers and context lifecycle but no
`commit()`. The existing `SqlAlchemyUnitOfWork` and repositories structurally implement it, so reads
and writes still use the same PostgreSQL database and synchronous SQLAlchemy stack. Write use cases
retain the original Unit of Work, row locks and constraints. No dependency, migration, schema,
route, response schema, second database, projection, broker or eventual consistency was added.

## 2. Query paths changed and paths deliberately left unchanged

Changed:

- Public event catalogue and event detail use `EventQueryService` and `EventView`.
- Organizer event dashboard uses `EventQueryService`, retaining role/owner/status filtering,
  newest-first ordering and pagination.
- Booking history and booking detail use `BookingQueryService` and `BookingView`, retaining owner
  and ADMIN rules plus the denormalized event snapshot and computed total price.
- Reservation detail uses `ReservationQueryService` and `ReservationView`, retaining owner-only
  access.

Deliberately unchanged:

- Booking cancellation reads, locks and re-reads booking/event rows inside one command transaction.
- Reservation confirm, cancel and expiry selection/recheck stay inside command workflows because
  separating them would weaken row-lock and at-most-once inventory release guarantees.
- Event deletion keeps its active-booking count inside the write transaction.
- `GET /api/auth/me`, health/readiness/metrics and worker batch lookup are outside this focused
  event/booking/reservation HTTP query slice.
- SQLAlchemy repository implementations remain shared; duplicating equivalent read SQL would add
  maintenance cost without changing the current data model or measured behavior.

## 3. Files changed

- Added `app/application/queries.py` with query services and read DTOs.
- Added reader ports and `QueryContext` to `app/application/ports.py`.
- Removed HTTP read orchestration from event, booking and reservation command services.
- Wired GET routes to query dependencies in `app/api/deps.py` and the three relevant routers.
- Added `tests/unit/test_query_services.py`; moved query assertions out of command-service tests and
  extended fakes for reservation reads.
- Updated the PostgreSQL concurrency assertion to read through `ReservationQueryService`.
- Updated `docs/architecture.md`, `docs/testing.md` and this task report.

No application configuration, ORM record, SQLAlchemy repository implementation, migration,
dependency, lockfile, Rate Limiting policy, frontend or benchmark file changed.

## 4. Verification commands and exact results

All commands ran from `E:\University\Semester_7\SA\KTPM` with CMD-compatible entrypoints.

| Command | Result |
|---|---|
| focused query/command/architecture and API regression suite | 139 passed in 3.02 s |
| OpenAPI SHA-256 before and after | identical: `862004587be3a37f31cac9e318307d9cd48b38f47b4dde11814b6b0b057a5b1a`; 17 paths |
| first `scripts\quality-gate.cmd` | exposed two stale concurrency assertions: 326 passed, 2 failed after calling removed `ReservationService.get()` |
| `scripts\run-tests.cmd --with-db tests\concurrency\test_no_overselling.py -q` | 10 passed in 3.19 s after the assertions were moved to `ReservationQueryService` |
| final `scripts\quality-gate.cmd` | all 8 stages passed; 328 passed, 0 skipped, 96.83% coverage |
| PostgreSQL concurrency in final gate | 11 passed: 10 inventory/reservation cases plus 1 completion-worker case |
| Ruff format/check | 127 files formatted; all checks passed |
| Docker Compose/preflight | passed with 0 failures and 0 warnings |
| Alembic repository/database | one head; both reported `8d2fe144b7c0 (head)` |
| PostgreSQL constraints | all 14 present |
| `scripts\run-demo.cmd` | `Demo result: PASS` |
| `git diff --check` | passed |

The initial quality-gate failure was test coupling, not a failed concurrency invariant: both race
cases completed their mutation assertions and failed only when the test tried to read through the
removed command-service method. The corrected PostgreSQL suite and complete gate were rerun.

## 5. Remaining risks or blockers

- This is intentionally CQRS-lite: concrete SQLAlchemy repositories still contain both reader and
  writer methods. The application query contract is read-only, but there is no physical read store.
- No performance improvement is claimed; the change improves responsibility boundaries while
  preserving the existing SQL and consistency model.
- GitHub Actions was not run because the branch was not pushed.
- No merge blocker remains after the final local gate and demo.

The disposable PostgreSQL test container was stopped after verification; its disposable volume and
the healthy development PostgreSQL service were preserved.

## 6. Final branch, HEAD, and git status

Branch: `refactor/cqrs-lite-queries`  
HEAD: `deefec1` (uncommitted working tree based on updated `origin/main`)

```text
 M app/api/deps.py
 M app/api/routers/bookings.py
 M app/api/routers/events.py
 M app/api/routers/reservations.py
 M app/application/booking_service.py
 M app/application/event_service.py
 M app/application/ports.py
 M app/application/reservation_service.py
 M docs/architecture.md
 M docs/testing.md
 M tests/concurrency/test_no_overselling.py
 M tests/unit/fakes.py
 M tests/unit/test_booking_service.py
 M tests/unit/test_event_service.py
?? app/application/queries.py
?? docs/task-reports/phase2-member3-cqrs-lite.md
?? tests/unit/test_query_services.py
```

No commit, push, merge or pull request creation was performed.

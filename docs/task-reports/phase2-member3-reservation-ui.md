# Phase 2 Member 3 — Reservation UI

## 1. Scope and actual user workflows

Implemented the Reservation UI as a frontend-only vertical slice on top of the existing backend
contracts. A signed-in `USER` can open a published event, choose a quantity, either keep the
existing direct-booking path or create a ten-minute reservation, and then inspect the
server-reported reservation state under **Vé của tôi**. An active reservation can be refreshed,
confirmed into a booking, or cancelled. Confirmation refreshes reservation state, event inventory
and the existing booking list, then provides a direct **Xem vé** action.

The client countdown is advisory only. It never changes reservation state, restores inventory or
blocks confirmation solely because the device clock reached zero. The server response determines
whether a `RESERVED` reservation can still be confirmed or has expired. The UI reads the
authoritative state after each mutation and on refresh. Buttons are disabled while a request is in
flight to prevent duplicate submissions. Non-idempotent requests are never retried automatically,
including after HTTP 429.

The existing organizer screens and direct-booking workflow remain available. No backend business
rule, endpoint, schema, migration, dependency, Rate Limiting policy or authentication storage
policy changed.

## 2. API contracts used and UI limitations

The frontend uses the implemented API as follows:

- `POST /api/reservations` with `event_id` and `quantity` creates a reservation and returns HTTP
  201 with `id`, `event_id`, `quantity`, `status`, `expires_at` and optional `booking_id`.
- `GET /api/reservations/{reservation_id}` reloads the owner-authorized server state.
- `POST /api/reservations/{reservation_id}/confirm` confirms an active reservation and returns the
  reservation with its resulting `booking_id`.
- `DELETE /api/reservations/{reservation_id}` cancels an active reservation and returns its final
  state.
- Existing event and booking endpoints are reloaded after successful mutations so inventory and
  the booking view do not depend on optimistic client state.

Only `USER` accounts receive reservation controls. The backend remains responsible for ownership,
inventory, expiry and lifecycle conflicts. Sold-out events suppress both ticket mutations. Known
inventory, event-state and reservation-state conflicts are translated into Vietnamese messages.
HTTP 429 reads an integer `Retry-After` value when present, tells the user to wait and try again,
and does not resubmit the request.

There is no reservation-list endpoint. To make refresh recovery useful without changing the API,
the client stores at most 20 reservation identifiers per user in `sessionStorage` and reloads every
identifier through the protected detail endpoint. This is explicitly labelled as recent activity
from the current browser session, not complete history. Clearing session data, changing browser or
device, or using a different tab loses this recovery list. JWT storage remains the existing
`sessionStorage` policy; reservation IDs are not credentials.

## 3. Files changed

- `frontend/index.html`: added the recent-reservation area inside the existing USER ticket view.
- `frontend/assets/app.js`: added reservation creation, reload, countdown, confirm/cancel actions,
  bounded session recovery, duplicate-submit protection and coordinated inventory/booking refresh.
- `frontend/assets/api.js`: added HTTP 429/`Retry-After` handling and focused Vietnamese conflict
  messages without automatic retry.
- `frontend/assets/ui.js`: added reservation status labels.
- `frontend/assets/styles.css`: added reservation/action states and responsive layout rules.
- `tests/integration/test_frontend.py`: added delivery regressions for API paths, USER-only
  controls, session recovery, mutation behavior, 429 handling and device-clock skew not blocking
  confirmation.
- `docs/frontend-mvp.md`: documented the workflow, authoritative-server rule, limitations and demo
  path.
- `docs/task-reports/phase2-member3-reservation-ui.md`: this task report.

## 4. Exact verification results

All command-line checks used CMD-compatible repository entrypoints from
`E:\University\Semester_7\SA\KTPM`.

| Verification | Result |
|---|---|
| `uv run --frozen pytest -q tests\integration\test_frontend.py tests\integration\test_reservations.py` | 22 passed in 1.14 s |
| `uv run --frozen ruff check tests\integration\test_frontend.py` | all checks passed |
| `uv run --frozen ruff format --check tests\integration\test_frontend.py` | 1 file already formatted |
| final `scripts\quality-gate.cmd` | all 8 stages passed; 332 passed in 15.85 s, 0 skipped; 96.83% coverage |
| PostgreSQL concurrency in the quality gate | 11 passed: 10 inventory/reservation cases and 1 completion-worker case |
| Ruff format/check in the quality gate | 129 files already formatted; all Ruff checks passed |
| Docker Compose/container smoke | passed |
| Alembic repository/database | one head; `8d2fe144b7c0 (head)` for both heads/current checks |
| PostgreSQL constraint verification | all 14 constraints present |
| `scripts\run-demo.cmd` | 37/37 checks passed; `Demo result: PASS` |
| demo artifact | `artifacts\demo\demo-report-20261201T203331Z.md` |
| `git diff --check` | passed |

Observed in a real Microsoft Edge session against the local PostgreSQL-backed application:

- Desktop organizer flow created and published a development event with capacity 5.
- Desktop USER flow created reservation #1, observed inventory change from 5/5 to 4/5, confirmed
  it, and observed confirmed booking #9 in the existing booking view after refresh.
- A second reservation reduced visible inventory from 4/5 to 3/5. Running the expiry worker once
  reported exactly one expired reservation; refreshing the UI showed inventory restored to 4/5.
  This exercised the required expiry alternative to cancellation without deleting development
  data.
- Edge responsive emulation at 400 x 906 px visually showed a stacked header, filters and event
  cards with no observed horizontal overflow. Desktop width was also visually inspected.
- The development server started for browser verification was stopped after the checks. The
  existing PostgreSQL service and development volume were preserved.

The 429 presentation/no-retry behavior, role restriction and error-state selectors were verified
by automated delivery tests, not by intentionally exhausting the live rate limit in the browser.
The authenticated reservation card was exercised at desktop width; after the browser session was
lost, the mobile pass covered the public catalogue/responsive layout rather than repeating the
authenticated mutation flow.

During the clock-skew follow-up, browser control and the local server were available, but no
authenticated `USER` session remained; the only saved login available to the browser was an
`ORGANIZER`. The organizer login was successfully restored, confirming the browser/server path,
but no reservation card is rendered for that role. No new account was created and the
authenticated reservation card was therefore not claimed as inspected at mobile width. The dev
server started for this attempt was stopped afterward.

## 5. Risks or blockers

- Session-only reservation recovery is deliberately incomplete until the backend provides an
  owner-scoped reservation-list endpoint. The UI does not claim otherwise.
- The countdown uses the device clock for guidance and may differ from server time. At zero it
  warns the user to check the server state but does not disable confirmation; only the
  server/worker decides lifecycle and inventory.
- Shared browser automation could not preserve an authenticated `USER` session for a second run at
  mobile width. Automated tests cover the mobile-related markup/classes and the new clock-skew
  behavior, but the authenticated reservation card was not manually re-exercised at 400 px.
- Browser 429 and network-failure states were not forced against the live development service; they
  are covered by focused source/delivery assertions.
- Development fixtures (the published browser-test event and confirmed booking) remain in the
  development database to avoid destructive cleanup. No disposable volume or user data was
  removed.
- GitHub Actions was not run because the branch was not pushed. No local merge blocker was found.

## 6. Final branch, HEAD, and git status

Branch: `feature/reservation-ui`

HEAD: `5dd5366` (uncommitted working tree)

```text
 M docs/frontend-mvp.md
 M frontend/assets/api.js
 M frontend/assets/app.js
 M frontend/assets/styles.css
 M frontend/assets/ui.js
 M frontend/index.html
 M tests/integration/test_frontend.py
?? docs/task-reports/phase2-member3-reservation-ui.md
```

No commit, push, merge or pull request creation was performed.

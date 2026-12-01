# Phase 2 Member 3 — Rate Limiting

## Scope and result

Implemented API rate limiting only. The change adds a framework-free `RateLimiter` port, a
thread-safe fixed-window in-memory adapter, route policies, bounded observability, configuration,
tests and documentation. It does not add Redis, CAPTCHA, CQRS, Circuit Breaker, dependencies,
migrations, pool changes or business/inventory behavior.

Safety gate started on clean branch `feature/rate-limiting` at `4872915`, identical to local and
`origin/main`. Merge history contained observability PR #9 and expiring-reservation PR #10.

## Policies and keys

| Route | Default | Key |
|---|---:|---|
| `POST /api/auth/register` | 3 / 300 s | validated ASGI peer IP |
| `POST /api/auth/login` | 5 / 60 s | peer IP + SHA-256 of trim/casefold email |
| `POST /api/auth/login` | 20 / 60 s | validated ASGI peer IP, independent of email |
| `GET /api/events` | 60 / 60 s | validated ASGI peer IP |
| `POST /api/bookings` | 6 / 60 s | verified user ID + event ID |
| `POST /api/reservations` | 6 / 60 s | verified user ID + event ID |

Allowed requests preserve their existing response contracts. Rejected requests return `429`, a
positive integer `Retry-After`, the standard error envelope and `X-Request-ID`. Health, readiness,
metrics, static frontend, workers and non-create booking/reservation operations are not limited.

The application never reads forwarding headers. Docker/local/demo Uvicorn entrypoints use
`--no-proxy-headers`; a future trusted reverse proxy must define that trust boundary explicitly.
Rate-limit metrics have only finite `policy` and `outcome` labels. Raw IP, email, digest, user ID,
event ID and limiter key are absent from logs and metric labels.

Login checks the independent IP policy first and the existing IP+account policy second. Rotating
email values therefore cannot evade the 20/60-second IP ceiling, while one account still has the
tighter 5/60-second policy. The trade-off is that users behind one NAT or forward proxy share the
IP ceiling and may temporarily receive `429` during a concentrated login burst.

## Architecture and limitations

- `app.application.rate_limiting`: pure port and immutable policy/decision values.
- `app.infrastructure.rate_limiting`: lock-protected fixed windows, injected monotonic clock,
  expiry, expired-first pruning and a hard LRU state bound.
- `app.api.rate_limiting`: HTTP policies, safe key construction, `429` enforcement and bounded
  observability.
- The router checks run before application services, so a rejected inventory write never opens its
  Unit of Work. PostgreSQL remains the source of truth and all row-lock/constraint guarantees remain.

The current Dockerfile starts one Uvicorn process, so per-process memory is suitable for the stated
development deployment. It is not a distributed or production-wide quota. Multiple workers would
each enforce an independent limit; a distributed adapter is deliberately outside this task. Under
deliberate key flooding at the hard memory bound, LRU eviction favors bounded memory over a global
guarantee.

## Merge-readiness investigations

### Benchmark compatibility

Observed, not inferred: an S1 smoke with normal policy values returned `429` for 728 of 787 measured
requests and Locust exited 1. The read-heavy harness sends about 156 requests/second from one peer
IP, so the default `public_event_search=60/60s` policy makes a normal capacity run incomparable with
the committed BEFORE baseline.

The local runner now requires explicit `--capacity-mode` for capacity measurements. It sets all six
request ceilings to 1,000,000 only in the spawned benchmark API process. Fixed-window enforcement
remains active; there is no application-wide disable flag and no client-controlled bypass header.
Without the flag, the runner explicitly supplies security defaults rather than inheriting `.env`.
JSON and Markdown provenance record mode, enforcement state, scope and every effective limit/window.
Committed BEFORE results were not changed.

Final capacity smoke covered S1-S4 at
`artifacts\benchmarks\rate-limit-final-capacity-smoke\20261201T135249Z`. Every run had zero failures
and no `429`; S1 measured 156.02 requests/second. Provenance recorded `mode=capacity`,
`enforcement_enabled=true`, and the effective values for all policies. This is a smoke, not a new
three-repetition performance baseline.

### Login email rotation

Confirmed by inspection: the original login key combined peer IP with the digest of normalized
email, so changing email created a new fixed window. The new independent `auth_login_ip` policy
closes that gap while preserving `auth_login`. The shared in-memory limiter lock makes each policy
check atomic; a 100-call concurrent regression allowed exactly 20 calls for one IP. A route-level
test with three distinct emails receives `401`, `401`, then `429`. Logs and metric labels continue
to contain only finite policy/outcome values, never raw email or IP.

## Files

Created the rate-limit application port, infrastructure adapter, API policy module, unit/integration
tests and this report. Updated only relevant routers/composition/config/metrics, `.env.example`,
Docker/Compose and Uvicorn wrappers, plus API/architecture/setup/testing/demo documentation. No
Alembic, ORM, repository, Unit of Work, domain model, dependency or lockfile changed.

## Verification

All commands ran from `E:\University\Semester_7\SA\KTPM` using CMD-compatible entrypoints.

| Command | Result |
|---|---|
| focused benchmark/config/rate-limit unit and integration suite | 56 passed |
| affected existing auth/booking/reservation integration tests | 62 passed |
| `uv run --frozen pytest -q` | 316 passed, 11 PostgreSQL-only skips expected |
| `scripts\quality-gate.cmd` | all 8 stages passed |
| final full PostgreSQL suite inside quality gate | 334 passed, 0 skips, 96.75% coverage |
| PostgreSQL concurrency | all 11 passed |
| Alembic repository/database | one head, `8d2fe144b7c0 (head)` |
| PostgreSQL constraints | all 14 present |
| `docker compose build api` | passed |
| PostgreSQL API functional smoke | passed: health, auth, publish, booking/cancel, OpenAPI |
| container proxy-header/429 probe | first search 200; second with different XFF 429; `Retry-After: 60` |
| `scripts\run-demo.cmd` | PASS |
| `git diff --check` | passed |
| enforced S1 smoke | expected failure: 728/787 measured requests returned `429` |
| final S1-S4 capacity smoke | passed; zero failures, S3 inventory invariant true |

The first final-gate attempt exposed a test-packaging mistake: importing the orchestration runner
from a normal unit test required benchmark-only `psutil`, which the development gate intentionally
does not install. The policy/provenance helpers were moved to dependency-free `benchmark.support`;
the focused suite and complete gate were then rerun and passed. No dependency files changed.

The failed initial container probe returned curl `000` because it ran before Uvicorn was ready; it
was discarded. Container health was then confirmed and the probe was rerun successfully. The API
container was recreated with default policy values afterward. Temporary API/worker/test containers
were stopped; the development PostgreSQL volume was preserved.

## Remaining risk and handoff

Both merge-readiness concerns are resolved and this branch is ready for review as a single-process
development rate limiter. A production rollout
with multiple workers or hosts requires an explicitly approved distributed adapter and trusted-proxy
configuration. GitHub Actions was not run because the branch was not pushed. No commit, push, merge
or PR creation was performed.

Final branch/HEAD: `feature/rate-limiting` at `4872915`. Final `git status --short`:

```text
 M .env.example
 M Dockerfile
 M README.md
 M app/api/deps.py
 M app/api/routers/auth.py
 M app/api/routers/bookings.py
 M app/api/routers/events.py
 M app/api/routers/reservations.py
 M app/config.py
 M app/main.py
 M app/observability/metrics.py
 M benchmark/run_baseline.py
 M benchmark/support.py
 M docker-compose.yml
 M docs/api.md
 M docs/architecture.md
 M docs/benchmark.md
 M docs/demo-guide.md
 M docs/local-machine-setup.md
 M docs/testing.md
 M scripts/run-demo.ps1
 M scripts/run-demo.sh
 M scripts/run-dev.cmd
 M scripts/run-dev.ps1
 M scripts/run-dev.sh
 M tests/unit/test_benchmark_support.py
 M tests/unit/test_config.py
?? app/api/rate_limiting.py
?? app/application/rate_limiting.py
?? app/infrastructure/rate_limiting.py
?? docs/task-reports/phase2-member3-rate-limiting.md
?? tests/integration/test_rate_limiting.py
?? tests/unit/test_rate_limiting.py
```

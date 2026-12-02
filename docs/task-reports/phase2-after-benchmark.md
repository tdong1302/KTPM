# Phase 2 AFTER benchmark task report

## 1. Scope

This branch measures and diagnoses the merged Phase 2 system. It does not change application
behavior, APIs, migrations, indexes, pool settings, architecture, benchmark thresholds or scenario
definitions. Payment, QR features and additional UI work are outside scope.

The established S1-S4 workloads were run in explicit capacity mode with three repetitions and the
committed warm-up. Default Rate Limiting was checked separately. Integration verification used the
full PostgreSQL quality gate and the established functional demo.

Branch: `chore/phase2-after-benchmark`

Measurement HEAD: `506828e4720d9c701507f34db1faee3614a6b007`

## 2. Files changed

- `docs/benchmark-phase2-after.md` — methodology, provenance, BEFORE/AFTER comparison, limitations
  and evidence-based recommendation.
- `docs/task-reports/phase2-after-benchmark.md` — task execution and handoff record.

No Python, frontend, migration, configuration, dependency or benchmark-runner file was changed.
Raw benchmark and demo artifacts remain ignored local evidence.

## 3. Commands and exact results

### Safety and preparation

The starting worktree was clean. Origin was fetched, local `main` was fast-forwarded from
`5dd5366` to `506828e`, and this branch was created from updated `main`. The target branch did not
already exist. Local `main` and `origin/main` were identical at branch creation. No existing work
was stashed, reset or incorporated.

Docker Engine 29.8.2 and Compose 5.5.1 were reachable. Development PostgreSQL was healthy on its
existing service. Port 8000 was available. The runner validated and used only
`eventhub_test_disposable` on the test PostgreSQL service.

### Capacity smoke

```cmd
scripts\run-benchmark.cmd --scenario s1 --scenario s4 --smoke --capacity-mode --output-dir artifacts\benchmarks\phase2-after-capacity-smoke
```

Result: PASS. Artifact:
`artifacts\benchmarks\phase2-after-capacity-smoke\20261202T021928Z`.

- S1: 157.10 requests/second, p95 36 ms, 0 failures.
- S4/1: 3.59 requests/second, p95 15 ms, 0 failures.
- S4/2: 4.02 requests/second, p95 18 ms, 0 failures.
- Provenance: `mode=capacity`, enforcement enabled, all six policies set to the local-only capacity
  values.

### Default Rate Limiting smoke

```cmd
scripts\run-benchmark.cmd --scenario s1 --smoke --output-dir artifacts\benchmarks\phase2-after-enforced-smoke
```

Result: expected Locust failure outcome because normal traffic was throttled. Per-run artifact:
`artifacts\benchmarks\phase2-after-enforced-smoke\20261202T022023Z\s1-u50-r1`.

- Authoritative snapshot: 801 requests, 754 failures, 47 successful event-detail requests.
- `locust_failures.csv`: all 754 public-search failures are HTTP 429.
- Warm-up: 666 requests including ramp; 553 failures; two seconds after full spawn.
- The runner did not create a top-level comparison summary because the 429 responses are Locust
  failures. This smoke is not used as a throughput comparison.
- Known reporting limitation: `status.json` calls the 754 failures `transport_error`; the failures
  CSV provides the specific HTTP 429 evidence.

### Full S1-S4 capacity run

```cmd
scripts\run-benchmark.cmd --scenario s1 --scenario s2 --scenario s3 --scenario s4 --capacity-mode --output-dir artifacts\benchmarks\phase2-after-full
```

Result: PASS. Artifact:
`artifacts\benchmarks\phase2-after-full\20261202T022235Z`.

- Started 2026-12-02T02:22:35Z; finished 2026-12-02T03:45:30Z.
- 27 measured runs: S1-S3 three repetitions each; S4 six levels times three repetitions.
- S1: 156.83 requests/second (156.74-156.97), p50/p95/p99 12/33/68 ms, 84,995 measured
  responses, 0 failures.
- S2: 247.47 requests/second (247.14-247.66), p50/p95/p99 33/130/180 ms, 223,163 measured
  responses, 0 unexpected failures.
- S3: 253.11 requests/second (253.01-255.05), p50/p95/p99 25/110/160 ms, 3,096 booking
  `201`, 3,243 valid sold-out `409`, 0 unexpected failures, inventory invariant PASS 3/3.
- S4 medians at 1/5/10/20/40/80 users: 3.14 / 12.58 / 26.63 / 53.63 / 106.76 /
  197.42 requests/second; 0 failures at every level.
- Formal S4 conclusion: saturation not reached within the tested range.
- Rate Limiting enforcement remained enabled. Effective benchmark-only policies were 1,000,000
  requests per configured window; no bypass header or global disable was used.
- API process-tree CPU uses 100% as one logical CPU. RSS is summed process-tree resident memory.
- SQLAlchemy pool acquisition wait remains not measured.

### Full quality gate

```cmd
call scripts\quality-gate.cmd
```

Result: PASS, exit code 0.

- Locked development dependency sync: PASS.
- Environment/preflight: 0 FAIL, 0 WARN.
- Ruff format check: 131 files already formatted.
- Ruff lint: all checks passed.
- Docker Compose validation: PASS.
- Development PostgreSQL readiness and migrations: PASS.
- Alembic current/head: `8d2fe144b7c0 (head)`.
- Domain constraint verification: all 14 constraints present.
- Tests: 332 collected, 332 passed, 0 failed, 0 skipped in 20.54 seconds.
- PostgreSQL concurrency: 11/11 executed and passed (one completion-worker test and ten inventory
  concurrency tests); zero relevant skips.
- Coverage: 96.88%, above the required 95%.
- Git whitespace check: PASS.

### Functional demo

```cmd
scripts\run-demo.cmd
```

Result: PASS, exit code 0. Artifact:
`artifacts\demo\demo-report-20261202T034823Z.md`.

- 37/37 steps passed.
- 22 OpenAPI operations observed.
- Authentication, event completion, organizer ownership/edit/publish/cancel/delete, direct booking,
  cancellation and inventory restoration passed.
- The demo uses isolated SQLite and is not PostgreSQL concurrency or benchmark evidence.
- No access token, password or database URL was stored in the report.

### Final repository checks

```cmd
git diff --check
git diff --stat
git status --short --untracked-files=all
```

Final results are recorded in section 6 after the report files are created and inspected.

## 4. Resource cleanup

The benchmark runner stopped the disposable `postgres-test` service after the capacity smoke and
full run. The quality gate also completed without leaving that service running. Port 8000 was free
after verification. The existing development PostgreSQL service and its volume remained healthy
and were not reset, stopped or removed. Raw ignored artifacts were retained locally for audit;
valuable development data and volumes were preserved.

## 5. Risks and blockers

- S4/80 shows a local high-load regression, but the aggregate run cannot attribute it to Rate
  Limiting, observability, CQRS-lite, database wait or thread scheduling.
- Pool acquisition, threadpool queue, query execution and row-lock wait are not separated.
- The benchmark does not start independent completion or reservation worker processes.
- S4 stops at 80 users, so actual saturation is unknown.
- Default-policy smoke correctly receives 429, but the status hook's generic `transport_error`
  label should not be used as the HTTP classification; `locust_failures.csv` is the evidence.
- Raw artifacts are local and ignored. The two Markdown reports contain the sanitized summary and
  reproducibility paths.

There is no blocker to accepting this measurement report. There is insufficient evidence to open a
specific optimization implementation. The supported next task is focused S4/80 profiling plus
queue/pool/query timing. A Rate Limiting bookkeeping optimization is only a candidate if profiling
confirms it.

## 6. Final branch, HEAD and status

- Branch: `chore/phase2-after-benchmark`
- HEAD: `506828e4720d9c701507f34db1faee3614a6b007`
- Commits/pushes/merges/PRs created: none
- `git diff --check`: PASS (no output)
- Untracked-file whitespace checks with `git diff --no-index --check NUL <file>`: no diagnostic
  output; exit code 1 only because each new file differs from the empty `NUL` input
- Diff inspection: only the two report files listed in section 2; ignored raw artifacts are absent
  from Git status
- Final `git status --short --untracked-files=all`:

  ```text
  ?? docs/benchmark-phase2-after.md
  ?? docs/task-reports/phase2-after-benchmark.md
  ```

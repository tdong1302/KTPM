# Phase 2 S4/80 wait-attribution task report

Outcome: **MEASUREMENT COMPLETE; NO OPTIMIZATION JUSTIFIED OR IMPLEMENTED**.

## Scope

- Added opt-in, benchmark-process-only wait instrumentation.
- Measured the real SQLAlchemy `Pool.connect()` elapsed boundary without misnaming connection hold
  time as pool wait.
- Measured FastAPI sync-endpoint scheduling-to-worker-start separately from endpoint execution.
- Ran three alternating S4/80 A/B pairs on the validated disposable PostgreSQL target.
- Preserved application behavior, pool sizes, Rate Limiting, transactions, row locks, inventory
  rules, API contracts and migrations.

## Files changed

Created:

- `benchmark/instrumented_app.py`
- `benchmark/wait_instrumentation.py`
- `tests/unit/test_benchmark_wait_instrumentation.py`
- `docs/s4-80-wait-attribution.md`
- `docs/task-reports/phase2-s4-wait-attribution.md`

Modified:

- `benchmark/locustfile.py`
- `benchmark/run_baseline.py`
- `benchmark/support.py`

No file under `app/`, Alembic revision, dependency manifest, lockfile, pool setting, route, schema,
domain rule or frontend changed.

## Git safety and provenance

Initial inspection found a clean worktree on `perf/s4-high-load-diagnosis`. After fetching,
`main` was fast-forwarded from `506828e` to `fbfcd0d`, which contained the merged AFTER and S4
diagnosis reports. The target branch did not exist. `perf/s4-wait-attribution` was created from
updated `main` at `fbfcd0df164af7f6377fcb45f81d7751e8fb8a44`.

Commands:

```cmd
git status --short --untracked-files=all
git fetch origin
git switch main
git merge --ff-only origin/main
git switch -c perf/s4-wait-attribution
```

No work was stashed, discarded or incorporated. No commit, push, merge or PR was created by this
task.

## Implementation and tests

Installed versions inspected before choosing hooks:

```text
SQLAlchemy 2.1.3
FastAPI 0.142.2
Starlette 1.7.0
AnyIO 4.15.1
Uvicorn 0.54.0
```

The instrumented Uvicorn target is selected only with `--wait-instrumentation`, requires
`ENVIRONMENT=benchmark` and validates that output paths remain under `artifacts/benchmarks`.
Normal runs still use `app.main:app`. Recording starts only after the Locust measurement marker.

Focused command:

```cmd
.venv\Scripts\pytest.exe tests\unit\test_benchmark_wait_instrumentation.py tests\unit\test_benchmark_support.py -q
```

Result: **19 passed in 0.19 s**. The four new tests cover default-off environment settings, forced
pool delay, forced AnyIO worker-capacity delay, unrelated-label isolation and a real EventHub sync
route.

An initial full-gate attempt stopped during collection because the new test imported the benchmark
runner, whose `psutil` dependency belongs to the bench extra removed by the dev-only gate. The test
was corrected to use a pure helper in `benchmark.support`; no dependency was added. The final gate
then passed.

## Benchmark commands and results

Instrumented smoke:

```cmd
scripts\run-benchmark.cmd --scenario s4 --smoke --capacity-mode --wait-instrumentation --output-dir artifacts\benchmarks\s4-wait-attribution-smoke
```

Result: the S4/1 and S4/2 smoke steps both completed with zero failures and wrote gated,
sanitized wait artifacts.

Paired order and commands:

```cmd
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --output-dir artifacts\benchmarks\s4-wait-attribution\pair1-a-uninstrumented
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --wait-instrumentation --output-dir artifacts\benchmarks\s4-wait-attribution\pair1-b-instrumented
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --wait-instrumentation --output-dir artifacts\benchmarks\s4-wait-attribution\pair2-b-instrumented
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --output-dir artifacts\benchmarks\s4-wait-attribution\pair2-a-uninstrumented
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --output-dir artifacts\benchmarks\s4-wait-attribution\pair3-a-uninstrumented
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --wait-instrumentation --output-dir artifacts\benchmarks\s4-wait-attribution\pair3-b-instrumented
```

Exact result summary:

| Run | req/s | p50/p95/p99 | CPU mean/peak | RSS mean/peak | Failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1A | 201.19 | 30/100/150 ms | 110.47%/134.9% | 100.95/101.43 MiB | 0 |
| 1B | 201.34 | 30/110/160 ms | 110.11%/139.4% | 101.36/102.24 MiB | 0 |
| 2B | 200.38 | 29/110/160 ms | 110.08%/139.9% | 101.71/102.11 MiB | 0 |
| 2A | 200.26 | 31/110/160 ms | 112.86%/140.9% | 101.92/102.53 MiB | 0 |
| 3A | 200.76 | 30/110/160 ms | 111.62%/137.0% | 101.36/102.16 MiB | 0 |
| 3B | 200.08 | 29/120/170 ms | 110.41%/137.0% | 101.65/102.70 MiB | 0 |

Median normal/instrumented throughput was 200.76/200.38 req/s (-0.19%); both median p95 values
were 110 ms and both median p99 values were 160 ms. All runs completed without failures or formal
saturation. Detailed wait distributions, occupancy evidence and limitations are in
`docs/s4-80-wait-attribution.md`.

## Final quality gate and demo

Commands:

```cmd
scripts\quality-gate.cmd
scripts\run-demo.cmd
```

Final quality-gate result:

- dependency sync and local prerequisite verification: passed;
- Ruff format: **136 files already formatted**;
- Ruff lint: passed;
- Docker Compose validation: passed;
- Alembic repository/database head: `8d2fe144b7c0 (head)`;
- PostgreSQL constraints: all 14 present;
- tests: **336 passed in 24.30 s**;
- PostgreSQL concurrency: **11 passed, 0 skipped**;
- coverage: **96.88%**, above the 95% requirement;
- `git diff --check` within the gate: passed.

Functional demo result: **PASS, 37/37 steps**, 22 OpenAPI operations. It used the existing
disposable SQLite demo path and is not PostgreSQL concurrency evidence.

## Cleanup and limitations

- Every benchmark run stopped `postgres-test`; the final service check showed it stopped.
- Each Uvicorn benchmark process and the demo server were stopped by their wrappers.
- The quality gate's development PostgreSQL service was preserved; its data and volume were not
  reset or removed.
- Raw benchmark and demo evidence remains ignored under `artifacts/`.
- Pool acquisition elapsed includes queueing, opening, pre-ping and callbacks; it is not pure queue
  wait.
- Occupancy is sampled immediately before acquisition and can race with concurrent returns/checkouts.
- Histogram percentiles are bucket upper bounds; recording coverage differed from Locust counts by
  4-15 marker-boundary requests per run.
- The FastAPI hook is version-coupled to the verified `_run_sync_endpoint` path and is confined to
  the explicit benchmark entrypoint.

## Final branch, HEAD and status

- Branch: `perf/s4-wait-attribution`
- HEAD: `fbfcd0df164af7f6377fcb45f81d7751e8fb8a44`
- `main...origin/main`: `0  0`
- Status:

  ```text
   M benchmark/locustfile.py
   M benchmark/run_baseline.py
   M benchmark/support.py
  ?? benchmark/instrumented_app.py
  ?? benchmark/wait_instrumentation.py
  ?? docs/s4-80-wait-attribution.md
  ?? docs/task-reports/phase2-s4-wait-attribution.md
  ?? tests/unit/test_benchmark_wait_instrumentation.py
  ```

Final tracked and no-index whitespace checks passed with no diagnostic output. The complete diff
was inspected and contains only the benchmark instrumentation, focused tests and these reports.

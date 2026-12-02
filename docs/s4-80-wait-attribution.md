# S4/80 wait attribution

## Decision

The paired evidence does **not** justify a production optimization yet.

- Sync-endpoint threadpool queueing is measurable but modest: median-across-runs mean 2.07 ms,
  p95 bucket upper bound 10 ms and p99 bucket upper bound 25 ms.
- `Pool.connect()` elapsed is larger: median-across-runs mean 4.55 ms, p95 upper bound 25 ms and
  p99 upper bound 50 ms. This is not pure queue wait: the boundary also includes connection
  opening, pre-ping validation and checkout callbacks.
- Only 0.45% median of acquisitions began with all 15 configured connections checked out. Hard
  pool-capacity pressure at the sampled entry point is therefore too infrequent to support a pool
  size change as the primary remedy.
- Instrumentation overhead was below the observed run-to-run variation. Instrumented and
  uninstrumented median throughput differed by -0.19%, while their p95 and p99 medians were equal.

The next narrow experiment, if further attribution is required, should separate QueuePool record
retrieval/creation from pre-ping validation inside the benchmark-only process. Disabling pre-ping,
increasing pool size or changing AnyIO worker capacity is not supported by this evidence and could
trade reliability or database contention for an unproven latency benefit.

## Provenance and matched workload

- Branch: `perf/s4-wait-attribution`.
- Measurement HEAD: `fbfcd0df164af7f6377fcb45f81d7751e8fb8a44`.
- The worktree was intentionally dirty with the benchmark-only instrumentation; every raw summary
  records the changed paths and hashes.
- Host: Windows 10.0.26300, AMD64 Family 25 Model 117, 16 logical CPUs, 31.31 GiB RAM.
- Runtime: Python 3.11.16, Docker 29.8.2, PostgreSQL 16.15, one Uvicorn worker.
- Libraries: SQLAlchemy 2.1.3, FastAPI 0.142.2, Starlette 1.7.0, AnyIO 4.15.1 and Uvicorn 0.54.0.
- Pool: size 5, maximum overflow 10, timeout 30 seconds, `pool_pre_ping=True`.
- S4/80: 80 users at 10 users/s; 56 catalogue users and 24 ticket buyers; 500 seeded events;
  seed `20260920`; fixed clock `2030-01-01T12:00:00Z`; 30-second full-load warm-up followed by
  120 measured seconds.
- `--capacity-mode` retained Rate Limiting enforcement with the documented local-only high limits.
- Every reset/migration/seed targeted the validated disposable PostgreSQL database. Development
  data and volumes were not reset or removed.

The order was deliberately alternated to reduce time-order bias: **A-B, B-A, A-B**, where A is the
normal benchmark API target and B is the explicit wait-instrumented target.

## Validated measurement semantics

Instrumentation is enabled only by `--wait-instrumentation`. Normal benchmark and production
commands continue to start `app.main:app`; instrumented runs start
`benchmark.instrumented_app:app` and reject non-benchmark environments. No request can enable it.

All durations use `time.perf_counter`, which is monotonic. A marker file written immediately after
Locust resets its warm-up statistics gates recording to the measured interval. The recorder stores
only bounded histograms, counts and finite pool occupancy buckets. It records no route parameter,
request body, credential, address, email, token, database URL, reservation identifier or limiter
key.

### Pool acquisition elapsed

The probe wraps the actual engine instance's public `Pool.connect()` call from entry until it
returns or raises. For SQLAlchemy 2.1.3 this covers `_ConnectionFairy._checkout`, including
QueuePool retrieval/waiting, possible connection creation, pre-ping validation and checkout event
callbacks. It deliberately does not call post-acquisition checkout/checkin hold time “pool wait”.

`checkedout()` and `overflow()` are sampled immediately before the call. A checked-out count of 15
means the configured capacity was fully checked out at that instant, but a connection may return
between the snapshot and the internal queue operation. Conversely, capacity may become full just
after the snapshot. Occupancy is therefore supporting evidence, not a per-sample proof of queue
contention.

### Threadpool queue and execution

FastAPI 0.142.2 routes sync endpoints through module-level `run_in_threadpool` with
`_run_sync_endpoint`. In the benchmark process only, the probe recognizes that exact function,
records immediately before scheduling, wraps the function passed to Starlette/AnyIO and records
when the worker begins. Endpoint execution is recorded separately from worker start until the sync
call returns or raises. It excludes dependency execution and response serialization.

Focused tests forced a one-connection pool delay and a one-token AnyIO worker delay. The expected
distribution rose in each test while the unrelated distribution remained empty. A real EventHub
`GET /health` request also proved that the hook covers the application's sync-route path.

Histogram p50/p95/p99 values below are bucket upper bounds, not interpolated exact percentiles.
The non-trivial threshold is strictly greater than 5 ms.

## Paired application results

| Pair/run | Mode | req/s | p50 | p95 | p99 | CPU mean / peak | RSS mean / peak | Failures |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1A | normal | 201.19 | 30 ms | 100 ms | 150 ms | 110.47% / 134.9% | 100.95 / 101.43 MiB | 0 |
| 1B | instrumented | 201.34 | 30 ms | 110 ms | 160 ms | 110.11% / 139.4% | 101.36 / 102.24 MiB | 0 |
| 2B | instrumented | 200.38 | 29 ms | 110 ms | 160 ms | 110.08% / 139.9% | 101.71 / 102.11 MiB | 0 |
| 2A | normal | 200.26 | 31 ms | 110 ms | 160 ms | 112.86% / 140.9% | 101.92 / 102.53 MiB | 0 |
| 3A | normal | 200.76 | 30 ms | 110 ms | 160 ms | 111.62% / 137.0% | 101.36 / 102.16 MiB | 0 |
| 3B | instrumented | 200.08 | 29 ms | 120 ms | 170 ms | 110.41% / 137.0% | 101.65 / 102.70 MiB | 0 |
| A median | normal | **200.76** | **30 ms** | **110 ms** | **160 ms** | **111.62% / 137.0%** | **101.36 / 102.16 MiB** | **0** |
| B median | instrumented | **200.38** | **29 ms** | **110 ms** | **160 ms** | **110.11% / 139.4%** | **101.65 / 102.24 MiB** | **0** |

CPU uses the benchmark runner's process-tree semantics: 100% is one logical CPU. All requests
succeeded and no formal saturation condition was reached.

### Paired instrumentation overhead

| Pair | B versus A throughput | p50 change | p95 change | p99 change | CPU mean change | RSS mean change |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | +0.077% | 0 ms | +10 ms | +10 ms | -0.36 points | +0.40 MiB |
| 2 | +0.062% | -2 ms | 0 ms | 0 ms | -2.78 points | -0.21 MiB |
| 3 | -0.340% | -1 ms | +10 ms | +10 ms | -1.21 points | +0.29 MiB |
| Median A versus B | -0.189% throughput | -1 ms | 0 ms | 0 ms | -1.51 points | +0.29 MiB |

The throughput ranges overlap: A 200.26-201.19 req/s and B 200.08-201.34 req/s. CPU moves in the
opposite direction from a simple overhead hypothesis. The probe has some cost, but these pairs do
not resolve it from host/process variation; no correction was applied to the wait distributions.

## Instrumented wait distributions

### Pool acquisition elapsed

| Run | Samples | Mean | p50 <= | p95 <= | p99 <= | >5 ms | Maximum | checked-out=15 at entry | overflow=10 at entry |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1B | 24,277 | 4.48 ms | 2.5 ms | 25 ms | 50 ms | 18.44% | 81.47 ms | 108 (0.44%) | 171 (0.70%) |
| 2B | 24,180 | 4.55 ms | 2.5 ms | 25 ms | 50 ms | 18.76% | 99.63 ms | 126 (0.52%) | 191 (0.79%) |
| 3B | 24,126 | 4.58 ms | 2.5 ms | 25 ms | 50 ms | 18.73% | 105.39 ms | 109 (0.45%) | 180 (0.75%) |

The >5 ms acquisition fraction is much larger than the full-capacity-at-entry fraction. Because
the two aggregates are not a joint per-sample trace and occupancy can race, this does not prove the
remaining time is pre-ping or connection work. It does show that the observed `Pool.connect()` tail
must not be described wholesale as QueuePool contention.

### Threadpool queue and sync execution

| Run | Queue samples | Queue mean | Queue p50 <= | Queue p95 <= | Queue p99 <= | Queue >5 ms | Execution mean / p95 <= / p99 <= |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1B | 24,277 | 2.06 ms | 2.5 ms | 10 ms | 25 ms | 9.84% | 16.53 / 50 / 100 ms |
| 2B | 24,180 | 2.07 ms | 2.5 ms | 10 ms | 25 ms | 10.17% | 16.48 / 50 / 100 ms |
| 3B | 24,126 | 2.13 ms | 2.5 ms | 10 ms | 25 ms | 10.68% | 16.49 / 50 / 100 ms |

Recorder coverage was 99.94%, 99.98% and 99.96% of Locust request totals. The small difference is
at the asynchronous marker boundary; every recorded schedule had a matching worker start and
completion, and the S4 workload endpoints are sync routes.

These intervals overlap within request handling. Pool acquisition occurs during endpoint execution,
and both occur after threadpool scheduling. They must not be added or subtracted as exclusive
latency components.

## Observations versus inferences

### Observed

- All six paired runs completed without HTTP failures or saturation.
- The probe did not produce a measurable throughput regression beyond normal variation.
- Threadpool queue p95 stayed in the <=10 ms bucket in all three runs; about 10% exceeded 5 ms.
- `Pool.connect()` p95 stayed in the <=25 ms bucket; about 18.7% exceeded 5 ms.
- Full checked-out capacity at acquisition entry occurred in fewer than 0.53% of samples.
- Sync endpoint execution had a <=50 ms p95 bucket and about a 16.49 ms mean.

### Inferred, not proven

- Threadpool scheduling contributes some high-load latency but does not by itself explain a request
  p95 of 110-120 ms or the historical 55-to-130 ms change.
- Persistent hard pool-capacity exhaustion is not supported as the dominant bottleneck.
- The larger `Pool.connect()` tail is more likely a mixture of short queueing, pre-ping/database
  round trips, connection lifecycle work and host scheduling. The current boundary cannot assign
  percentages to those causes.
- Execution/framework/database work remains more prominent than either isolated scheduling
  interval, but overlapping histograms do not prove causation.

## Recommendation

No pool-size, worker-token, async-conversion, cache, index or security-policy optimization is
justified by this task.

If another diagnostic task is approved, use a version-guarded benchmark-only QueuePool subclass to
time internal record retrieval/creation separately and a benchmark-only timing wrapper around the
pre-ping operation. Repeat the same alternating pairs and retain the default production settings.
That experiment could determine whether the 25-50 ms `Pool.connect()` tail is primarily validation,
connection lifecycle or actual queueing. Disabling pre-ping as an optimization before that evidence
would risk surfacing stale connections; increasing pool or worker capacity could increase database
contention without improving tail latency.

## Raw local evidence

Ignored artifacts:

- `artifacts\benchmarks\s4-wait-attribution\pair1-a-uninstrumented\20261202T171319Z`
- `artifacts\benchmarks\s4-wait-attribution\pair1-b-instrumented\20261202T171614Z`
- `artifacts\benchmarks\s4-wait-attribution\pair2-b-instrumented\20261202T171924Z`
- `artifacts\benchmarks\s4-wait-attribution\pair2-a-uninstrumented\20261202T172218Z`
- `artifacts\benchmarks\s4-wait-attribution\pair3-a-uninstrumented\20261202T172513Z`
- `artifacts\benchmarks\s4-wait-attribution\pair3-b-instrumented\20261202T172808Z`

Each instrumented run contains a sanitized `wait-attribution.json`; each `result.json` embeds the
same aggregate. Raw artifacts remain local and ignored.

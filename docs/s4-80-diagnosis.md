# S4/80 high-load diagnosis

## Decision

The reported S4/80 slowdown is observable, but this investigation does **not** identify one proven
root cause and therefore does not justify an optimization yet. A fresh three-repetition reference
was materially faster than the committed AFTER median, while a later low-intrusion run reproduced
the slower result. The tail-latency increase is real on this host, but its magnitude is sensitive to
run time and host state.

The next measurement should instrument true SQLAlchemy pool acquisition wait and AnyIO threadpool
queue time in the benchmark process only. It should use monotonic clocks, bounded labels and an
alternating paired run order. That evidence is needed before choosing pool, execution-model or
query-path work.

## Provenance and workload

- Current diagnosis branch/HEAD: `perf/s4-high-load-diagnosis` at
  `3a1475154a519ba49f81e67395d5615cb2ea3a6b`.
- Measurement application commit: `506828e4720d9c701507f34db1faee3614a6b007`. All benchmark,
  metrics and profiler runs in this report were performed at that commit before the documentation
  merge; the later merge does not change their provenance.
- Committed AFTER evidence: `docs/benchmark-phase2-after.md`, introduced by
  `fcf6811a2c94d24378bdf26cbbbdf9179bc25e62` and merged into `origin/main` by PR #14 at
  `3a1475154a519ba49f81e67395d5615cb2ea3a6b`. The current diagnosis branch contains both commits.
- Host: Windows 10.0.26300, AMD64 Family 25 Model 117, 16 logical CPUs, 31.31 GiB RAM.
- Runtime: Python 3.11.16, Docker 29.8.2, PostgreSQL 16.15, one Uvicorn worker.
- SQLAlchemy pool: size 5, overflow 10, timeout 30 seconds.
- Seed: 500 published events, random seed `20260920`, fixed clock
  `2030-01-01T12:00:00Z`.
- Load: 80 users, spawn rate 10/s, 30-second discarded warm-up, 120-second measurement,
  unchanged S4 seed and wait times.
- S4 user mix: 56 catalogue users and 24 ticket buyers. Catalogue routes use the established
  5:3:2 event-list/city/detail weights; ticket buyers use the established 4:3:1
  list/create/cancel weights.
- Capacity mode remained enforcement-on. The spawned benchmark process used the documented
  1,000,000-request capacity policies; normal application policy was not changed or bypassed.
- Every reset and seed targeted the validated disposable `eventhub_test_disposable` database.
  Development data and volumes were not touched.

The committed comparison being investigated is:

| Metric | BEFORE median | committed AFTER median | Difference |
| --- | ---: | ---: | ---: |
| Throughput | 212.05 req/s | 197.42 req/s | -6.90% |
| p95 | 55 ms | 130 ms | +136.36% |
| API process-tree CPU mean | 80.37% | 115.41% | +35.04 percentage points |

CPU uses the runner's process-tree semantics: 100% is one logical CPU. Both reports had zero
request failures and did not reach the formal saturation rule.

## Method

The investigation first inspected the benchmark runner, S4 route mix, sync FastAPI execution,
query services, SQLAlchemy repositories/pool events, Rate Limiting and observability middleware.
It then ran:

1. an uninstrumented exact S4/80 reference with three repetitions;
2. one low-intrusion observation run with two `/metrics` snapshots and PostgreSQL point-in-time
   status checks;
3. a 20-second, 100 Hz nonblocking wall-stack sample; and
4. a 60-second, 25 Hz nonblocking GIL-only sample.

`py-spy 0.4.4` was invoked ephemerally through `uvx`; it was not added to project dependencies or
lockfiles. Raw ignored artifacts are under:

- `artifacts\benchmarks\s4-diagnosis-reference\20261202T153423Z`
- `artifacts\benchmarks\s4-diagnosis-profiled\20261202T154418Z`
- `artifacts\benchmarks\s4-diagnosis-metrics\20261202T154957Z`
- `artifacts\benchmarks\s4-diagnosis-gil-profile\20261202T155300Z`

No request body, credential, token, database URL, client address, email or raw limiter key is
included in this report.

## Uninstrumented reference

| Repetition | req/s | p50 | p95 | p99 | CPU mean | CPU peak | RSS mean | RSS peak |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 207.76 | 19 ms | 75 ms | 120 ms | 96.52% | 118.4% | 100.84 MiB | 101.52 MiB |
| 2 | 207.25 | 20 ms | 81 ms | 130 ms | 97.55% | 121.2% | 100.51 MiB | 101.12 MiB |
| 3 | 206.67 | 20 ms | 92 ms | 140 ms | 100.17% | 128.8% | 101.89 MiB | 102.28 MiB |
| Median | **207.25** | **20 ms** | **81 ms** | **130 ms** | **97.55%** | **121.2%** | **100.84 MiB** | **101.52 MiB** |

All three repetitions had zero failures and saturation was not reached. Across them, there were
5,095 HTTP 201 responses and 69,380 other successful 2xx responses.

Compared with BEFORE, this fresh median is -2.26% throughput, +47.27% p95 and +21.38% CPU mean.
Compared with the committed AFTER median, it is +4.98% throughput, -37.69% p95 and -15.47% CPU
mean. The original regression magnitude therefore did not repeat in this first block, although the
tail remained slower than BEFORE.

The later low-intrusion run produced 192.87 req/s, p50 41 ms, p95 150 ms, p99 220 ms and CPU mean
117.92%, with zero failures. That is close to, and slightly worse than, the committed AFTER result.
It demonstrates temporal/host-state variability large enough to confound a single-run causal
comparison.

## Measured request-time components

The two metrics snapshots covered 10,071 completed workload requests in the low-intrusion run.
They are counter deltas, not a per-request trace.

| Component | Result | Interpretation |
| --- | ---: | --- |
| HTTP middleware duration | 487.259 s / 10,071 = **48.382 ms/request** | Includes queueing, limiter, application, database acquisition/hold, mapping and serialization. |
| SQL execution | 93.321 s / 20,988 = **4.446 ms/query** | About 2.084 queries and 9.267 ms aggregate SQL time per workload request. |
| Connection hold after checkout | 130.624 s / 10,072 = **12.969 ms/checkout** | Starts only after a connection was acquired; SQL time is a subset. |
| True pool acquisition wait | **NOT MEASURED** | The current checkout callback runs after acquisition and cannot measure this. |
| AnyIO threadpool queue time | **NOT MEASURED** | HTTP duration includes it, but no enqueue/start timestamps exist. |
| Database lock wait | **NOT CONTINUOUSLY MEASURED** | One snapshot saw zero ungranted locks; this does not exclude short waits. |
| PostgreSQL I/O time | **NOT MEASURED** | Timing counters were not enabled; zero timing values must not be read as zero I/O. |

One PostgreSQL snapshot during load saw two active sessions, three idle sessions, three idle-in-
transaction sessions and zero ungranted locks. It is weak negative evidence against persistent lock
contention, not proof that lock waits never occurred.

The request-duration total cannot be safely decomposed by subtraction: requests overlap across
threads, SQL time is nested inside connection hold time and no queue/acquisition spans exist.

## Sampled CPU evidence and profiler overhead

The GIL-only profile produced 934 usable samples and 300 stack-read errors (24.31% of attempts).
Exclusive leaf-frame classification was:

| Leaf category | Samples |
| --- | ---: |
| SQLAlchemy | 23.98% |
| asyncio | 15.85% |
| psycopg | 14.78% |
| standard library/other | 9.53% |
| EventHub application code | 8.46% |
| FastAPI | 8.24% |
| AnyIO | 6.85% |
| Pydantic | 4.50% |
| Starlette | 3.43% |
| Uvicorn | 1.71% |
| metrics registry | 1.07% |
| Rate Limiting | 0.96% |
| logging | 0.64% |

These percentages describe where the sampled Python stack ended. They are not native CPU shares,
they do not account for failed samples, and inclusive stacks overlap. The profile does not show a
single dominant EventHub function. The largest named leaf samples were SQLAlchemy cache-key work
(2.78%) and Pydantic JSON dumping (2.68%), which are too small and too uncertain to establish the
cause of the p95 increase.

Instrumentation comparisons were:

| Run | req/s | p95 | CPU mean | Difference from uninstrumented median |
| --- | ---: | ---: | ---: | --- |
| 20 s wall profile, 100 Hz | 196.87 | 160 ms | 106.18% | -5.01% req/s, +97.53% p95, +8.63 CPU points |
| 60 s GIL profile, 25 Hz | 197.93 | 120 ms | 114.99% | -4.50% req/s, +48.15% p95, +17.43 CPU points |

The wall profile had 1,833 usable samples and 265 errors (12.63% of attempts). Against the
immediately preceding low-intrusion run, however, the GIL-profiled run was **2.62% faster**, had a
20% lower p95 and used 2.94 fewer CPU percentage points. The direction conflicts with the
three-repetition comparison. Profiler overhead is therefore bounded by observed differences but
cannot be causally isolated from host variance; both profiles are qualitative only.

## Observations and inferences

### Observed

- The committed AFTER aggregate values were confirmed from their committed report and provenance.
- A later run reproduced the high CPU and high p95, while the initial three repetitions were
  faster. All diagnosis runs had zero HTTP failures and no formal saturation.
- SQL execution averaged 4.446 ms/query and post-acquisition connection hold averaged 12.969 ms in
  the measured window.
- Capacity-mode limiter decisions remained enabled and allowed; sampled Rate Limiting leaf work was
  below 1%.
- Sampled metrics-registry and logging leaf work was also small. No current-run ablation was made.
- No persistent database lock queue was seen in the single snapshot.

### Inferred, not proven

- The regression is likely a combination of increased per-request Python/framework/ORM work and a
  queueing effect that becomes visible at S4/80. The current evidence cannot distinguish threadpool
  queueing from pool acquisition or another host scheduler effect.
- Rate Limiting, observability metrics or CQRS-lite query responsibility changes are not supported
  as the sole cause. Aggregate timing alone cannot assign causation to any Phase 2 feature.
- A pool-size change, async conversion, index, cache or query rewrite would be premature.

## Next measurement before optimization

Use a benchmark-only, disabled-by-default diagnostic launcher or hook that records:

1. monotonic time immediately before and immediately after the real `QueuePool.connect()` call;
2. monotonic threadpool enqueue and worker-start time around sync endpoint execution; and
3. the existing HTTP, connection-hold and SQL timings under the same correlation-free bounded
   labels.

Run at least three alternating uninstrumented/instrumented S4/80 pairs on the same disposable
database recipe, record instrumentation overhead and correlate p95 intervals with pool and
threadpool wait histograms. Do not expose identifiers or add a production bypass.

Expected value: this measurement should determine whether the next small PR belongs in connection
use/transaction scope, sync execution boundaries or neither. The principal trade-off is diagnostic
overhead; changing pool or execution behavior before measuring also risks weakening transaction,
inventory and security guarantees. No optimization is recommended from the current evidence.

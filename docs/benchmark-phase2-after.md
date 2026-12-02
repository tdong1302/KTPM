# Phase 2 AFTER benchmark

## Decision summary

The merged Phase 2 system passed the established S1-S4 benchmark with no unexpected HTTP failure,
timeout or inventory-invariant violation. S1-S3 improved on this machine, while the S4 saturation
sweep shows a reproducible high-load regression: at 80 users, median throughput changed from
212.05 to 197.42 requests/second (-14.63, -6.90%), p95 changed from 55 to 130 ms (+75 ms,
+136.36%), and mean API-process-tree CPU changed from 80.37% to 115.41% (+35.04 percentage
points, +43.60%). The AFTER throughput range, 192.40-198.43 requests/second, does not overlap the
BEFORE range, 212.03-213.01.

This evidence supports a focused profiling and wait-time diagnosis at S4/80 users. It does **not**
yet support a specific production optimization, pool-size change, index, cache, async conversion or
architecture change.

## Provenance and comparability

| Item | BEFORE | AFTER |
|---|---|---|
| Application commit | `e592db3228863b05fe08073a76e5442cfbbb9d83` | `506828e4720d9c701507f34db1faee3614a6b007` |
| Measurement worktree | Dirty because the then-new harness/docs were uncommitted; hashes are in its raw summary | Clean at measurement start; `git_changed_paths` is empty |
| Raw artifact | `artifacts/benchmarks/20261114T084247Z` plus the S4 continuation at `20261114T091902Z` | `artifacts/benchmarks/phase2-after-full/20261202T022235Z` |
| Measurement time | See committed BEFORE provenance | 2026-12-02 02:22:35-03:45:30 UTC (09:22:35-10:45:30 Asia/Saigon) |
| Host | Windows 10.0.26300; AMD64 Family 25 Model 117; 16 logical CPUs; 31.31 GiB RAM | Same recorded host characteristics |
| Runtime | Python 3.11.16; Docker Engine 29.8.2; PostgreSQL 16.15 | Same; Compose 5.5.1, uv 0.12.13, Locust 2.46.7 |
| Application stack | One Uvicorn worker; SQLAlchemy pool 5 + 10 overflow, 30 s timeout | Same; FastAPI 0.142.2, Uvicorn 0.54.0, SQLAlchemy 2.1.3, Alembic 1.20.0 |
| Data | Seed 20260920; clock 2030-01-01T12:00:00Z; 500 events except one event for S3 | Same |
| Repetitions / warm-up | Three; ramp followed by 30 s full-load warm-up | Same |
| Rate Limiting | Feature not yet present | Enforcement enabled in the spawned benchmark API; capacity policies described below |

The S1-S4 workload definitions, user counts, spawn rates, measured durations, seed, fixed clock,
database reset, warm-up boundary and three-repetition aggregation are aligned. The capacity results
are therefore comparable as an application-capacity comparison, with one important limitation: the
AFTER application executes the merged Rate Limiting code with high local-only limits, while BEFORE
did not contain that feature. Aggregate differences cannot identify the contribution of Rate
Limiting or any other Phase 2 component.

The disposable database was `eventhub_test_disposable` on the Compose test PostgreSQL service. Each
repetition reset and migrated only that validated target, then seeded deterministic data. The
development PostgreSQL database and volume were not reset, stopped or removed.

### Effective capacity policy

`--capacity-mode` did not disable Rate Limiting and did not use a request header or client bypass.
The spawned local benchmark process recorded `enforcement_enabled=true` and these effective
policies:

| Policy | Effective capacity value |
|---|---:|
| Login by IP + email | 1,000,000 / 60 s |
| Login independently by IP | 1,000,000 / 60 s |
| Registration | 1,000,000 / 300 s |
| Public event search | 1,000,000 / 60 s |
| Booking creation | 1,000,000 / 60 s |
| Reservation creation | 1,000,000 / 60 s |

These values apply only to the API process spawned by the benchmark runner. Production/default
configuration is not changed by the run.

## Method

The command was:

```cmd
scripts\run-benchmark.cmd --scenario s1 --scenario s2 --scenario s3 --scenario s4 --capacity-mode --output-dir artifacts\benchmarks\phase2-after-full
```

The runner used the committed definitions:

- S1: 50 users, spawn rate 10/s, 180 measured seconds, 500 events.
- S2: 100 users, spawn rate 20/s, 300 measured seconds, 500 events.
- S3: 100 users, spawn rate 50/s, 120 measured seconds, one event.
- S4: 1, 5, 10, 20, 40 and 80 users, 120 measured seconds at each level, 500 events.
- Three repetitions per scenario/level after ramp and a 30-second full-load warm-up.

Locust's quitting-hook snapshot is authoritative. CPU and RSS are sampled once per second after the
warm-up marker for the API process tree. CPU 100% means one logical CPU, so values above 100% mean
more than one logical core, not whole-machine saturation. RSS is the summed resident set of that
same process tree. Health probes and setup traffic are excluded from workload latency and
throughput. SQLAlchemy pool acquisition wait remains **NOT YET MEASURED**; connection hold time must
not be described as acquisition wait.

## BEFORE / AFTER comparison

Values are medians of three repetitions. Parentheses on AFTER throughput and latency contain the
observed repetition range. Percentage changes use BEFORE as the denominator; lower latency is
better.

| Scenario | BEFORE req/s | AFTER req/s (range) | Absolute / % | p50 BEFORE -> AFTER (range) | p95 BEFORE -> AFTER (range) | p99 BEFORE -> AFTER (range) |
|---|---:|---:|---:|---:|---:|---:|
| S1 | 155.78 | 156.83 (156.74-156.97) | +1.05 / +0.68% | 14 -> 12 (12-12), -14.29% | 39 -> 33 (32-33), -15.38% | 81 -> 68 (68-69), -16.05% |
| S2 | 226.12 | 247.47 (247.14-247.66) | +21.35 / +9.44% | 75 -> 33 (32-34), -56.00% | 180 -> 130 (130-130), -27.78% | 240 -> 180 (170-180), -25.00% |
| S3 | 240.82 | 253.11 (253.01-255.05) | +12.29 / +5.11% | 48 -> 25 (23-25), -47.92% | 140 -> 110 (100-110), -21.43% | 190 -> 160 (150-160), -15.79% |
| S4 / 1 | 3.06 | 3.14 (3.13-3.14) | +0.08 / +2.48% | 11 -> 12 (12-12), +9.09% | 15 -> 16 (15-16), +6.67% | 16 -> 17 (17-18), +6.25% |
| S4 / 5 | 12.63 | 12.58 (12.51-12.75) | -0.05 / -0.41% | 11 -> 12 (12-12), +9.09% | 16 -> 17 (17-17), +6.25% | 18 -> 20 (20-21), +11.11% |
| S4 / 10 | 26.91 | 26.63 (26.50-27.08) | -0.28 / -1.03% | 11 -> 12 (12-12), +9.09% | 16 -> 17 (17-17), +6.25% | 19 -> 24 (22-24), +26.32% |
| S4 / 20 | 53.99 | 53.63 (53.19-53.84) | -0.36 / -0.66% | 10 -> 12 (12-12), +20.00% | 16 -> 19 (19-19), +18.75% | 20 -> 30 (27-31), +50.00% |
| S4 / 40 | 108.53 | 106.76 (106.41-106.77) | -1.77 / -1.63% | 10 -> 14 (14-14), +40.00% | 18 -> 31 (29-31), +72.22% | 42 -> 67 (58-75), +59.52% |
| S4 / 80 | 212.05 | 197.42 (192.40-198.43) | -14.63 / -6.90% | 14 -> 35 (33-39), +150.00% | 55 -> 130 (120-160), +136.36% | 100 -> 190 (170-220), +90.00% |

### Status distribution and correctness

| Scenario | AFTER measured statuses across all repetitions | Unexpected failures | Correctness evidence |
|---|---|---:|---|
| S1 | 84,995 other 2xx | 0 | All catalogue operations succeeded |
| S2 | 15,293 `201`; 207,870 other 2xx | 0 | Booking/create/list/cancel mix completed |
| S3 | 3,096 `201`; 3,243 expected sold-out `409`; 85,489 other 2xx | 0 | PostgreSQL inventory invariant passed 3/3 |
| S4 / 1 | 1,133 other 2xx | 0 | No error |
| S4 / 5 | 459 `201`; 4,100 other 2xx | 0 | No error |
| S4 / 10 | 638 `201`; 9,041 other 2xx | 0 | No error |
| S4 / 20 | 1,354 `201`; 18,026 other 2xx | 0 | No error |
| S4 / 40 | 2,608 `201`; 36,000 other 2xx | 0 | No error |
| S4 / 80 | 4,955 `201`; 66,022 other 2xx | 0 | No error |

The S3 invariant is checked against PostgreSQL after every repetition:
`available_tickets + SUM(CONFIRMED booking quantity) = total_tickets`. Expected sold-out `409`
responses are business outcomes, not load-test failures.

### Process-tree resources

| Scenario | CPU mean BEFORE -> AFTER | Change | RSS mean BEFORE -> AFTER | Change |
|---|---:|---:|---:|---:|
| S1 | 68.93% -> 60.30% | -12.52% | 96.46 -> 96.46 MB | 0.00% |
| S2 | 131.30% -> 112.54% | -14.29% | 105.28 -> 105.31 MB | +0.03% |
| S3 | 125.18% -> 107.62% | -14.03% | 102.90 -> 103.64 MB | +0.72% |
| S4 / 1 | 1.73% -> 1.95% | +12.89% | 86.74 -> 87.92 MB | +1.37% |
| S4 / 5 | 6.07% -> 7.68% | +26.56% | 88.35 -> 89.43 MB | +1.22% |
| S4 / 10 | 12.28% -> 14.51% | +18.15% | 90.14 -> 91.35 MB | +1.34% |
| S4 / 20 | 21.67% -> 27.46% | +26.74% | 91.26 -> 92.39 MB | +1.24% |
| S4 / 40 | 39.15% -> 53.11% | +35.66% | 94.04 -> 95.51 MB | +1.57% |
| S4 / 80 | 80.37% -> 115.41% | +43.60% | 99.12 -> 101.95 MB | +2.86% |

At S4/80 the AFTER median peak was 144.0% CPU and 102.67 MB RSS, versus 106.0% and
100.05 MB BEFORE. RSS growth is small and bounded over these 120-second steps; this is not evidence
of a memory leak. CPU is far below all 16 logical CPUs, so the result is also not proof of host CPU
saturation.

## Normal Rate Limiting smoke — non-comparable

The separate default-policy command was:

```cmd
scripts\run-benchmark.cmd --scenario s1 --smoke --output-dir artifacts\benchmarks\phase2-after-enforced-smoke
```

Its per-run artifact is
`artifacts/benchmarks/phase2-after-enforced-smoke/20261202T022023Z/s1-u50-r1`. After the smoke
warm-up, the authoritative snapshot contained 801 requests and 754 failures. The Locust failures
CSV identifies all 754 failures on public search groups as HTTP 429. The 47 successful requests
were event-detail requests, which are outside the public-search policy. This proves the default
policy still enforces throttling.

The status hook labels those Locust HTTP failures as `transport_error`; the failures CSV contains
the specific HTTP 429 classification. This labeling issue is a reporting limitation, not a missing
Rate Limiting check. The smoke throughput is intentionally **NON-COMPARABLE** with capacity results
and is not used in any BEFORE/AFTER calculation.

A preceding capacity smoke also passed at
`artifacts/benchmarks/phase2-after-capacity-smoke/20261202T021928Z`: S1 completed at 157.10
requests/second with 0 failures, and provenance recorded enforcement enabled with the capacity
policies.

## Assessment

### Observations

1. S1 is effectively stable in throughput (+0.68%) with lower latency and a narrower AFTER range.
2. S2 and S3 have higher throughput and lower latency on this host. S3 preserved the inventory
   invariant in every repetition. These are aggregate observations, not component attribution.
3. S4 is close to BEFORE through 20 users. At 40 users tail latency grows materially; at 80 users
   throughput, latency, CPU and run-to-run variation all move adversely. The non-overlapping
   throughput ranges make the 80-user local regression credible.
4. The harness still reports that its formal saturation condition was not reached: all requests
   succeeded and throughput continued to rise from 40 to 80 users. That statement does not erase
   the stronger early-queueing signal.

### Inferences and uncertainty

The most credible bottleneck signal is application-side CPU/scheduling overhead in the mixed S4
path at high concurrency. It is supported by increased process-tree CPU alongside lower throughput
and higher tail latency. It is **not** proof that Rate Limiting, observability, SQLAlchemy pool wait,
PostgreSQL execution, threadpool scheduling or one specific route caused the regression. Pool
acquisition wait, threadpool queue time and lock wait were not captured. No independent completion
or reservation worker process is started by this benchmark, so background-worker runtime cost is
not measured.

CQRS-lite primarily moved read orchestration into query services while retaining the same database
and synchronous request model. The aggregate S1-S3 changes do not prove a CQRS performance gain.
Likewise, the merged reservations, observability and Rate Limiting changes are present together;
aggregate AFTER data cannot assign causation among them. The Reservation UI itself is static client
delivery and is not exercised by the Locust workload.

## Prioritized recommendation

Run one focused diagnostic task at the unchanged S4/80 workload:

1. collect a sampled CPU profile grouped by route and middleware;
2. record request queue/threadpool time and true SQLAlchemy pool-acquisition wait separately from
   connection hold/query duration; and
3. use controlled local-only ablations to identify whether Rate Limiting bookkeeping,
   observability, query mapping or database wait explains the additional CPU and tail latency.

One small candidate optimization to investigate is reducing per-request Rate Limiting store
bookkeeping or critical-section work **if and only if** the profile attributes a material fraction
of S4/80 CPU to it. Policies and enforcement must remain unchanged. The current evidence does not
justify implementing that optimization yet.

## Limitations

- These are local Windows/Docker Desktop measurements, not production capacity claims.
- S4 stops at the committed safe maximum of 80 users; the actual saturation point is unknown.
- BEFORE and AFTER run on matched infrastructure, but application commits differ by the combined
  Phase 2 changes. No causal claim can be derived from aggregate deltas.
- The normal-policy 429 smoke is intentionally separate and non-comparable.
- Pool acquisition, threadpool queue, PostgreSQL query/lock wait and per-component CPU cost remain
  unmeasured.
- Repetitions reduce but do not eliminate background OS and Docker scheduling noise.
- Raw artifacts are ignored local evidence; the sanitized medians, ranges, status totals,
  provenance and artifact paths above are the auditable committed-size summary.

# Benchmark HTTP failure classification

## Scope and root cause

The Locust request hook passes both the response status and its failure exception to
`HttpResultCounter`. The classifier previously checked the exception first, so a real
HTTP 429 response was labeled `transport_error`. Other HTTP error responses could be
misclassified the same way. This was a reporting defect; Locust still counted these
requests as failures. The historical Phase 2 AFTER report and its measurements remain
unchanged.

The classifier now uses a valid HTTP status (100–599) before inspecting an exception.
HTTP 429 has a distinct `http_429_rate_limited` bucket; other 4xx and 5xx responses
retain their HTTP buckets. An absent or zero status with a connection exception is a
transport failure, and a timeout without an HTTP response remains `timeout`.

## Files changed

- `benchmark/support.py` — corrected classification and a strict helper for recognizing
  an expected, default-policy rate-limit smoke.
- `benchmark/run_baseline.py` — renders the JSON status counts in the Markdown summary.
  Locust exit code 1 is accepted only for the S1 `--smoke` with the default enforced
  policy verified against both recorded provenance and the effective spawned-process
  environment. Every failure must be a classified HTTP 429, and status counts must
  equal the request total. S2–S4, capacity mode, changed/disabled policy, other
  failures and other nonzero exits remain fatal.
- `tests/unit/test_benchmark_support.py` — regressions for 429, 403, 503, successful
  200/201, transport and timeout cases, plus the strict smoke condition.
- `tests/unit/test_benchmark_runner.py` — runner CLI call-site tests for scenario,
  smoke, capacity and policy boundaries, plus runner exit-code validation.
- This report.

No application route, rate-limit policy, workload, Locust success/failure rule,
scenario, migration or benchmark threshold changed.

## Before and after evidence

The committed AFTER report records that a default-policy S1 smoke had 801 requests,
754 Locust failures identified as HTTP 429 in the failures CSV, while the status hook
called them `transport_error`. It is historical evidence, not a new measurement.

The first local S1 smoke with the corrected classifier produced 568 measured requests:
48 `http_2xx_other`, 520 `http_429_rate_limited`, and 520 Locust failures. Its runner
stopped on Locust's expected failure exit before producing a human summary. The narrow
smoke-exit handling above addressed that reporting gap.

The final local smoke used the default enforced policy, including public event search
at 60 requests per 60 seconds per IP. Its measured snapshot and JSON summary contain
809 requests: 62 `http_2xx_other`, 747 `http_429_rate_limited`, zero
`transport_error`, and 747 Locust failures. The Markdown summary displays the same
62/747 status counts. Locust still exited 1 because of the 747 HTTP failures; the
runner recognized this as the expected, rate-limited smoke and completed. Artifacts:
`artifacts/benchmarks/http-failure-classification-smoke-final/20261202T205823Z`
(ignored local files). This short smoke is **not comparable** to S4 capacity results.
It was measured before the runner call-site restriction and was not repeated or
reinterpreted for that change.

## Verification

Commands were run from the repository using Windows CMD:

```cmd
.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider tests\unit\test_benchmark_support.py tests\unit\test_benchmark_runner.py -q
.venv\Scripts\ruff.exe format --check benchmark\run_baseline.py tests\unit\test_benchmark_runner.py tests\unit\test_benchmark_support.py
.venv\Scripts\ruff.exe check benchmark\run_baseline.py tests\unit\test_benchmark_runner.py tests\unit\test_benchmark_support.py
scripts\run-benchmark.cmd --scenario s1 --smoke --output-dir artifacts\benchmarks\http-failure-classification-smoke-final
scripts\quality-gate.cmd
git diff --check
```

- Focused benchmark tests: 32 passed. The 15 new runner tests exercise S1 versus
  S2/S3/S4, normal versus capacity mode, disabled and non-default policy metadata,
  a changed effective policy environment, expected 429, HTTP 5xx, transport errors,
  mismatched totals and other nonzero Locust exits. Focused Ruff format and lint passed.
- Final S1 smoke: runner exit 0; Locust exit 1 for expected HTTP 429 failures; counts
  above agree across the status snapshot, JSON and Markdown summary. This was the
  earlier classification smoke; no new benchmark was run for the boundary fix.
- Quality gate after the boundary fix: passed. Locked dependencies checked;
  Ruff format checked 135 files and Ruff lint passed; Docker Compose validated;
  preflight had 0 failures and 0
  warnings; Alembic `heads` and `current` both reported `8d2fe144b7c0 (head)`;
  all 14 PostgreSQL domain check constraints passed. Full suite: 349 passed, 0
  failed, 0 skipped in 16.12 seconds, including 11 PostgreSQL concurrency cases
  against the disposable test database. Application coverage was 96.88% against
  the 95% gate. Git whitespace check passed.

## Limitations and final state

The smoke is a five-second measurement after a two-second warm-up. It establishes
classification and consistent counts, not throughput or S4 behavior. The benchmark
runner's existing disposable PostgreSQL target was used; the test service was
stopped by the wrappers. Development data and volumes were preserved. Runner tests
mock Docker, the API and Locust; they verify the selection and exit logic without
claiming a new end-to-end measurement.

- Branch: `fix/benchmark-http-failure-classification`
- HEAD: `fbfcd0df164af7f6377fcb45f81d7751e8fb8a44`
- Final `git status --short --untracked-files=all`:

```text
 M benchmark/run_baseline.py
 M benchmark/support.py
 M tests/unit/test_benchmark_support.py
?? docs/task-reports/benchmark-http-failure-classification.md
?? tests/unit/test_benchmark_runner.py
```

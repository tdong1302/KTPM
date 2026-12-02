# Phase 2 S4/80 diagnosis task report

Outcome: **DIAGNOSIS COMPLETE; ROOT CAUSE NOT PROVEN; NO OPTIMIZATION IMPLEMENTED**.

## Scope

- Inspected the actual S4 workload, runner, route mix, FastAPI sync execution, SQLAlchemy pool and
  repository paths, query services, Rate Limiting and observability implementation.
- Re-ran exact S4/80 capacity workloads on the dedicated disposable PostgreSQL database.
- Collected low-intrusion metrics/DB snapshots and two sampled Python profiles.
- Quantified measurement limitations and selected the next measurement instead of changing
  application behavior.
- Did not change application code, configuration, dependencies, migrations, pool settings,
  security policy, API contract or business behavior.

The AFTER report used as prerequisite evidence was introduced at
`fcf6811a2c94d24378bdf26cbbbdf9179bc25e62` and merged into `origin/main` by PR #14 at
`3a1475154a519ba49f81e67395d5615cb2ea3a6b`. The current diagnosis branch now contains the report.
The measurements remain attributable to application commit
`506828e4720d9c701507f34db1faee3614a6b007`, before the documentation merge.

## Git safety

The worktree was clean before branch setup. Local `main` and `origin/main` both resolved to
`506828e4720d9c701507f34db1faee3614a6b007` with zero divergence. `main` was fast-forward checked,
and `perf/s4-high-load-diagnosis` was created from that commit. The target branch did not already
exist. No work was stashed, discarded or absorbed.

After PR #14 merged, the diagnosis branch was fast-forwarded to
`3a1475154a519ba49f81e67395d5615cb2ea3a6b`. At this handoff, that HEAD equals `origin/main` with
zero divergence and contains the prerequisite AFTER report. The local `main` ref remains at
`506828e4720d9c701507f34db1faee3614a6b007`; it was not switched or updated during this
documentation-only continuation.

## Files changed

Created:

- `docs/s4-80-diagnosis.md`
- `docs/task-reports/phase2-s4-diagnosis.md`

All raw benchmark/profile artifacts remain ignored under `artifacts/benchmarks/`. No source,
test, lockfile, migration or tracked benchmark implementation changed.

## Commands and exact results

Git setup and inspection, from Command Prompt:

```cmd
git status --short --untracked-files=all
git fetch origin
git switch main
git merge --ff-only origin/main
git switch -c perf/s4-high-load-diagnosis
git rev-list --left-right --count main...origin/main
```

Result: clean initial worktree; main/origin divergence `0  0`; branch created at `506828e`.

Current handoff inspection after PR #14:

```cmd
git branch --show-current
git rev-parse HEAD
git rev-parse origin/main
git rev-list --left-right --count HEAD...origin/main
git log --oneline -5 -- docs\benchmark-phase2-after.md
git merge-base --is-ancestor fcf6811a2c94d24378bdf26cbbbdf9179bc25e62 HEAD
git status --short --untracked-files=all
```

Result: branch `perf/s4-high-load-diagnosis`; HEAD and `origin/main` both `3a14751`; divergence
`0  0`; the AFTER report is present and `fcf6811` is an ancestor; only the two intentional diagnosis
reports are untracked.

Uninstrumented exact reference:

```cmd
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --capacity-mode --output-dir artifacts\benchmarks\s4-diagnosis-reference
```

Result: 3/3 repetitions completed, zero failures, saturation not reached. Median 207.25 req/s,
p50 20 ms, p95 81 ms, p99 130 ms, CPU mean 97.55%, RSS mean 100.84 MiB. Per-repetition values are
in `docs/s4-80-diagnosis.md`.

Low-intrusion metrics run:

```cmd
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --output-dir artifacts\benchmarks\s4-diagnosis-metrics
```

Two `/metrics` snapshots and point-in-time `pg_stat_database`, `pg_stat_activity` and `pg_locks`
queries were taken during measurement. Result: 192.87 req/s, p50 41 ms, p95 150 ms, p99 220 ms,
CPU mean 117.92%, zero failures. The snapshot delta covered 10,071 workload requests, 20,988 SQL
queries and 10,072 connection-hold observations. It measured 48.382 ms/request HTTP duration,
4.446 ms/query SQL execution and 12.969 ms/checkout post-acquisition hold. True pool acquisition
and threadpool queue time were not measured.

Profile runs:

```cmd
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --output-dir artifacts\benchmarks\s4-diagnosis-profiled
uvx py-spy record --pid <LOCAL_API_PID> --duration 20 --rate 100 --threads --nonblocking --format raw --output <IGNORED_RAW_PATH>
scripts\run-benchmark.cmd --scenario s4 --s4-levels 80 --repetitions 1 --capacity-mode --output-dir artifacts\benchmarks\s4-diagnosis-gil-profile
uvx py-spy record --pid <LOCAL_API_PID> --duration 60 --rate 25 --gil --threads --nonblocking --format raw --output <IGNORED_RAW_PATH>
```

Results:

- wall profile run: 196.87 req/s, p50 25 ms, p95 160 ms, p99 250 ms, CPU mean 106.18%, zero
  failures; 1,833 samples and 265 stack-read errors;
- GIL profile run: 197.93 req/s, p50 34 ms, p95 120 ms, p99 170 ms, CPU mean 114.99%, zero
  failures; 934 samples and 300 stack-read errors;
- `py-spy 0.4.4` was temporary through `uvx`; project dependencies were unchanged;
- Windows stack-read errors and contradictory adjacent-run deltas make the profiles qualitative,
  not causal evidence.

Relevant verification after documentation:

```cmd
uv run --frozen pytest tests\unit\test_benchmark_support.py -q
git diff --check
git diff --no-index --check NUL docs\s4-80-diagnosis.md
git diff --no-index --check NUL docs\task-reports\phase2-s4-diagnosis.md
docker compose --profile test ps postgres-test
git status --short --untracked-files=all
```

Results:

- benchmark support tests: **15 passed in 0.05 s**;
- tracked `git diff --check`: exit 0 with no output;
- both no-index checks: no whitespace-error output; exit 1 is expected because each new file
  differs from `NUL`;
- `postgres-test`: no running container was listed;
- final status: exactly the two intentional untracked report files shown below.

`scripts\quality-gate.cmd` was not run because no tracked code, test, dependency, migration or
runtime configuration changed; the task requires it only when tracked code changes.

## Resource cleanup

The benchmark wrapper stopped `postgres-test` after every run. The final Compose check showed no
running disposable test service. Only ignored, sanitized local measurement artifacts remain.
Development PostgreSQL data and volumes were preserved.

## Risks and limitations

- Fresh S4/80 results varied enough over time to obscure profiler overhead and prevent causal
  attribution from single-run comparisons.
- Pool acquisition wait and AnyIO threadpool queue time remain unmeasured.
- PostgreSQL lock state was sampled only once during load; short waits may have been missed.
- `py-spy` lost 12.63% of wall-profile attempts and 24.31% of GIL-profile attempts on this Windows
  Python runtime.

The previous documentation dependency is resolved by PR #14; it is no longer a diagnosis risk.

## Verification result and final state

Final branch/HEAD:

- branch: `perf/s4-high-load-diagnosis`
- HEAD: `3a1475154a519ba49f81e67395d5615cb2ea3a6b`
- status:

  ```text
  ?? docs/s4-80-diagnosis.md
  ?? docs/task-reports/phase2-s4-diagnosis.md
  ```

No commit, push, merge or pull request was created.

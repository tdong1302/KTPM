"""Benchmark-only wait attribution with bounded, identifier-free aggregates."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from threading import Lock
from typing import Any

import fastapi.routing
from sqlalchemy import Engine

DURATION_BUCKETS_SECONDS = (
    0.0001,
    0.00025,
    0.0005,
    0.001,
    0.0025,
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    30.0,
    60.0,
)
NON_TRIVIAL_SECONDS = 0.005


class _Distribution:
    def __init__(self) -> None:
        self.count = 0
        self.total = 0.0
        self.minimum: float | None = None
        self.maximum: float | None = None
        self.bucket_counts = [0] * len(DURATION_BUCKETS_SECONDS)
        self.over_non_trivial = 0

    def observe(self, value: float) -> None:
        value = max(0.0, value)
        self.count += 1
        self.total += value
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)
        if value > NON_TRIVIAL_SECONDS:
            self.over_non_trivial += 1
        for index, upper_bound in enumerate(DURATION_BUCKETS_SECONDS):
            if value <= upper_bound:
                self.bucket_counts[index] += 1
                break

    def _quantile_upper_bound(self, quantile: float) -> float | None:
        if self.count == 0:
            return None
        target = max(1, math.ceil(self.count * quantile))
        cumulative = 0
        for upper_bound, count in zip(DURATION_BUCKETS_SECONDS, self.bucket_counts):
            cumulative += count
            if cumulative >= target:
                return upper_bound
        return DURATION_BUCKETS_SECONDS[-1]

    def snapshot(self) -> dict[str, Any]:
        cumulative = 0
        buckets = []
        for upper_bound, count in zip(DURATION_BUCKETS_SECONDS, self.bucket_counts):
            cumulative += count
            buckets.append({"le_seconds": upper_bound, "count": cumulative})
        return {
            "count": self.count,
            "sum_seconds": self.total,
            "mean_seconds": self.total / self.count if self.count else None,
            "min_seconds": self.minimum,
            "max_seconds": self.maximum,
            "p50_upper_bound_seconds": self._quantile_upper_bound(0.50),
            "p95_upper_bound_seconds": self._quantile_upper_bound(0.95),
            "p99_upper_bound_seconds": self._quantile_upper_bound(0.99),
            "over_5ms_count": self.over_non_trivial,
            "over_5ms_fraction": (self.over_non_trivial / self.count if self.count else None),
            "buckets": buckets,
        }


def _bounded_integer(value: int, maximum: int) -> str:
    normalized = max(0, int(value))
    return str(normalized) if normalized <= maximum else f"{maximum + 1}_plus"


class BenchmarkWaitRecorder:
    """Collect only bounded aggregate timing and pool-state distributions."""

    def __init__(
        self,
        measurement_marker: Path,
        clock: Callable[[], float],
    ) -> None:
        self.measurement_marker = measurement_marker
        self.clock = clock
        self._lock = Lock()
        self._marker_observed = False
        self._distributions = {
            "pool_acquisition_elapsed": _Distribution(),
            "threadpool_queue": _Distribution(),
            "sync_endpoint_execution": _Distribution(),
        }
        self._counters: Counter[str] = Counter()
        self._pool_checked_out_at_entry: Counter[str] = Counter()
        self._pool_overflow_at_entry: Counter[str] = Counter()

    def recording(self) -> bool:
        if self._marker_observed:
            return True
        if not self.measurement_marker.exists():
            return False
        with self._lock:
            self._marker_observed = True
        return True

    def record_pool_acquisition(
        self,
        elapsed: float,
        *,
        checked_out_at_entry: int,
        overflow_at_entry: int,
        succeeded: bool,
    ) -> None:
        with self._lock:
            self._distributions["pool_acquisition_elapsed"].observe(elapsed)
            self._counters[
                "pool_acquisition_succeeded" if succeeded else "pool_acquisition_error"
            ] += 1
            self._pool_checked_out_at_entry[_bounded_integer(checked_out_at_entry, 15)] += 1
            self._pool_overflow_at_entry[_bounded_integer(overflow_at_entry, 10)] += 1

    def record_threadpool_queue(self, elapsed: float) -> None:
        with self._lock:
            self._distributions["threadpool_queue"].observe(elapsed)
            self._counters["sync_endpoint_started"] += 1

    def record_sync_endpoint_execution(self, elapsed: float, *, succeeded: bool) -> None:
        with self._lock:
            self._distributions["sync_endpoint_execution"].observe(elapsed)
            self._counters["sync_endpoint_completed" if succeeded else "sync_endpoint_error"] += 1

    def record_sync_endpoint_scheduled(self) -> None:
        with self._lock:
            self._counters["sync_endpoint_scheduled"] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": 1,
                "measurement_marker_observed": self._marker_observed,
                "duration_clock": "time.perf_counter (monotonic)",
                "non_trivial_threshold_seconds": NON_TRIVIAL_SECONDS,
                "semantics": {
                    "pool_acquisition_elapsed": (
                        "SQLAlchemy Pool.connect() entry to return/raise; may include queueing, "
                        "new connection opening, pre-ping validation and checkout callbacks"
                    ),
                    "threadpool_queue": (
                        "FastAPI sync endpoint scheduling immediately before run_in_threadpool "
                        "to execution-wrapper start in the AnyIO worker"
                    ),
                    "sync_endpoint_execution": (
                        "FastAPI _run_sync_endpoint wrapper start to return/raise; excludes "
                        "response serialization and dependency execution"
                    ),
                },
                "distributions": {
                    name: distribution.snapshot()
                    for name, distribution in self._distributions.items()
                },
                "counters": dict(sorted(self._counters.items())),
                "pool_checked_out_at_entry": dict(
                    sorted(self._pool_checked_out_at_entry.items(), key=lambda item: item[0])
                ),
                "pool_overflow_at_entry": dict(
                    sorted(self._pool_overflow_at_entry.items(), key=lambda item: item[0])
                ),
            }


class BenchmarkWaitProbe:
    """Install process-local probes and restore the original callables on shutdown."""

    def __init__(self, engine: Engine, recorder: BenchmarkWaitRecorder) -> None:
        self.engine = engine
        self.recorder = recorder
        self.pool = engine.pool
        checkedout = getattr(self.pool, "checkedout", None)
        overflow = getattr(self.pool, "overflow", None)
        if not callable(checkedout) or not callable(overflow):
            raise RuntimeError("wait attribution requires SQLAlchemy QueuePool statistics")
        self._checkedout = checkedout
        self._overflow = overflow
        self._original_pool_connect = self.pool.connect
        self._original_run_in_threadpool = fastapi.routing.run_in_threadpool
        self._measured_pool_connect: Callable[..., Any] | None = None
        self._measured_run_in_threadpool: Callable[..., Any] | None = None

    def install(self) -> None:
        if self._measured_pool_connect is not None:
            raise RuntimeError("wait attribution is already installed")

        def measured_pool_connect() -> Any:
            if not self.recorder.recording():
                return self._original_pool_connect()
            checked_out = int(self._checkedout())
            overflow = max(0, int(self._overflow()))
            started = self.recorder.clock()
            succeeded = False
            try:
                connection = self._original_pool_connect()
                succeeded = True
                return connection
            finally:
                self.recorder.record_pool_acquisition(
                    self.recorder.clock() - started,
                    checked_out_at_entry=checked_out,
                    overflow_at_entry=overflow,
                    succeeded=succeeded,
                )

        original_run_in_threadpool = self._original_run_in_threadpool

        @wraps(original_run_in_threadpool)
        async def measured_run_in_threadpool(
            func: Callable[..., Any], *args: Any, **kwargs: Any
        ) -> Any:
            if func is not fastapi.routing._run_sync_endpoint or not self.recorder.recording():
                return await original_run_in_threadpool(func, *args, **kwargs)

            scheduled = self.recorder.clock()
            self.recorder.record_sync_endpoint_scheduled()

            def measured_endpoint(*worker_args: Any, **worker_kwargs: Any) -> Any:
                started = self.recorder.clock()
                self.recorder.record_threadpool_queue(started - scheduled)
                succeeded = False
                try:
                    result = func(*worker_args, **worker_kwargs)
                    succeeded = True
                    return result
                finally:
                    self.recorder.record_sync_endpoint_execution(
                        self.recorder.clock() - started,
                        succeeded=succeeded,
                    )

            return await original_run_in_threadpool(measured_endpoint, *args, **kwargs)

        self._measured_pool_connect = measured_pool_connect
        self._measured_run_in_threadpool = measured_run_in_threadpool
        self.pool.connect = measured_pool_connect  # type: ignore[method-assign]
        fastapi.routing.run_in_threadpool = measured_run_in_threadpool

    def restore(self) -> None:
        if self._measured_pool_connect is None:
            return
        if self.pool.connect is self._measured_pool_connect:
            self.pool.connect = self._original_pool_connect  # type: ignore[method-assign]
        if fastapi.routing.run_in_threadpool is self._measured_run_in_threadpool:
            fastapi.routing.run_in_threadpool = self._original_run_in_threadpool
        self._measured_pool_connect = None
        self._measured_run_in_threadpool = None


def install_wait_instrumentation(
    engine: Engine,
    recorder: BenchmarkWaitRecorder,
) -> BenchmarkWaitProbe:
    probe = BenchmarkWaitProbe(engine, recorder)
    probe.install()
    return probe

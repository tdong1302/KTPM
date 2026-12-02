"""Uvicorn target that enables wait attribution only for local benchmark runs."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter

from app.main import app
from benchmark.support import write_json
from benchmark.wait_instrumentation import BenchmarkWaitRecorder, install_wait_instrumentation

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = (PROJECT_ROOT / "artifacts" / "benchmarks").resolve()


def _artifact_path(environment_name: str) -> Path:
    raw_path = os.environ.get(environment_name)
    if not raw_path:
        raise RuntimeError(f"missing required benchmark setting {environment_name}")
    path = Path(raw_path).resolve()
    if not path.is_relative_to(ARTIFACT_ROOT):
        raise RuntimeError(f"{environment_name} must stay under artifacts/benchmarks")
    return path


if app.state.settings.environment.strip().lower() != "benchmark":
    raise RuntimeError("wait-instrumented app may run only with ENVIRONMENT=benchmark")

output_path = _artifact_path("EVENTHUB_BENCHMARK_WAIT_OUTPUT")
measurement_marker = _artifact_path("EVENTHUB_BENCHMARK_MEASUREMENT_MARKER_FILE")
recorder = BenchmarkWaitRecorder(measurement_marker, perf_counter)
probe = install_wait_instrumentation(app.state.engine, recorder)
original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def instrumented_lifespan(application):
    try:
        async with original_lifespan(application):
            yield
    finally:
        probe.restore()
        write_json(output_path, recorder.snapshot())


app.router.lifespan_context = instrumented_lifespan

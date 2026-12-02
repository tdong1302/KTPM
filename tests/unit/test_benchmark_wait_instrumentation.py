from __future__ import annotations

import threading
import time
from pathlib import Path

import anyio
import fastapi.routing
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import QueuePool

from app.config import Settings
from app.main import create_app
from benchmark.support import benchmark_wait_environment
from benchmark.wait_instrumentation import BenchmarkWaitRecorder, install_wait_instrumentation


def _active_recorder(tmp_path: Path) -> BenchmarkWaitRecorder:
    marker = tmp_path / "measurement-started.json"
    marker.write_text("{}\n", encoding="utf-8")
    return BenchmarkWaitRecorder(marker, time.perf_counter)


def _queue_pool_engine():
    return create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        connect_args={"check_same_thread": False},
    )


def test_wait_instrumentation_is_absent_from_default_benchmark_environment(
    tmp_path: Path,
) -> None:
    default = benchmark_wait_environment(False)
    assert "EVENTHUB_BENCHMARK_WAIT_OUTPUT" not in default
    assert "EVENTHUB_BENCHMARK_MEASUREMENT_MARKER_FILE" not in default

    enabled = benchmark_wait_environment(
        True,
        wait_output=tmp_path / "wait.json",
        measurement_marker=tmp_path / "marker.json",
    )
    assert enabled["EVENTHUB_BENCHMARK_WAIT_OUTPUT"].endswith("wait.json")
    assert enabled["EVENTHUB_BENCHMARK_MEASUREMENT_MARKER_FILE"].endswith("marker.json")


def test_pool_probe_measures_forced_acquisition_delay_without_threadpool_label(
    tmp_path: Path,
) -> None:
    recorder = _active_recorder(tmp_path)
    engine = _queue_pool_engine()
    probe = install_wait_instrumentation(engine, recorder)
    held = engine.connect()
    acquired = threading.Event()

    def competing_checkout() -> None:
        with engine.connect():
            acquired.set()

    worker = threading.Thread(target=competing_checkout)
    try:
        worker.start()
        time.sleep(0.03)
        assert not acquired.is_set()
        held.close()
        worker.join(timeout=1)
        assert acquired.is_set()

        snapshot = recorder.snapshot()
        pool = snapshot["distributions"]["pool_acquisition_elapsed"]
        assert pool["count"] == 2
        assert pool["max_seconds"] >= 0.02
        assert pool["over_5ms_count"] >= 1
        assert snapshot["pool_checked_out_at_entry"]["1"] >= 1
        assert snapshot["distributions"]["threadpool_queue"]["count"] == 0
    finally:
        held.close()
        worker.join(timeout=1)
        probe.restore()
        engine.dispose()


def test_threadpool_probe_measures_forced_worker_capacity_delay_without_pool_label(
    tmp_path: Path,
) -> None:
    recorder = _active_recorder(tmp_path)
    engine = _queue_pool_engine()
    probe = install_wait_instrumentation(engine, recorder)
    first_started = threading.Event()
    release_first = threading.Event()

    def first_endpoint() -> None:
        first_started.set()
        release_first.wait(timeout=1)

    def second_endpoint() -> None:
        return None

    async def invoke(endpoint) -> None:
        await fastapi.routing.run_in_threadpool(
            fastapi.routing._run_sync_endpoint,
            function=endpoint,
            arguments={},
        )

    async def scenario() -> None:
        limiter = anyio.to_thread.current_default_thread_limiter()
        previous_tokens = limiter.total_tokens
        limiter.total_tokens = 1
        try:
            async with anyio.create_task_group() as task_group:
                task_group.start_soon(invoke, first_endpoint)
                while not first_started.is_set():
                    await anyio.sleep(0.001)
                task_group.start_soon(invoke, second_endpoint)
                await anyio.sleep(0.03)
                release_first.set()
        finally:
            limiter.total_tokens = previous_tokens

    try:
        anyio.run(scenario)
        snapshot = recorder.snapshot()
        queue = snapshot["distributions"]["threadpool_queue"]
        execution = snapshot["distributions"]["sync_endpoint_execution"]
        assert queue["count"] == 2
        assert queue["max_seconds"] >= 0.02
        assert queue["over_5ms_count"] >= 1
        assert execution["count"] == 2
        assert snapshot["counters"]["sync_endpoint_scheduled"] == 2
        assert snapshot["distributions"]["pool_acquisition_elapsed"]["count"] == 0
    finally:
        release_first.set()
        probe.restore()
        engine.dispose()


def test_threadpool_probe_covers_real_eventhub_sync_route(tmp_path: Path) -> None:
    recorder = _active_recorder(tmp_path)
    probe_engine = _queue_pool_engine()
    probe = install_wait_instrumentation(probe_engine, recorder)
    application = create_app(
        Settings(
            database_url="sqlite+pysqlite:///:memory:",
            db_auto_create=True,
            jwt_secret="benchmark-probe-test-secret-at-least-32-characters",
            bcrypt_rounds=4,
        )
    )
    try:
        with TestClient(application) as client:
            response = client.get("/health")
        assert response.status_code == 200
        snapshot = recorder.snapshot()
        assert snapshot["counters"]["sync_endpoint_scheduled"] == 1
        assert snapshot["distributions"]["threadpool_queue"]["count"] == 1
        assert snapshot["distributions"]["sync_endpoint_execution"]["count"] == 1
    finally:
        probe.restore()
        probe_engine.dispose()

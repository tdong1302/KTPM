"""Runner-level checks for the narrow default-policy rate-limit smoke allowance."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# psutil belongs to the optional benchmark extra; these tests never sample resources.
with patch.dict(sys.modules, {"psutil": MagicMock()}):
    from benchmark import run_baseline as runner


@pytest.mark.parametrize(
    ("scenario", "flags", "policy_state", "expected"),
    [
        ("s1", ["--smoke"], "default", True),
        ("s1", ["--smoke", "--wait-instrumentation"], "default", True),
        ("s2", ["--smoke"], "default", False),
        ("s3", ["--smoke"], "default", False),
        ("s4", ["--smoke"], "default", False),
        ("s4", ["--smoke", "--wait-instrumentation"], "default", False),
        ("s1", ["--smoke", "--capacity-mode"], "default", False),
        ("s1", [], "default", False),
        ("s1", ["--smoke"], "disabled", False),
        ("s1", ["--smoke"], "nondefault_policy", False),
        ("s1", ["--smoke"], "nondefault_environment", False),
    ],
)
def test_main_scopes_locust_failure_allowance(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    scenario: str,
    flags: list[str],
    policy_state: str,
    expected: bool,
) -> None:
    """Exercise the actual CLI call site without starting Docker or an API."""
    policy = runner.benchmark_rate_limit_policy("--capacity-mode" in flags)
    if policy_state == "disabled":
        policy["enforcement_enabled"] = False
    elif policy_state == "nondefault_policy":
        policy["policies"]["public_event_search"]["requests"] = 61

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(runner, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runner, "run_checked", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(runner, "wait_for_postgres", lambda: None)
    monkeypatch.setattr(runner, "provenance", lambda *_args: {"rate_limiting": policy})
    monkeypatch.setattr(runner, "run_once", lambda **kwargs: calls.append(kwargs) or {})
    monkeypatch.setattr(runner, "aggregate_scenario", lambda _runs: {})
    monkeypatch.setattr(
        runner, "saturation_conclusion", lambda _steps: {"reached": False, "reason": "none"}
    )
    monkeypatch.setattr(runner, "write_json", lambda *_args: None)
    monkeypatch.setattr(runner, "write_markdown_summary", lambda *_args: None)
    monkeypatch.setattr(runner.subprocess, "run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(sys, "argv", ["run_baseline.py", "--scenario", scenario, *flags])

    if policy_state == "nondefault_environment":
        original_environment = runner.benchmark_environment

        def changed_environment(database_url: str, *, capacity_mode: bool) -> dict[str, str]:
            environment = original_environment(database_url, capacity_mode=capacity_mode)
            environment["RATE_LIMIT_EVENT_SEARCH_REQUESTS"] = "61"
            return environment

        monkeypatch.setattr(runner, "benchmark_environment", changed_environment)

    assert runner.main() == 0
    assert calls
    assert all(call["scenario_name"] == scenario for call in calls)
    assert all(call["allow_rate_limit_smoke"] is expected for call in calls)
    assert all(
        call["wait_instrumentation"] is ("--wait-instrumentation" in flags) for call in calls
    )


@pytest.mark.parametrize(
    ("counts", "requests", "failures"),
    [
        ({"http_2xx_other": 1, "http_429_rate_limited": 2}, 3, 2),
    ],
)
def test_runner_accepts_only_verified_429_smoke_exit(
    tmp_path: Path, counts: dict[str, int], requests: int, failures: int
) -> None:
    status_file = tmp_path / "status.json"
    status_file.write_text(
        json.dumps(
            {
                "status_counts": counts,
                "final_stats": {"aggregate": {"requests": requests, "failures": failures}},
            }
        ),
        encoding="utf-8",
    )
    runner.verify_locust_exit(1, status_file, allow_rate_limit_smoke=True)
    with pytest.raises(RuntimeError, match="Locust exited with code 1"):
        runner.verify_locust_exit(1, status_file, allow_rate_limit_smoke=False)


@pytest.mark.parametrize(
    ("counts", "requests", "failures"),
    [
        ({"http_2xx_other": 1, "http_429_rate_limited": 1, "http_5xx": 1}, 3, 2),
        ({"http_2xx_other": 1, "http_429_rate_limited": 1, "transport_error": 1}, 3, 2),
        ({"http_2xx_other": 1, "http_429_rate_limited": 1}, 3, 1),
        ({"http_2xx_other": 1, "http_429_rate_limited": 1}, 2, 2),
    ],
)
def test_runner_rejects_other_failures_and_inconsistent_totals(
    tmp_path: Path, counts: dict[str, int], requests: int, failures: int
) -> None:
    status_file = tmp_path / "status.json"
    status_file.write_text(
        json.dumps(
            {
                "status_counts": counts,
                "final_stats": {"aggregate": {"requests": requests, "failures": failures}},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="not solely HTTP 429"):
        runner.verify_locust_exit(1, status_file, allow_rate_limit_smoke=True)


def test_runner_rejects_other_nonzero_exit_codes(tmp_path: Path) -> None:
    status_file = tmp_path / "missing.json"
    with pytest.raises(RuntimeError, match="Locust exited with code 2"):
        runner.verify_locust_exit(2, status_file, allow_rate_limit_smoke=True)
    runner.verify_locust_exit(0, status_file, allow_rate_limit_smoke=False)

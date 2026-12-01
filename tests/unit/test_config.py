"""Configuration validation and safe deployment defaults."""

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.fixture(autouse=True)
def isolate_settings_from_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep configuration tests deterministic under developer and CI environments."""
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)


def test_local_environment_allows_documented_development_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.environment == "local"
    assert settings.db_pool_size == 5
    assert settings.event_completion_poll_seconds == 60
    assert settings.event_completion_batch_size == 100
    assert settings.observability_log_format == "json"
    assert settings.rate_limit_max_entries == 10_000
    assert settings.rate_limit_login_requests == 5
    assert settings.rate_limit_login_ip_requests == 20
    assert settings.rate_limit_registration_requests == 3
    assert settings.rate_limit_event_search_requests == 60
    assert settings.rate_limit_booking_create_requests == 6
    assert settings.rate_limit_reservation_create_requests == 6


def test_production_rejects_the_development_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret="unsafe", _env_file=None)


def test_production_accepts_a_private_jwt_secret() -> None:
    settings = Settings(
        environment="production",
        jwt_secret="a-private-production-secret-that-is-long-enough",
        _env_file=None,
    )

    assert settings.environment == "production"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("db_pool_size", 0),
        ("db_max_overflow", -1),
        ("db_pool_timeout", 0),
        ("jwt_expires_minutes", 0),
        ("bcrypt_rounds", 3),
        ("bcrypt_rounds", 32),
        ("event_completion_poll_seconds", 0),
        ("event_completion_poll_seconds", 3601),
        ("event_completion_batch_size", 0),
        ("event_completion_batch_size", 1001),
        ("observability_log_format", "xml"),
        ("rate_limit_max_entries", 99),
        ("rate_limit_login_requests", 0),
        ("rate_limit_login_window_seconds", 0),
        ("rate_limit_login_ip_requests", 0),
        ("rate_limit_login_ip_window_seconds", 0),
        ("rate_limit_registration_requests", 0),
        ("rate_limit_registration_window_seconds", 0),
        ("rate_limit_event_search_requests", 0),
        ("rate_limit_event_search_window_seconds", 0),
        ("rate_limit_booking_create_requests", 0),
        ("rate_limit_booking_create_window_seconds", 0),
        ("rate_limit_reservation_create_requests", 0),
        ("rate_limit_reservation_create_window_seconds", 0),
    ],
)
def test_invalid_operational_limits_are_rejected(field: str, value: int | str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})

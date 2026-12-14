"""Credential policy, capabilities and origin boundaries."""

import pytest
from pydantic import SecretStr


@pytest.mark.parametrize(
    "raw,want", [(" Owner.Name ", "owner.name"), ("a_b", "a_b"), ("a" * 64, "a" * 64)]
)
def test_owner_username_normalizes_only_valid_identifiers(raw, want):
    from app.rules.auth import normalize_owner_username

    assert normalize_owner_username(raw) == want


@pytest.mark.parametrize(
    "raw", ["ab", "a" * 65, "Demo", " demo ", "a b", "naïve", "a\nname"]
)
def test_reserved_or_invalid_owner_username_is_rejected(raw):
    from app.rules.auth import normalize_owner_username

    with pytest.raises(ValueError):
        normalize_owner_username(raw)


@pytest.mark.parametrize("raw", ["a" * 14, "a" * 129])
def test_owner_password_bounds_do_not_silently_truncate(raw):
    from app.rules.auth import validate_owner_password

    with pytest.raises(ValueError):
        validate_owner_password(raw)


def test_owner_password_preserves_spaces_and_unicode():
    from app.rules.auth import validate_owner_password

    raw = " pässword stays exact "
    assert validate_owner_password(raw) == raw


def test_login_password_is_secret_in_model_output():
    from app.auth_models import LoginRequest

    request = LoginRequest(
        username="owner", password=SecretStr("synthetic-super-secret")
    )
    assert "synthetic-super-secret" not in repr(request) + request.model_dump_json()


def test_production_origin_is_required_and_loopback_exception_is_development_only(
    monkeypatch,
):
    from app.auth_config import AuthConfigurationError, load_auth_settings

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    with pytest.raises(AuthConfigurationError):
        load_auth_settings()
    monkeypatch.setenv("APP_ORIGIN", "http://127.0.0.1:8000")
    with pytest.raises(AuthConfigurationError):
        load_auth_settings()
    monkeypatch.setenv("APP_ENV", "development")
    settings = load_auth_settings()
    assert not settings.secure_cookie and settings.origin == "http://127.0.0.1:8000"
    monkeypatch.setenv("APP_ORIGIN", "https://example.test")
    monkeypatch.setenv("APP_ENV", "production")
    assert load_auth_settings().cookie_name == "__Host-onboard_session"


def test_demo_manager_never_has_source_management_capability():
    from uuid import uuid4

    from app.auth_models import SessionAccess
    from app.rules.auth import AuthForbidden, require_owner

    demo = SessionAccess(session_id=1, context_id=uuid4(), workspace_id=2, kind="demo", demo_generation=1)
    with pytest.raises(AuthForbidden):
        require_owner(demo)

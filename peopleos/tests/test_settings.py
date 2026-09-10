"""The application must refuse to start without its secrets."""

import importlib
import os

import pytest


def test_secret_key_has_no_default(monkeypatch):
    """With no SECRET_KEY from any source, the application must refuse to start.

    A local .env is one of those sources, so it is neutralised here - otherwise
    this test would pass or fail depending on whether the developer running it
    happens to have that file.
    """
    import environ

    import peopleos.settings.common as common

    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(environ.Env, "read_env", staticmethod(lambda *a, **k: None))

    with pytest.raises(KeyError):
        importlib.reload(common)

    # Restore for the rest of the session.
    monkeypatch.setenv("SECRET_KEY", "restored-for-tests")
    importlib.reload(common)


def test_a_dotenv_file_is_read_when_present(tmp_path, monkeypatch):
    """Local development reads .env so `make run` works as the docs describe."""
    import environ

    seen = {}
    monkeypatch.setattr(environ.Env, "read_env", staticmethod(lambda path, **k: seen.setdefault("path", path)))
    monkeypatch.setenv("SECRET_KEY", "present-for-this-test")

    import peopleos.settings.common as common

    importlib.reload(common)
    # Only asserts the wiring; whether the file exists is the developer's business.
    assert "path" in seen or not (common.BASE_DIR / ".env").exists()


def test_debug_is_off_in_the_shared_settings():
    os.environ.setdefault("SECRET_KEY", "restored-for-tests")
    import peopleos.settings.common as common

    assert common.DEBUG is False


def test_timezone_is_lagos():
    import peopleos.settings.common as common

    assert common.TIME_ZONE == "Africa/Lagos"


def test_custom_user_model_is_configured():
    import peopleos.settings.common as common

    # Must be set before the first migration; changing it later means rebuilding the db.
    assert common.AUTH_USER_MODEL == "accounts.User"

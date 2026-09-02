"""The application must refuse to start without its secrets."""

import importlib
import os

import pytest


def test_secret_key_has_no_default(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    import peopleos.settings.common as common

    with pytest.raises(KeyError):
        importlib.reload(common)

    # Restore for the rest of the session.
    monkeypatch.setenv("SECRET_KEY", "restored-for-tests")
    importlib.reload(common)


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

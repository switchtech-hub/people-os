"""Root pytest configuration."""

import pytest


@pytest.fixture(autouse=True)
def _reset_current_user():
    """Clear the thread-local current user between tests.

    Without this, a user set by one test leaks into the audit fields of the next.
    """
    from peopleos.lib.middleware import clear_current_user

    clear_current_user()
    yield
    clear_current_user()

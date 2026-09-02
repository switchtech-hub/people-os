"""Fixtures for the lib test suite."""

import pytest

from peopleos.apps.accounts.models import User


@pytest.fixture
def user(db) -> User:
    return User.objects.create_user(email="ada@example.com", password="a-long-test-password", full_name="Ada Test")


@pytest.fixture
def other_user(db) -> User:
    return User.objects.create_user(email="bola@example.com", password="a-long-test-password", full_name="Bola Test")

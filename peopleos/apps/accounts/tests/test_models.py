"""The user model. Email is the identity."""

import pytest

from peopleos.apps.accounts.models import User

pytestmark = pytest.mark.django_db


class TestCreation:
    def test_create_user(self):
        user = User.objects.create_user(email="ada@example.com", password="a-long-test-password", full_name="Ada")

        assert user.is_active is True
        assert user.is_staff is False
        assert user.is_superuser is False
        assert user.check_password("a-long-test-password")

    def test_create_superuser(self):
        user = User.objects.create_superuser(
            email="root@example.com", password="a-long-test-password", full_name="Root"
        )

        assert user.is_staff is True
        assert user.is_superuser is True

    def test_email_is_required(self):
        with pytest.raises(ValueError, match="email address is required"):
            User.objects.create_user(email="", password="x", full_name="Nobody")

    def test_a_superuser_must_have_both_flags(self):
        with pytest.raises(ValueError, match="is_staff and is_superuser"):
            User.objects.create_superuser(email="root@example.com", password="x", full_name="Root", is_staff=False)


class TestEmailIdentity:
    def test_email_is_stored_lowercase(self):
        user = User.objects.create_user(email="Ada@Example.COM", password="x", full_name="Ada")
        assert user.email == "ada@example.com"

    def test_case_cannot_create_a_second_account(self):
        User.objects.create_user(email="ada@example.com", password="x", full_name="Ada")

        from django.db import IntegrityError

        with pytest.raises(IntegrityError):
            User.objects.create_user(email="ADA@EXAMPLE.COM", password="x", full_name="Ada Again")

    def test_str_is_the_email(self):
        user = User.objects.create_user(email="ada@example.com", password="x", full_name="Ada")
        assert str(user) == "ada@example.com"


class TestEntityAccess:
    def test_a_new_user_can_access_no_entities(self):
        # Stage 0 default: fail closed. Stage 1.2 replaces this method and this test.
        user = User.objects.create_user(email="ada@example.com", password="x", full_name="Ada")
        assert user.accessible_entity_ids() == frozenset()

from django.test import RequestFactory

import pytest

from peopleos.apps.accounts.admin import UserAdmin
from peopleos.apps.accounts.models import User

pytestmark = pytest.mark.django_db


def _request(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return request


class TestAdminAccess:
    """Admin bypasses view mixins entirely, so its own gate matters."""

    def test_superuser_sees_the_module(self):
        root = User.objects.create_superuser(email="root@example.com", password="x", full_name="Root")
        admin = UserAdmin(User, None)

        assert admin.has_module_permission(_request(root)) is True

    def test_ordinary_staff_do_not(self):
        staff = User.objects.create_user(email="staff@example.com", password="x", full_name="Staff", is_staff=True)
        admin = UserAdmin(User, None)

        assert admin.has_module_permission(_request(staff)) is False

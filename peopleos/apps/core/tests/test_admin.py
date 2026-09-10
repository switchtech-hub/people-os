"""Admin access.

Admin bypasses every view mixin we wrote, so the only control on it is that it
is superuser-only. That is worth a test.
"""

from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory

import pytest

from peopleos.apps.accounts.factories import SuperUserFactory, UserFactory
from peopleos.apps.core.admin import EntityAdmin
from peopleos.apps.core.models import Entity

pytestmark = pytest.mark.django_db


def _request(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return request


class TestEntityAdminAccess:
    def test_a_superuser_sees_the_module(self):
        admin = EntityAdmin(Entity, AdminSite())
        assert admin.has_module_permission(_request(SuperUserFactory())) is True

    def test_an_ordinary_user_does_not(self):
        admin = EntityAdmin(Entity, AdminSite())
        assert admin.has_module_permission(_request(UserFactory())) is False

    def test_the_entity_code_is_read_only(self):
        """It is immutable on the model; the admin must not offer to edit it."""
        assert "code" in EntityAdmin(Entity, AdminSite()).readonly_fields

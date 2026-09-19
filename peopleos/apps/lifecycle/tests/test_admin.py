"""Admin access for templates."""

from django.contrib import admin as django_admin
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import SuperUserFactory, UserFactory
from peopleos.apps.lifecycle.admin import TaskTemplateAdmin
from peopleos.apps.lifecycle.models import Checklist, ChecklistItem, TaskTemplate

pytestmark = pytest.mark.django_db


def _request(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return request


class TestTemplateAdmin:
    def test_a_superuser_sees_the_module(self):
        assert TaskTemplateAdmin(TaskTemplate, AdminSite()).has_module_permission(_request(SuperUserFactory())) is True

    def test_nobody_else_does(self):
        assert (
            TaskTemplateAdmin(TaskTemplate, AdminSite()).has_module_permission(_request(UserFactory(role=roles.HR)))
            is False
        )

    def test_hr_cannot_reach_the_page_at_all(self, client):
        user = UserFactory(role=roles.HR)
        client.force_login(user)

        response = client.get("/admin/lifecycle/tasktemplate/")

        assert user.is_staff is False
        assert response.status_code == 302


class TestWhatIsDeliberatelyNotRegistered:
    def test_checklists_are_not_editable_in_the_admin(self):
        """They record what was asked of whom. A screen that can edit one is a
        screen that can make a step look as though it was done."""
        assert Checklist not in django_admin.site._registry
        assert ChecklistItem not in django_admin.site._registry

    def test_but_templates_are(self):
        assert TaskTemplate in django_admin.site._registry

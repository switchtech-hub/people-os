"""Admin access for leave configuration.

The admin bypasses every view mixin we wrote, so the only control on it is that
it is superuser-only. Worth a test, and worth testing at the door rather than at
the index - `has_module_permission` decides what is listed, not what can be
reached.
"""

from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import SuperUserFactory, UserFactory
from peopleos.apps.leave.admin import LeaveTypeAdmin, PublicHolidayAdmin
from peopleos.apps.leave.models import LeaveType, PublicHoliday

pytestmark = pytest.mark.django_db


def _request(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return request


class TestWhoMayConfigureLeave:
    @pytest.mark.parametrize("admin_class,model", [(LeaveTypeAdmin, LeaveType), (PublicHolidayAdmin, PublicHoliday)])
    def test_a_superuser_sees_the_module(self, admin_class, model):
        assert admin_class(model, AdminSite()).has_module_permission(_request(SuperUserFactory())) is True

    @pytest.mark.parametrize("admin_class,model", [(LeaveTypeAdmin, LeaveType), (PublicHolidayAdmin, PublicHoliday)])
    def test_nobody_else_does(self, admin_class, model):
        assert admin_class(model, AdminSite()).has_module_permission(_request(UserFactory())) is False

    def test_hr_cannot_reach_the_page_at_all(self, client):
        """The control that matters. HR is not staff, so the admin refuses at
        the door however many model permissions anybody holds."""
        user = UserFactory(role=roles.HR)
        client.force_login(user)

        response = client.get("/admin/leave/publicholiday/")

        assert user.is_staff is False
        assert response.status_code == 302
        assert "/admin/login/" in response["Location"]

    def test_a_superuser_gets_the_holiday_page(self, client):
        """The page that matters most: the moon-dependent dates are corrected
        here, and nowhere else."""
        client.force_login(SuperUserFactory())

        assert client.get("/admin/leave/publicholiday/").status_code == 200

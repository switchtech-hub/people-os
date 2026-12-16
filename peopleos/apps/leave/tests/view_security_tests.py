"""Who may reach the leave screens, and who may decide what.

Two separate questions throughout. Holding `change_leaverequest` says a team lead
may decide requests at all; whether they may decide *this* one is read from the
approvers recorded when it was submitted.
"""

import datetime as dt
from decimal import Decimal

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.leave import workflow
from peopleos.apps.leave.choices import LedgerEntryKind
from peopleos.apps.leave.factories import LeaveTypeFactory
from peopleos.apps.leave.models import LeaveLedgerEntry, LeaveRequest
from peopleos.apps.people.factories import AssignmentFactory, EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

JANUARY = dt.date(2026, 1, 1)
MONDAY = dt.date(2026, 6, 15)
FRIDAY = dt.date(2026, 6, 19)


@pytest.fixture(autouse=True)
def _an_empty_calendar():
    from peopleos.apps.leave.models import PublicHoliday

    PublicHoliday.objects.all().delete()


def _team():
    manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
    person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
    EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
    AssignmentFactory(person=person, reports_to=manager)
    leave_type = LeaveTypeFactory(name="Annual leave")
    LeaveLedgerEntry.objects.create(
        person=person,
        leave_type=leave_type,
        days=Decimal("20.0"),
        kind=LedgerEntryKind.OPENING,
        effective_date=JANUARY,
    )
    return person, manager, leave_type


def _submitted():
    person, manager, leave_type = _team()
    return workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY), person, manager


class TestMyLeaveListView:
    URL = "leave.MyLeaveListView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_employee_sees_their_own(self, client):
        person, _manager, _type = _team()
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_finance_may_see_their_own(self, client):
        person = PersonFactory(user=UserFactory(role=roles.FINANCE))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_somebody_with_a_login_and_no_staff_record_gets_not_found(self, client):
        """A joiner half set up. Told plainly rather than shown an error."""
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        assert client.get(reverse(self.URL)).status_code == 404


class TestLeaveRequestCreateView:
    URL = "leave.LeaveRequestCreateView"

    def test_an_employee_may_ask(self, client):
        person, _manager, _type = _team()
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_finance_may_ask(self, client):
        person = PersonFactory(user=UserFactory(role=roles.FINANCE))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        assert client.get(reverse(self.URL)).status_code == 302


class TestLeaveApprovalListView:
    URL = "leave.LeaveApprovalListView"

    def test_a_team_lead_may_see_the_queue(self, client):
        _request, _person, manager = _submitted()
        client.force_login(manager.user)

        response = client.get(reverse(self.URL))

        assert response.status_code == 200
        assert len(response.context["requests"]) == 1

    def test_an_employee_may_not(self, client):
        person, _manager, _type = _team()
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 403

    def test_hr_sees_it(self, client):
        client.force_login(UserFactory(role=roles.HR))

        assert client.get(reverse(self.URL)).status_code == 200

    def test_a_manager_never_sees_their_own_request_in_their_own_queue(self, client):
        """They hold the permission, so only the exclusion stops them approving
        their own leave from the list they were given to work through."""
        _request, _person, manager = _submitted()
        EmploymentFactory(person=manager, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=manager, reports_to=PersonFactory(user=UserFactory()))
        leave_type = LeaveTypeFactory(name="Annual leave")
        LeaveLedgerEntry.objects.create(
            person=manager,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
        workflow.submit(person=manager, leave_type=leave_type, start=dt.date(2026, 7, 6), end=dt.date(2026, 7, 10))

        client.force_login(manager.user)
        listed = client.get(reverse(self.URL)).context["requests"]

        assert all(item.person_id != manager.pk for item in listed)


class TestDecidingOne:
    def test_the_line_manager_may_approve(self, client):
        request, _person, manager = _submitted()
        client.force_login(manager.user)

        response = client.post(reverse("leave.ApproveLeaveView", kwargs={"pk": request.pk}))

        request.refresh_from_db()
        assert response.status_code == 302
        assert request.status == "APPROVED"

    def test_the_employee_cannot_approve_their_own(self, client):
        """404 rather than 403: they hold no permission to decide at all, so the
        view refuses them before scope is even considered."""
        request, person, _manager = _submitted()
        client.force_login(person.user)

        assert client.post(reverse("leave.ApproveLeaveView", kwargs={"pk": request.pk})).status_code == 403

    def test_a_manager_of_somebody_else_cannot_decide_this_one(self, client):
        """They hold the permission. The approvers recorded at submission are
        what stops them, and a 404 rather than a 403 so the answer says nothing
        about whose request it is."""
        request, _person, _manager = _submitted()
        stranger = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(stranger.user)

        assert client.post(reverse("leave.ApproveLeaveView", kwargs={"pk": request.pk})).status_code == 404

    def test_refusing_needs_a_reason(self, client):
        request, _person, manager = _submitted()
        client.force_login(manager.user)

        response = client.post(reverse("leave.RefuseLeaveView", kwargs={"pk": request.pk}), {"reason": ""})

        request.refresh_from_db()
        assert response.status_code == 200
        assert request.status == "SUBMITTED"

    def test_refusing_with_one_works(self, client):
        request, _person, manager = _submitted()
        client.force_login(manager.user)

        client.post(
            reverse("leave.RefuseLeaveView", kwargs={"pk": request.pk}),
            {"reason": "We need cover that week."},
        )

        request.refresh_from_db()
        assert request.status == "REFUSED"
        assert request.decision_reason == "We need cover that week."

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        request, _person, _manager = _submitted()

        response = client.post(reverse("leave.ApproveLeaveView", kwargs={"pk": request.pk}))

        assert response.status_code == 302


class TestCancellingYourOwn:
    def test_an_employee_may_cancel_their_own(self, client):
        request, person, _manager = _submitted()
        client.force_login(person.user)

        response = client.post(reverse("leave.CancelLeaveView", kwargs={"pk": request.pk}))

        request.refresh_from_db()
        assert response.status_code == 302
        assert request.status == "CANCELLED"

    def test_nobody_may_cancel_somebody_elses(self, client):
        """Not even their manager, through this route. Refusing it is a
        decision; cancelling it is the employee's own act."""
        request, _person, manager = _submitted()
        EmploymentFactory(person=manager, start_date=JANUARY, end_date=None)
        client.force_login(manager.user)

        assert client.post(reverse("leave.CancelLeaveView", kwargs={"pk": request.pk})).status_code == 404

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        request, _person, _manager = _submitted()

        assert client.post(reverse("leave.CancelLeaveView", kwargs={"pk": request.pk})).status_code == 302


class TestAskingThroughTheForm:
    def test_a_good_request_goes_through_and_lands_in_the_queue(self, client):
        person, manager, leave_type = _team()
        client.force_login(person.user)

        response = client.post(
            reverse("leave.LeaveRequestCreateView"),
            {"leave_type": leave_type.pk, "start_date": "2026-06-15", "end_date": "2026-06-19", "note": ""},
        )

        assert response.status_code == 302
        assert LeaveRequest.objects.filter(person=person, status="SUBMITTED").count() == 1

    def test_asking_for_more_than_the_balance_comes_back_as_a_form_error(self, client):
        """Not a 500. Asking for too much is an ordinary thing to do and has to
        read like one."""
        person, _manager, leave_type = _team()
        LeaveLedgerEntry.objects.filter(person=person).update(days=Decimal("2.0"))
        client.force_login(person.user)

        response = client.post(
            reverse("leave.LeaveRequestCreateView"),
            {"leave_type": leave_type.pk, "start_date": "2026-06-15", "end_date": "2026-06-19", "note": ""},
        )

        assert response.status_code == 200
        assert "you have" in response.content.decode()
        assert LeaveRequest.objects.count() == 0

    def test_backwards_dates_are_caught_by_the_form(self, client):
        person, _manager, leave_type = _team()
        client.force_login(person.user)

        response = client.post(
            reverse("leave.LeaveRequestCreateView"),
            {"leave_type": leave_type.pk, "start_date": "2026-06-19", "end_date": "2026-06-15", "note": ""},
        )

        assert response.status_code == 200
        assert "cannot be before" in response.content.decode()

    def test_approving_something_that_no_longer_fits_says_so_rather_than_failing(self, client):
        """Two requests, each affordable alone. The second is approved after the
        first has spent the balance."""
        person, manager, leave_type = _team()
        LeaveLedgerEntry.objects.filter(person=person).update(days=Decimal("6.0"))
        first = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        second = workflow.submit(
            person=person, leave_type=leave_type, start=dt.date(2026, 7, 6), end=dt.date(2026, 7, 10)
        )
        workflow.approve(request=first, decided_by=manager)
        client.force_login(manager.user)

        response = client.post(reverse("leave.ApproveLeaveView", kwargs={"pk": second.pk}), follow=True)

        second.refresh_from_db()
        assert second.status == "SUBMITTED"
        assert "no longer enough" in response.content.decode()

    def test_cancelling_something_already_cancelled_says_so(self, client):
        request, person, _manager = _submitted()
        workflow.cancel(request=request, cancelled_by=person, on=dt.date(2026, 6, 1))
        client.force_login(person.user)

        response = client.post(reverse("leave.CancelLeaveView", kwargs={"pk": request.pk}), follow=True)

        assert "cannot become" in response.content.decode()

    def test_somebody_with_no_current_employment_is_offered_every_type(self, client):
        """A joiner recorded before their employment is started. The form does
        not know which contract type to narrow by, so it narrows by nothing
        rather than silently offering an empty list."""
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        LeaveTypeFactory(name="Annual leave")
        client.force_login(person.user)

        response = client.get(reverse("leave.LeaveRequestCreateView"))

        assert response.status_code == 200
        assert response.context["form"].fields["leave_type"].queryset.count() == 1

    def test_refusing_something_already_decided_comes_back_as_a_form_error(self, client):
        """Two managers with the page open at once. The second one to press it
        gets told, rather than a 500."""
        request, _person, manager = _submitted()
        workflow.approve(request=request, decided_by=manager)
        client.force_login(manager.user)

        response = client.post(reverse("leave.RefuseLeaveView", kwargs={"pk": request.pk}), {"reason": "Too late."})

        assert response.status_code == 200
        assert "cannot become" in response.content.decode()


class TestMyBalanceView:
    URL = "leave.MyBalanceView"

    def test_an_employee_sees_their_own(self, client):
        person, _manager, _type = _team()
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_finance_may_see_their_own(self, client):
        person = PersonFactory(user=UserFactory(role=roles.FINANCE))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        assert client.get(reverse(self.URL)).status_code == 302


class TestTeamBalancesView:
    URL = "leave.TeamBalancesView"

    def test_a_team_lead_may_see_it(self, client):
        _person, manager, _type = _team()
        client.force_login(manager.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_an_employee_may_not(self, client):
        """Balances of people other than yourself are a manager's business."""
        person, _manager, _type = _team()
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 403

    def test_finance_is_refused(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(reverse(self.URL)).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        assert client.get(reverse(self.URL)).status_code == 302


class TestTeamCalendarView:
    URL = "leave.TeamCalendarView"

    def test_an_employee_may_see_it(self, client):
        person, _manager, _type = _team()
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_a_team_lead_may_see_it(self, client):
        _person, manager, _type = _team()
        client.force_login(manager.user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_finance_may_see_it(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(reverse(self.URL)).status_code == 200

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]


class TestFinanceAndEdSeeOnlyThemselves:
    """These roles now hold leave permissions, but scope still narrows them to
    their own record. Widening that scope would hand them everybody's leave
    history with no other test failing."""

    @pytest.mark.parametrize("role", [roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_leave_list_shows_only_their_own(self, client, role):
        person = PersonFactory(user=UserFactory(role=role))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=person, reports_to=PersonFactory(user=UserFactory()))
        leave_type = LeaveTypeFactory(name="Annual leave")
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
        from peopleos.apps.leave import workflow

        workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        other_person, _other_manager, other_type = _team()
        workflow.submit(person=other_person, leave_type=other_type, start=MONDAY, end=FRIDAY)
        client.force_login(person.user)
        response = client.get(reverse("leave.MyLeaveListView"))

        assert response.status_code == 200
        assert LeaveRequest.objects.count() == 2
        for req in response.context["object_list"]:
            assert req.person_id == person.pk


class TestHalfDaysThroughTheForm:
    def test_a_type_that_forbids_them_says_so_on_the_field(self, client):
        person, _manager, _type = _team()
        strict = LeaveTypeFactory(name="Study leave", allows_half_days=False)
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=strict,
            days=Decimal("10.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
        client.force_login(person.user)

        response = client.post(
            reverse("leave.LeaveRequestCreateView"),
            {
                "leave_type": strict.pk,
                "start_date": "2026-06-17",
                "end_date": "2026-06-17",
                "half_day_start": "MORNING",
                "note": "",
            },
        )

        assert response.status_code == 200
        assert "cannot be taken in half days" in response.content.decode()

    def test_a_single_day_marked_as_two_halves_is_refused(self, client):
        """Half a morning and half an afternoon of the same day is a whole day,
        and accepting it would cost nothing - which is not what anybody meant."""
        person, _manager, leave_type = _team()
        client.force_login(person.user)

        response = client.post(
            reverse("leave.LeaveRequestCreateView"),
            {
                "leave_type": leave_type.pk,
                "start_date": "2026-06-17",
                "end_date": "2026-06-17",
                "half_day_start": "MORNING",
                "half_day_end": "AFTERNOON",
                "note": "",
            },
        )

        assert response.status_code == 200
        assert "leave this empty" in response.content.decode()

    def test_a_morning_off_goes_through_and_costs_half(self, client):
        person, _manager, leave_type = _team()
        client.force_login(person.user)

        client.post(
            reverse("leave.LeaveRequestCreateView"),
            {
                "leave_type": leave_type.pk,
                "start_date": "2026-06-17",
                "end_date": "2026-06-17",
                "half_day_start": "MORNING",
                "note": "",
            },
        )

        assert LeaveRequest.objects.get(person=person).days == Decimal("0.5")


class TestDelegationListView:
    URL = "leave.DelegationListView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_hr_may_see_it(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        assert client.get(reverse(self.URL)).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_may(self, client, role):
        client.force_login(UserFactory(role=role))

        assert client.get(reverse(self.URL)).status_code == 403


class TestDelegationCreateView:
    URL = "leave.DelegationCreateView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_hr_may_open_the_form(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        assert client.get(reverse(self.URL)).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_may(self, client, role):
        client.force_login(UserFactory(role=role))

        assert client.get(reverse(self.URL)).status_code == 403

    def test_hr_may_create_a_delegation(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        approver = PersonFactory()
        delegate = PersonFactory()

        response = client.post(
            reverse(self.URL),
            {
                "approver": approver.pk,
                "delegate": delegate.pk,
                "start_date": "2026-07-01",
                "end_date": "2026-07-15",
                "reason": "On leave",
            },
        )

        from peopleos.apps.leave.models import ApprovalDelegation

        assert response.status_code == 302
        assert ApprovalDelegation.objects.filter(approver=approver, delegate=delegate).exists()

    def test_same_person_as_approver_and_delegate_is_rejected(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        person = PersonFactory()

        response = client.post(
            reverse(self.URL),
            {
                "approver": person.pk,
                "delegate": person.pk,
                "start_date": "2026-07-01",
                "end_date": "2026-07-15",
                "reason": "On leave",
            },
        )

        assert response.status_code == 200
        assert b"different person" in response.content

    def test_end_before_start_is_rejected(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        response = client.post(
            reverse(self.URL),
            {
                "approver": PersonFactory().pk,
                "delegate": PersonFactory().pk,
                "start_date": "2026-07-15",
                "end_date": "2026-07-01",
                "reason": "On leave",
            },
        )

        assert response.status_code == 200
        assert b"cannot be before" in response.content


class TestDelegationQueryCount:
    def test_the_query_count_does_not_grow_with_the_number_of_delegations(self, client):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from peopleos.apps.leave.models import ApprovalDelegation

        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        for _ in range(5):
            ApprovalDelegation.objects.create(
                approver=PersonFactory(),
                delegate=PersonFactory(),
                start_date=dt.date(2026, 7, 1),
                end_date=dt.date(2026, 7, 15),
            )

        with CaptureQueriesContext(connection) as ctx:
            response = client.get(reverse("leave.DelegationListView"))

        assert response.status_code == 200
        baseline = len(ctx)

        for _ in range(5):
            ApprovalDelegation.objects.create(
                approver=PersonFactory(),
                delegate=PersonFactory(),
                start_date=dt.date(2026, 8, 1),
                end_date=dt.date(2026, 8, 15),
            )

        with CaptureQueriesContext(connection) as ctx2:
            client.get(reverse("leave.DelegationListView"))

        assert len(ctx2) == baseline

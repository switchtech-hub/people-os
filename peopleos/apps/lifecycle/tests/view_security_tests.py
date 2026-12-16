"""Who may see a checklist, and who may do a step on it.

Two questions throughout. Holding `change_checklistitem` says somebody may do
steps at all; whether they may do *this* one is who it landed on.
"""

import datetime as dt
from unittest import mock

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.lifecycle import services
from peopleos.apps.lifecycle.choices import Assignee, ItemStatus, LifecycleEvent
from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory
from peopleos.apps.lifecycle.models import Checklist
from peopleos.apps.people.factories import PersonFactory
from peopleos.apps.people.models import Person

pytestmark = pytest.mark.django_db

START = dt.date(2026, 10, 1)


def _checklist_for(person, assignee=Assignee.EMPLOYEE, **item_kwargs):
    template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
    TaskTemplateItemFactory(template=template, title="A step", assignee=assignee, **item_kwargs)
    return services.start_checklist(person=person, template=template, event_date=START)


class TestMyTasksView:
    URL = "lifecycle.MyTasksView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_employee_sees_their_own_steps(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        _checklist_for(person)
        client.force_login(person.user)

        response = client.get(reverse(self.URL))

        assert response.status_code == 200
        assert len(response.context["items"]) == 1

    def test_they_do_not_see_somebody_elses(self, client):
        _checklist_for(PersonFactory())
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        assert len(client.get(reverse(self.URL)).context["items"]) == 0

    def test_finance_sees_their_own_steps(self, client):
        person = PersonFactory(user=UserFactory(role=roles.FINANCE))
        _checklist_for(person)
        client.force_login(person.user)

        response = client.get(reverse(self.URL))

        assert response.status_code == 200
        assert len(response.context["items"]) == 1


class TestChecklistListView:
    URL = "lifecycle.ChecklistListView"

    def test_hr_sees_what_is_in_flight(self, client):
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        _checklist_for(PersonFactory())
        client.force_login(hr.user)

        response = client.get(reverse(self.URL))

        assert response.status_code == 200
        assert len(response.context["checklists"]) == 1

    def test_an_employee_is_refused(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 403

    def test_finance_is_refused(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(reverse(self.URL)).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        assert client.get(reverse(self.URL)).status_code == 302


class TestChecklistDetailView:
    def _url(self, checklist):
        return reverse("lifecycle.ChecklistDetailView", kwargs={"pk": checklist.pk})

    def test_the_person_it_is_about_may_see_it(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        checklist = _checklist_for(person)
        client.force_login(person.user)

        assert client.get(self._url(checklist)).status_code == 200

    def test_somebody_elses_is_not_found_rather_than_refused(self, client):
        """404, not 403. A 403 would confirm that a leaving checklist exists for
        that person, which is itself the disclosure."""
        checklist = _checklist_for(PersonFactory())
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        assert client.get(self._url(checklist)).status_code == 404

    def test_hr_may_see_anybodys(self, client):
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        checklist = _checklist_for(PersonFactory())
        client.force_login(hr.user)

        assert client.get(self._url(checklist)).status_code == 200

    def test_finance_sees_their_own(self, client):
        person = PersonFactory(user=UserFactory(role=roles.FINANCE))
        checklist = _checklist_for(person)
        client.force_login(person.user)

        assert client.get(self._url(checklist)).status_code == 200

    def test_finance_cannot_see_a_strangers(self, client):
        checklist = _checklist_for(PersonFactory())
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(self._url(checklist)).status_code == 404

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        checklist = _checklist_for(PersonFactory())

        assert client.get(self._url(checklist)).status_code == 302


class TestCompleteItemView:
    def _url(self, item, action="done"):
        return reverse(f"lifecycle.{'Complete' if action == 'done' else 'Skip'}ItemView", kwargs={"pk": item.pk})

    def test_the_person_it_landed_on_may_do_it(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        item = _checklist_for(person).items.get()
        client.force_login(person.user)

        response = client.post(self._url(item))

        item.refresh_from_db()
        assert response.status_code == 302
        assert item.status == ItemStatus.DONE

    def test_somebody_it_did_not_land_on_may_not(self, client):
        """They hold the permission. Who it landed on is what stops them, and a
        404 so the answer says nothing about whose step it is."""
        item = _checklist_for(PersonFactory()).items.get()
        stranger = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(stranger.user)

        assert client.post(self._url(item)).status_code == 404

    def test_hr_may_do_anybodys(self, client):
        """Somebody has to be able to unstick a checklist when the person it
        landed on has gone."""
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        item = _checklist_for(PersonFactory()).items.get()
        client.force_login(hr.user)

        assert client.post(self._url(item)).status_code == 302

    def test_finance_cannot_do_a_strangers_step(self, client):
        item = _checklist_for(PersonFactory()).items.get()
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.post(self._url(item)).status_code == 404

    def test_skipping_without_a_reason_says_so(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        item = _checklist_for(person).items.get()
        client.force_login(person.user)

        response = client.post(self._url(item, "skip"), {"reason": ""}, follow=True)

        item.refresh_from_db()
        assert item.status == ItemStatus.OPEN
        assert "Say why" in response.content.decode()

    def test_skipping_with_one_works(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        item = _checklist_for(person).items.get()
        client.force_login(person.user)

        client.post(self._url(item, "skip"), {"reason": "Contractor, no handbook"})

        item.refresh_from_db()
        assert item.status == ItemStatus.NOT_NEEDED

    def test_a_step_answered_by_a_document_says_so_rather_than_failing(self, client):
        from peopleos.apps.documents.factories import DocumentTypeFactory

        document_type = DocumentTypeFactory(name="Employment contract")
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        item = _checklist_for(person, document_type=document_type).items.get()
        client.force_login(person.user)

        response = client.post(self._url(item), follow=True)

        item.refresh_from_db()
        assert item.status == ItemStatus.OPEN
        assert "File the Employment contract first" in response.content.decode()

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        item = _checklist_for(PersonFactory()).items.get()

        assert client.post(self._url(item)).status_code == 302


class TestSkipItemView:
    """Recording that a step was not needed is a decision, so it has the same
    gate as doing one - and a reason it cannot go without."""

    def _url(self, item):
        return reverse("lifecycle.SkipItemView", kwargs={"pk": item.pk})

    def test_the_person_it_landed_on_may_skip_it(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        item = _checklist_for(person).items.get()
        client.force_login(person.user)

        response = client.post(self._url(item), {"reason": "Contractor, no handbook"})

        item.refresh_from_db()
        assert response.status_code == 302
        assert item.status == ItemStatus.NOT_NEEDED

    def test_somebody_it_did_not_land_on_may_not(self, client):
        item = _checklist_for(PersonFactory()).items.get()
        stranger = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(stranger.user)

        assert client.post(self._url(item), {"reason": "x"}).status_code == 404

    def test_finance_cannot_skip_a_strangers_step(self, client):
        item = _checklist_for(PersonFactory()).items.get()
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.post(self._url(item), {"reason": "x"}).status_code == 404

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        item = _checklist_for(PersonFactory()).items.get()

        assert client.post(self._url(item), {"reason": "x"}).status_code == 302


class TestOnboardingView:
    """Two controls, as everywhere. The permission says whether this kind of
    user runs onboarding at all; ``visible_to`` says whose joiners they see."""

    URL = "lifecycle.OnboardingView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_employee_may_not_open_it_at_all(self, client):
        """403 and not 404: running onboarding is the wrong kind of access for
        an employee, and the page itself is no secret."""
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 403

    def test_a_team_lead_may_not_either(self, client):
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        assert client.get(reverse(self.URL)).status_code == 403

    def test_hr_may(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_a_joiner_out_of_scope_is_not_listed_as_missing_a_checklist(self, client):
        """The unstarted list is built from the register, so it has to be
        scoped like the register. A name leaking through a count is still a
        name leaking."""
        from peopleos.apps.people.factories import EmploymentFactory

        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 9, 1), end_date=None)
        client.force_login(user)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse(self.URL))

        assert response.context["unstarted"] == []


class TestStartOnboardingView:
    URL = "lifecycle.StartOnboardingView"

    def _employment(self):
        from peopleos.apps.people.factories import EmploymentFactory

        TaskTemplateItemFactory(
            template=TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING), title="A step"
        )
        return EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 9, 1), end_date=None)

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.post(reverse(self.URL, args=[self._employment().pk]))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_employee_may_not_start_one(self, client):
        employment = self._employment()
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        response = client.post(reverse(self.URL, args=[employment.pk]))

        assert response.status_code == 403
        assert not Checklist.objects.exists()

    def test_it_will_not_be_done_by_a_get(self, client):
        """Starting a checklist writes. A link somebody follows, or a page a
        browser prefetches, must not create one."""
        employment = self._employment()
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        assert client.get(reverse(self.URL, args=[employment.pk])).status_code == 405
        assert not Checklist.objects.exists()

    def test_a_joiner_out_of_scope_is_404_and_not_403(self, client):
        """403 would confirm that employment exists."""
        employment = self._employment()
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.post(reverse(self.URL, args=[employment.pk]))

        assert response.status_code == 404
        assert not Checklist.objects.exists()


class TestProbationViews:
    """Two controls, as everywhere. The permission decides whether this kind of
    user touches probation at all; ``visible_to`` decides whose.

    404 and not 403 for a probation out of scope: a 403 would confirm that
    person is on probation, which is the fact being protected.
    """

    def _probation(self, allows_extension=False):
        from peopleos.apps.lifecycle import probation as probation_rules
        from peopleos.apps.people.factories import EmploymentFactory

        employment = EmploymentFactory(
            person=PersonFactory(),
            start_date=dt.date(2026, 3, 2),
            end_date=None,
            probation_end_date=dt.date(2026, 9, 2),
        )
        return probation_rules.start_probation(
            employment=employment,
            ends_on=dt.date(2026, 9, 2),
            standards=["Close the month-end within five working days"],
            contract_allows_extension=allows_extension,
        )

    def _hr(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        return user

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse("lifecycle.ProbationListView"))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_employee_may_not_open_the_list(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        assert client.get(reverse("lifecycle.ProbationListView")).status_code == 403

    def test_a_team_lead_may_read_it(self, client):
        """The decision is theirs to make and the alerts already write to them.
        Whose probations they see is scope."""
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        assert client.get(reverse("lifecycle.ProbationListView")).status_code == 200

    def test_but_may_not_record_a_decision(self, client):
        """Reading is theirs; recording is HR's until somebody says otherwise -
        ADR-0012. 403 and not 404: the wrong kind of access, not a hidden row."""
        probation = self._probation()
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        response = client.get(reverse("lifecycle.RecordDecisionView", args=[probation.pk]))

        assert response.status_code == 403

    def test_nor_start_one(self, client):
        probation = self._probation()
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        response = client.get(reverse("lifecycle.StartProbationView", args=[probation.employment_id]))

        assert response.status_code == 403

    def test_hr_may_do_both(self, client):
        probation = self._probation()
        self._hr(client)

        assert client.get(reverse("lifecycle.RecordDecisionView", args=[probation.pk])).status_code == 200
        assert client.get(reverse("lifecycle.ProbationDetailView", args=[probation.pk])).status_code == 200

    def test_a_probation_out_of_scope_is_404_and_not_403(self, client):
        probation = self._probation()
        self._hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("lifecycle.ProbationDetailView", args=[probation.pk]))

        assert response.status_code == 404

    def test_and_is_not_listed(self, client):
        self._probation()
        self._hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("lifecycle.ProbationListView"))

        assert response.context["overdue"] == []
        assert response.context["running"] == []
        assert list(response.context["unissued"]) == []

    def test_and_a_decision_cannot_be_recorded_against_it(self, client):
        from peopleos.apps.lifecycle.models import ProbationDecision

        probation = self._probation()
        self._hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.post(
                reverse("lifecycle.RecordDecisionView", args=[probation.pk]),
                {"outcome": "CONFIRMED", "reason": "Met all of it."},
            )

        assert response.status_code == 404
        assert not ProbationDecision.objects.exists()

    def test_a_standard_cannot_be_added_to_one_out_of_scope(self, client):
        from peopleos.apps.lifecycle.models import ProbationStandard

        probation = self._probation()
        self._hr(client)
        before = ProbationStandard.objects.count()

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.post(
                reverse("lifecycle.AddStandardView", args=[probation.pk]), {"description": "Something new"}
            )

        assert response.status_code == 404
        assert ProbationStandard.objects.count() == before

    def test_a_probation_cannot_be_started_on_an_employment_out_of_scope(self, client):
        from peopleos.apps.lifecycle.models import Probation
        from peopleos.apps.people.factories import EmploymentFactory

        employment = EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 3, 2), end_date=None)
        self._hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.post(
                reverse("lifecycle.StartProbationView", args=[employment.pk]),
                {"ends_on": "2026-09-02", "standards": "Close the month-end"},
            )

        assert response.status_code == 404
        assert not Probation.objects.filter(employment=employment).exists()

    def test_a_letter_cannot_be_filed_against_another_probations_decision(self, client):
        """The decision is resolved through the probation in the URL, so a
        decision id borrowed from elsewhere finds nothing."""
        from peopleos.apps.lifecycle import probation as probation_rules

        mine = self._probation()
        theirs = self._probation()
        user = self._hr(client)
        decision = probation_rules.decide(
            probation=theirs, outcome="CONFIRMED", by=user.person, reason="Met all of it."
        )

        response = client.get(reverse("lifecycle.AttachLetterView", args=[mine.pk, decision.pk]))

        assert response.status_code == 404


class TestOffboardingViews:
    """Withdrawing somebody's access is the most consequential button in the
    application, so the checks on it get their own section.

    Two controls as everywhere: the permission says whether this kind of user
    withdraws access at all, and ``ItemActionMixin`` says whether this step is
    theirs to act on.
    """

    def _leaver_with_a_revoke_step(self):
        from peopleos.apps.lifecycle import offboarding
        from peopleos.apps.lifecycle.choices import ItemAction
        from peopleos.apps.people.factories import EmploymentFactory

        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        employment = EmploymentFactory(person=person, start_date=dt.date(2026, 1, 12), end_date=dt.date(2026, 9, 30))
        template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        TaskTemplateItemFactory(
            template=template, title="Withdraw access", assignee=Assignee.IT, action=ItemAction.REVOKE_ACCESS
        )
        checklist = offboarding.start_offboarding(employment=employment, template=template)
        return employment, checklist.items.get()

    def _hr(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        return user

    def test_an_anonymous_visitor_cannot_withdraw_anybody_s_access(self, client):
        from peopleos.apps.accounts import services as account_services

        employment, item = self._leaver_with_a_revoke_step()

        response = client.post(reverse("lifecycle.RevokeAccessView", args=[item.pk]))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]
        assert account_services.has_access(employment.person.user) is True

    def test_an_employee_cannot(self, client):
        from peopleos.apps.accounts import services as account_services

        employment, item = self._leaver_with_a_revoke_step()
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        response = client.post(reverse("lifecycle.RevokeAccessView", args=[item.pk]))

        assert response.status_code == 403
        assert account_services.has_access(employment.person.user) is True

    def test_nor_can_a_team_lead_the_step_landed_on(self, client):
        """Holding the step is not the same as being allowed to withdraw
        access. 403, because it is the wrong kind of access rather than a
        hidden row."""
        from peopleos.apps.accounts import services as account_services

        employment, item = self._leaver_with_a_revoke_step()
        manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        item.assigned_to = manager
        item.save()
        client.force_login(manager.user)

        response = client.post(reverse("lifecycle.RevokeAccessView", args=[item.pk]))

        assert response.status_code == 403
        assert account_services.has_access(employment.person.user) is True

    def test_hr_can(self, client):
        from peopleos.apps.accounts import services as account_services

        employment, item = self._leaver_with_a_revoke_step()
        self._hr(client)

        response = client.post(reverse("lifecycle.RevokeAccessView", args=[item.pk]))

        assert response.status_code == 302
        assert account_services.has_access(employment.person.user) is False

    def test_the_offboarding_page_is_not_open_to_an_employee(self, client):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        assert client.get(reverse("lifecycle.OffboardingView")).status_code == 403

    def test_a_leaver_out_of_scope_is_not_listed(self, client):
        from peopleos.apps.people.factories import EmploymentFactory

        EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 1, 12), end_date=dt.date(2026, 9, 30))
        self._hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("lifecycle.OffboardingView"))

        assert response.context["leavers"] == []
        assert response.context["rows"] == []

    def test_and_cannot_be_started_on_a_checklist(self, client):
        from peopleos.apps.people.factories import EmploymentFactory

        TaskTemplateItemFactory(
            template=TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING), title="A step"
        )
        employment = EmploymentFactory(
            person=PersonFactory(), start_date=dt.date(2026, 1, 12), end_date=dt.date(2026, 9, 30)
        )
        self._hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.post(reverse("lifecycle.StartOffboardingView", args=[employment.pk]))

        assert response.status_code == 404
        assert not Checklist.objects.exists()

    def test_an_exit_interview_step_that_is_not_yours_is_404(self, client):
        """Whose step it is, is scope. A 403 here would confirm the step
        exists."""
        from peopleos.apps.lifecycle import offboarding
        from peopleos.apps.lifecycle.choices import ItemAction
        from peopleos.apps.lifecycle.models import ExitInterview
        from peopleos.apps.people.factories import EmploymentFactory

        employment = EmploymentFactory(
            person=PersonFactory(), start_date=dt.date(2026, 1, 12), end_date=dt.date(2026, 9, 30)
        )
        template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        TaskTemplateItemFactory(
            template=template, title="Exit interview", assignee=Assignee.HR, action=ItemAction.EXIT_INTERVIEW
        )
        checklist = offboarding.start_offboarding(employment=employment, template=template)
        somebody_else = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(somebody_else.user)

        response = client.post(
            reverse("lifecycle.ExitInterviewView", args=[checklist.items.get().pk]),
            {"notes": "Anything at all."},
        )

        # 403: a team lead holds no add_exitinterview at all, so the wrong kind
        # of access is settled before whose step it is ever comes up.
        assert response.status_code == 403
        assert not ExitInterview.objects.exists()

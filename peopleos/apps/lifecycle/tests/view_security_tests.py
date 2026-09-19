"""Who may see a checklist, and who may do a step on it.

Two questions throughout. Holding `change_checklistitem` says somebody may do
steps at all; whether they may do *this* one is who it landed on.
"""

import datetime as dt

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.lifecycle import services
from peopleos.apps.lifecycle.choices import Assignee, ItemStatus, LifecycleEvent
from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory
from peopleos.apps.people.factories import PersonFactory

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

    def test_finance_is_refused(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(reverse(self.URL)).status_code == 403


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

    def test_finance_is_refused(self, client):
        checklist = _checklist_for(PersonFactory())
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(self._url(checklist)).status_code == 403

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

    def test_finance_is_refused(self, client):
        item = _checklist_for(PersonFactory()).items.get()
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.post(self._url(item)).status_code == 403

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

    def test_finance_is_refused(self, client):
        item = _checklist_for(PersonFactory()).items.get()
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.post(self._url(item), {"reason": "x"}).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        item = _checklist_for(PersonFactory()).items.get()

        assert client.post(self._url(item), {"reason": "x"}).status_code == 302

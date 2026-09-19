"""Taking somebody on, and the checklist that follows them.

The thing being pinned here is not that a checklist gets made. It is that the
two steps a joining checklist exists for - the signed contract and the login -
close because the contract and the account are actually there, and not because
somebody ticked them.

All dates are real 2026 dates written down.
"""

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.lifecycle import services
from peopleos.apps.lifecycle.choices import Assignee, ItemAction, ItemStatus, LifecycleEvent
from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory
from peopleos.apps.lifecycle.models import Checklist
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.apps.people.models import Employment

pytestmark = pytest.mark.django_db

START = dt.date(2026, 10, 1)


def _joining_template(**item_kwargs):
    template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
    TaskTemplateItemFactory(
        template=template, position=1, title="Send the contract", assignee=Assignee.HR, due_after_days=-7, **item_kwargs
    )
    return template


def _hr_client(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


class TestStartingAnEmploymentOffersAChecklist:
    def test_taking_somebody_on_starts_the_checklist_chosen_on_the_form(self, client):
        _hr_client(client)
        template = _joining_template()
        person = PersonFactory()
        employer = EntityFactory(is_legal_employer=True)

        response = client.post(
            reverse("people.StartEmploymentView", args=[person.pk]),
            {
                "employer": str(employer.pk),
                "contract_type": ContractType.FULL_TIME,
                "start_date": "2026-10-01",
                "notice_period_days": "30",
                "joining_template": str(template.pk),
            },
        )

        assert response.status_code == 302
        checklist = Checklist.objects.get(person=person)
        assert checklist.event == LifecycleEvent.JOINING
        assert [i.title for i in checklist.items.all()] == ["Send the contract"]

    def test_the_due_dates_hang_off_the_start_date_not_off_today(self, client):
        """A hire written down a week late has a step that was already due when
        it was recorded, rather than a week of grace nobody granted."""
        _hr_client(client)
        template = _joining_template()
        person = PersonFactory()
        employer = EntityFactory(is_legal_employer=True)

        client.post(
            reverse("people.StartEmploymentView", args=[person.pk]),
            {
                "employer": str(employer.pk),
                "contract_type": ContractType.FULL_TIME,
                "start_date": "2026-10-01",
                "notice_period_days": "0",
                "joining_template": str(template.pk),
            },
        )

        assert Checklist.objects.get(person=person).items.get().due_on == dt.date(2026, 9, 24)

    def test_it_is_an_offer_and_declining_it_still_records_the_employment(self, client):
        """Not every employment is somebody joining. A rehire and a contract
        renewal both start one, and neither has a first day to run steps
        against."""
        _hr_client(client)
        _joining_template()
        person = PersonFactory()
        employer = EntityFactory(is_legal_employer=True)

        client.post(
            reverse("people.StartEmploymentView", args=[person.pk]),
            {
                "employer": str(employer.pk),
                "contract_type": ContractType.FULL_TIME,
                "start_date": "2026-10-01",
                "notice_period_days": "0",
                "joining_template": "",
            },
        )

        assert Employment.objects.filter(person=person).exists()
        assert not Checklist.objects.filter(person=person).exists()

    def test_the_offer_is_not_shown_at_all_when_no_template_is_in_use(self, client):
        """Rather than shown as an empty dropdown that looks like a missing
        setting."""
        _hr_client(client)
        TaskTemplateFactory(name="Retired joining", event=LifecycleEvent.JOINING, is_active=False)
        person = PersonFactory()

        response = client.get(reverse("people.StartEmploymentView", args=[person.pk]))

        assert "joining_template" not in response.context["form"].fields

    def test_a_leaving_template_is_never_offered_as_a_joining_one(self, client):
        _hr_client(client)
        leaving = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        joining = _joining_template()
        person = PersonFactory()

        response = client.get(reverse("people.StartEmploymentView", args=[person.pk]))

        offered = list(response.context["form"].fields["joining_template"].queryset)
        assert joining in offered
        assert leaving not in offered

    def test_a_refused_employment_leaves_no_checklist_behind(self, client):
        """One transaction. A checklist for an employment that never saved is a
        joiner the onboarding page would chase and the register has never heard
        of."""
        _hr_client(client)
        template = _joining_template()
        person = PersonFactory()
        EmploymentFactory(person=person, end_date=None)
        employer = EntityFactory(is_legal_employer=True)

        response = client.post(
            reverse("people.StartEmploymentView", args=[person.pk]),
            {
                "employer": str(employer.pk),
                "contract_type": ContractType.FULL_TIME,
                "start_date": "2026-10-01",
                "notice_period_days": "0",
                "joining_template": str(template.pk),
            },
        )

        assert response.status_code == 200
        assert not Checklist.objects.filter(person=person).exists()

    def test_the_importer_does_not_start_checklists(self):
        """Twenty-six joining checklists for people who started three years ago
        would be worse than none: the page that shows who needs chasing would
        open on a backlog nobody owes."""
        _joining_template()
        person = PersonFactory()

        from peopleos.apps.people import services as people_services

        people_services.start_employment(
            person=person,
            employer=EntityFactory(is_legal_employer=True),
            contract_type=ContractType.FULL_TIME,
            start_date=dt.date(2023, 1, 9),
            annual_gross=Decimal("5000000"),
        )

        assert not Checklist.objects.filter(person=person).exists()


class TestAStepIsAnsweredByTheThingNotByATick:
    def test_the_contract_step_will_not_close_until_the_contract_is_filed(self):
        contract = DocumentTypeFactory(name="Signed contract")
        person = PersonFactory()
        checklist = services.start_checklist(
            person=person, template=_joining_template(document_type=contract), event_date=START
        )
        item = checklist.items.get()

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=item, by=person)

        assert refusal.value.code == "document_missing"

    def test_and_closes_once_it_is(self):
        contract = DocumentTypeFactory(name="Signed contract")
        person = PersonFactory()
        checklist = services.start_checklist(
            person=person, template=_joining_template(document_type=contract), event_date=START
        )
        DocumentFactory(person=person, document_type=contract)

        services.complete_item(item=checklist.items.get(), by=person)

        assert checklist.items.get().status == ItemStatus.DONE

    def test_somebody_elses_contract_does_not_answer_this_persons_step(self):
        contract = DocumentTypeFactory(name="Signed contract")
        person = PersonFactory()
        DocumentFactory(person=PersonFactory(), document_type=contract)
        checklist = services.start_checklist(
            person=person, template=_joining_template(document_type=contract), event_date=START
        )

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=checklist.items.get(), by=person)

        assert refusal.value.code == "document_missing"

    def test_the_login_step_will_not_close_until_the_account_exists(self):
        person = PersonFactory(user=None)
        checklist = services.start_checklist(
            person=person, template=_joining_template(action=ItemAction.ISSUE_LOGIN), event_date=START
        )

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=checklist.items.get(), by=person)

        assert refusal.value.code == "account_missing"

    def test_and_closes_once_the_invitation_has_been_issued(self):
        """Deliberately through the Step 2.7 flow rather than by setting the
        field, because what the step is waiting on is that flow having run."""
        from peopleos.apps.people import services as people_services

        person = PersonFactory(user=None)
        checklist = services.start_checklist(
            person=person, template=_joining_template(action=ItemAction.ISSUE_LOGIN), event_date=START
        )
        people_services.issue_login(
            person=person,
            email="joiner@example.test",
            role=roles.EMPLOYEE,
            issued_by=UserFactory(role=roles.HR),
            base_url="https://people.example.test/",
        )

        services.complete_item(item=checklist.items.get(), by=person)

        assert checklist.items.get().status == ItemStatus.DONE

    def test_a_step_waiting_on_something_says_where_to_go_and_do_it(self):
        """A refusal nobody can act on from the screen they are reading is how
        a step stays open for three weeks."""
        person = PersonFactory(user=None)
        checklist = services.start_checklist(
            person=person, template=_joining_template(action=ItemAction.ISSUE_LOGIN), event_date=START
        )

        waiting = services.evidence_missing(checklist.items.get())

        assert waiting.url == reverse("people.IssueLoginView", args=[person.pk])

    def test_an_ordinary_step_still_closes_on_a_tick(self):
        person = PersonFactory()
        checklist = services.start_checklist(person=person, template=_joining_template(), event_date=START)

        services.complete_item(item=checklist.items.get(), by=person)

        assert checklist.items.get().status == ItemStatus.DONE

    def test_a_step_that_was_never_needed_can_still_be_waved_through_with_a_reason(self):
        """Skipping is not completing. Somebody who already had an account
        should not be blocked by a step about creating one, but the record has
        to say that is what happened."""
        person = PersonFactory(user=None)
        checklist = services.start_checklist(
            person=person, template=_joining_template(action=ItemAction.ISSUE_LOGIN), event_date=START
        )

        services.skip_item(item=checklist.items.get(), by=person, reason="Already had an account from the internship.")

        item = checklist.items.get()
        assert item.status == ItemStatus.NOT_NEEDED
        assert item.note == "Already had an account from the internship."

    def test_the_vault_is_asked_once_for_a_page_of_steps(self, django_assert_num_queries):
        """Thirty steps must not be thirty questions to the vault."""
        contract = DocumentTypeFactory(name="Signed contract")
        template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        for n in range(5):
            TaskTemplateItemFactory(template=template, title=f"File {n}", document_type=contract, position=n)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)
        items = list(checklist.items.select_related("checklist__person", "document_type"))

        with django_assert_num_queries(1):
            services.annotate_waiting_for(items)

    def test_a_page_with_nothing_to_look_up_asks_nothing(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)
        items = list(checklist.items.select_related("checklist__person"))

        assert services.annotate_waiting_for(items)[0].waiting_for is None


class TestTheOnboardingPage:
    URL = "lifecycle.OnboardingView"

    def test_it_names_the_step_each_joiner_is_waiting_on(self, client):
        _hr_client(client)
        template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        TaskTemplateItemFactory(template=template, title="Send the contract", position=1, due_after_days=-7)
        TaskTemplateItemFactory(template=template, title="Order a laptop", position=2, due_after_days=1)
        services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        response = client.get(reverse(self.URL))

        assert [row["stuck_on"].title for row in response.context["rows"]] == ["Send the contract"]

    def test_the_step_it_names_is_the_one_waiting_longest_not_the_newest(self):
        template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        TaskTemplateItemFactory(template=template, title="Early", position=1, due_after_days=-7)
        TaskTemplateItemFactory(template=template, title="Later", position=2, due_after_days=1)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)
        services.complete_item(item=checklist.items.get(title="Early"), by=PersonFactory())

        assert services.next_step(checklist).title == "Later"

    def test_a_checklist_with_nothing_outstanding_names_no_step(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)
        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert services.next_step(checklist) is None

    def test_a_leaver_is_not_shown_as_a_joiner(self, client):
        _hr_client(client)
        leaving = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        TaskTemplateItemFactory(template=leaving, title="Return the laptop")
        services.start_checklist(person=PersonFactory(), template=leaving, event_date=START)

        response = client.get(reverse(self.URL))

        assert response.context["rows"] == []

    def test_it_shows_a_joiner_nobody_started_a_checklist_for(self, client):
        """The failure the page exists to catch. A stalled checklist is already
        visible; a joiner who was never put on one is visible nowhere."""
        _hr_client(client)
        _joining_template()
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=dt.date(2026, 9, 1), end_date=None)

        response = client.get(reverse(self.URL))

        assert [e.person for e in response.context["unstarted"]] == [person]

    def test_somebody_already_on_a_checklist_is_not_listed_as_missing_one(self, client):
        _hr_client(client)
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=START, end_date=None)
        services.start_checklist(person=person, template=_joining_template(), event_date=START)

        response = client.get(reverse(self.URL))

        assert response.context["unstarted"] == []

    def test_somebody_who_joined_years_ago_is_not_a_joiner(self, client):
        """Otherwise the page opens on the whole register and stops being read."""
        _hr_client(client)
        EmploymentFactory(person=PersonFactory(), start_date=dt.date(2023, 1, 9), end_date=None)

        response = client.get(reverse(self.URL))

        assert response.context["unstarted"] == []

    def test_somebody_who_joined_and_already_left_is_not_a_joiner(self, client):
        _hr_client(client)
        EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 9, 1), end_date=dt.date(2026, 9, 12))

        response = client.get(reverse(self.URL))

        assert response.context["unstarted"] == []

    def test_a_checklist_can_be_started_for_one_of_them_afterwards(self, client):
        _hr_client(client)
        _joining_template()
        person = PersonFactory()
        employment = EmploymentFactory(person=person, start_date=dt.date(2026, 9, 1), end_date=None)

        response = client.post(reverse("lifecycle.StartOnboardingView", args=[employment.pk]))

        assert response.status_code == 302
        assert Checklist.objects.get(person=person).event_date == dt.date(2026, 9, 1)

    def test_starting_one_twice_is_refused_rather_than_duplicated(self, client):
        _hr_client(client)
        template = _joining_template()
        person = PersonFactory()
        employment = EmploymentFactory(person=person, start_date=dt.date(2026, 9, 1), end_date=None)
        services.start_onboarding(employment=employment, template=template)

        client.post(reverse("lifecycle.StartOnboardingView", args=[employment.pk]))

        assert Checklist.objects.filter(person=person).count() == 1

    def test_with_no_template_in_use_it_says_so_rather_than_failing(self, client):
        _hr_client(client)
        employment = EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 9, 1), end_date=None)

        response = client.post(reverse("lifecycle.StartOnboardingView", args=[employment.pk]), follow=True)

        assert "no joining template" in response.content.decode().lower()

    def test_it_says_when_nobody_has_written_down_what_joining_involves(self, client):
        """An empty page means one of two very different things. Saying which is
        the difference between a quiet page and a broken one."""
        _hr_client(client)

        response = client.get(reverse(self.URL))

        assert response.context["has_template"] is False
        assert "No joining checklist has been written down" in response.content.decode()

    def test_and_does_not_say_it_once_one_exists(self, client):
        _hr_client(client)
        _joining_template()

        response = client.get(reverse(self.URL))

        assert response.context["has_template"] is True

    def test_a_retired_template_cannot_be_started_from(self):
        template = _joining_template()
        template.is_active = False
        template.save()
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        with pytest.raises(ValidationError) as refusal:
            services.start_onboarding(employment=employment, template=template)

        assert refusal.value.code == "template_retired"


class TestTheRecordSurvivesOnboardingFinishing:
    def test_a_finished_checklist_is_kept_not_cleared(self):
        person = PersonFactory()
        checklist = services.start_checklist(person=person, template=_joining_template(), event_date=START)
        services.complete_item(item=checklist.items.get(), by=person)

        assert Checklist.objects.filter(pk=checklist.pk).exists()
        assert checklist.items.count() == 1

    def test_and_cannot_be_deleted_afterwards(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert checklist.can_be_deleted() is False
        assert checklist.items.get().can_be_deleted() is False

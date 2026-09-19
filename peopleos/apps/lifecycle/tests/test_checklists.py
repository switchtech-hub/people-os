"""Templates, and the checklists copied from them.

A checklist nobody finishes is worse than no checklist, because it reads as
assurance. So most of what is pinned here is about a checklist being able to say
what is late and what is stopping it - not about ticks.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.lifecycle import services
from peopleos.apps.lifecycle.choices import Assignee, ItemStatus, LifecycleEvent
from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory
from peopleos.apps.lifecycle.models import Checklist, ChecklistItem, TaskTemplate
from peopleos.apps.people.factories import AssignmentFactory, PersonFactory

pytestmark = pytest.mark.django_db

START = dt.date(2026, 10, 1)


def _joining_template(**kwargs):
    template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING, **kwargs)
    TaskTemplateItemFactory(
        template=template, position=1, title="Send the contract", assignee=Assignee.HR, due_after_days=-7
    )
    TaskTemplateItemFactory(
        template=template, position=2, title="Create the account", assignee=Assignee.IT, due_after_days=0
    )
    TaskTemplateItemFactory(
        template=template,
        position=3,
        title="First-week catch-up",
        assignee=Assignee.LINE_MANAGER,
        due_after_days=5,
    )
    return template


class TestTemplatesAreConfiguration:
    def test_adding_a_step_needs_no_code_change_and_no_migration(self):
        template = TaskTemplateFactory(name="Joining")

        TaskTemplateItemFactory(template=template, title="Order a laptop")

        assert template.items.filter(title="Order a laptop").exists()

    def test_two_steps_cannot_share_a_title_in_one_template(self):
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Send the contract")

        with pytest.raises(IntegrityError), transaction.atomic():
            TaskTemplateItemFactory(template=template, title="Send the contract")

    def test_a_retired_template_cannot_be_started(self):
        template = _joining_template(is_active=False)

        with pytest.raises(ValidationError, match="retired"):
            services.start_checklist(person=PersonFactory(), template=template, event_date=START)

    def test_a_template_cannot_be_deleted(self):
        assert TaskTemplateFactory().can_be_deleted() is False


class TestAChecklistIsACopy:
    def test_editing_the_template_afterwards_changes_nothing_in_flight(self):
        """Somebody half way through joining should not acquire three new steps
        because HR edited the template this morning."""
        template = _joining_template()
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)
        assert checklist.items.count() == 3

        TaskTemplateItemFactory(template=template, title="A step added later")
        template.items.filter(title="Send the contract").delete()

        assert checklist.items.count() == 3
        assert checklist.items.filter(title="Send the contract").exists()
        assert not checklist.items.filter(title="A step added later").exists()

    def test_the_same_checklist_is_not_started_twice(self):
        template = _joining_template()
        person = PersonFactory()
        services.start_checklist(person=person, template=template, event_date=START)

        with pytest.raises(ValidationError, match="already exists"):
            services.start_checklist(person=person, template=template, event_date=START)

    def test_due_dates_are_worked_out_from_the_event(self):
        """A step due seven days before somebody starts is due before they
        start, not on some fixed date in a template."""
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        due = {i.title: i.due_on for i in checklist.items.all()}

        assert due["Send the contract"] == dt.date(2026, 9, 24)
        assert due["Create the account"] == START
        assert due["First-week catch-up"] == dt.date(2026, 10, 6)


class TestWhoAStepLandsOn:
    def test_an_employee_step_lands_on_them(self):
        person = PersonFactory()
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Read the handbook", assignee=Assignee.EMPLOYEE)

        checklist = services.start_checklist(person=person, template=template, event_date=START)

        assert checklist.items.get().assigned_to == person

    def test_a_line_manager_step_lands_on_their_manager(self):
        manager = PersonFactory()
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=manager)
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Catch-up", assignee=Assignee.LINE_MANAGER)

        checklist = services.start_checklist(person=person, template=template, event_date=START)

        assert checklist.items.get().assigned_to == manager

    def test_an_hr_step_lands_on_somebody_in_hr(self):
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Send the contract", assignee=Assignee.HR)

        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        assert checklist.items.get().assigned_to == hr

    def test_a_step_nobody_holds_the_role_for_lands_on_nobody_and_says_so(self):
        """An item assigned to a role has no owner the day nobody holds it.
        Recording that plainly is what lets HR pick it up - the alternative is
        that it is visible to no one at all."""
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Send the contract", assignee=Assignee.HR)

        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        assert checklist.items.get().assigned_to is None

    def test_an_unowned_step_is_visible_to_hr(self):
        hr_user = UserFactory(role=roles.HR)
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Orphan", assignee=Assignee.HR)
        services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        assert ChecklistItem.objects.for_user(hr_user).count() == 1

    def test_somebody_elses_step_is_not_visible_to_you(self):
        manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        other = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=manager)
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Catch-up", assignee=Assignee.LINE_MANAGER)
        services.start_checklist(person=person, template=template, event_date=START)

        assert ChecklistItem.objects.for_user(manager.user).count() == 1
        assert ChecklistItem.objects.for_user(other.user).count() == 0


class TestDoingSteps:
    def test_completing_one_records_who_and_when(self):
        person = PersonFactory()
        checklist = services.start_checklist(person=person, template=_joining_template(), event_date=START)
        item = checklist.items.first()
        doer = PersonFactory()

        services.complete_item(item=item, by=doer)

        item.refresh_from_db()
        assert item.status == ItemStatus.DONE
        assert item.done_by == doer
        assert item.done_at is not None

    def test_it_cannot_be_completed_twice(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)
        item = checklist.items.first()
        services.complete_item(item=item, by=PersonFactory())

        with pytest.raises(ValidationError, match="already done"):
            services.complete_item(item=item, by=PersonFactory())

    def test_skipping_one_needs_a_reason(self):
        """A step waved through without a reason is a gap that reads as
        completeness."""
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        with pytest.raises(ValidationError, match="Say why"):
            services.skip_item(item=checklist.items.first(), by=PersonFactory(), reason="  ")

    def test_a_skipped_step_keeps_the_reason(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        item = services.skip_item(item=checklist.items.first(), by=PersonFactory(), reason="Contractor, no handbook")

        assert item.status == ItemStatus.NOT_NEEDED
        assert item.note == "Contractor, no handbook"

    def test_a_step_cannot_be_deleted(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert checklist.items.first().can_be_deleted() is False


class TestStepsAnsweredByADocument:
    def _template(self, document_type):
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(
            template=template,
            title="Signed contract received",
            assignee=Assignee.HR,
            document_type=document_type,
        )
        return template

    def test_it_cannot_be_ticked_while_the_vault_is_empty(self):
        """ "Signed contract received" ticked by somebody who meant to file it
        later is exactly the gap that matters in a dispute."""
        document_type = DocumentTypeFactory(name="Employment contract")
        checklist = services.start_checklist(
            person=PersonFactory(), template=self._template(document_type), event_date=START
        )

        with pytest.raises(ValidationError, match="File the Employment contract first"):
            services.complete_item(item=checklist.items.get(), by=PersonFactory())

    def test_it_completes_once_the_document_exists(self):
        document_type = DocumentTypeFactory(name="Employment contract")
        person = PersonFactory()
        checklist = services.start_checklist(person=person, template=self._template(document_type), event_date=START)
        DocumentFactory(person=person, document_type=document_type)

        item = services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert item.status == ItemStatus.DONE

    def test_somebody_elses_document_does_not_count(self):
        document_type = DocumentTypeFactory(name="Employment contract")
        checklist = services.start_checklist(
            person=PersonFactory(), template=self._template(document_type), event_date=START
        )
        DocumentFactory(person=PersonFactory(), document_type=document_type)

        with pytest.raises(ValidationError, match="File the"):
            services.complete_item(item=checklist.items.get(), by=PersonFactory())


class TestWhatAChecklistCanSayAboutItself:
    def test_it_reports_outstanding_overdue_and_blocking(self):
        """Three numbers rather than one. "Six of nine" says nothing about
        whether the three that are left are overdue."""
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Late one", due_after_days=-30)
        TaskTemplateItemFactory(template=template, title="Blocking one", blocks_completion=True, due_after_days=30)
        TaskTemplateItemFactory(template=template, title="Ordinary one", due_after_days=30)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        stats = services.progress(checklist, on=dt.date(2026, 10, 1))

        assert stats["total"] == 3
        assert stats["outstanding"] == 3
        assert stats["overdue"] == 1
        assert stats["blocking"] == 1
        assert stats["is_closed"] is False
        assert stats["everything_done"] is False

    def test_closed_and_finished_are_not_the_same_thing(self):
        """A checklist closes when nothing *blocking* is left, which is
        deliberate: an optional step should not hold the whole thing open. But a
        leaving checklist with the laptop still out is not finished, whatever
        its completed_at says, and calling both states "finished" is how a
        checklist reads as assurance."""
        template = TaskTemplateFactory(name="Leaving")
        TaskTemplateItemFactory(template=template, title="Withdraw access", blocks_completion=True)
        TaskTemplateItemFactory(template=template, title="Return the laptop", blocks_completion=False)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        services.complete_item(item=checklist.items.get(title="Withdraw access"), by=PersonFactory())

        stats = services.progress(checklist, on=START)
        assert stats["is_closed"] is True
        assert stats["everything_done"] is False
        assert stats["outstanding"] == 1

    def test_and_are_the_same_once_every_step_is_done(self):
        template = TaskTemplateFactory(name="Leaving")
        TaskTemplateItemFactory(template=template, title="Withdraw access", blocks_completion=True)
        TaskTemplateItemFactory(template=template, title="Return the laptop", blocks_completion=False)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        for item in list(checklist.items.all()):
            services.complete_item(item=item, by=PersonFactory())

        stats = services.progress(checklist, on=START)
        assert stats["is_closed"] is True
        assert stats["everything_done"] is True

    def test_it_finishes_when_nothing_is_blocking(self):
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Blocking one", blocks_completion=True)
        TaskTemplateItemFactory(template=template, title="Ordinary one", blocks_completion=False)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        services.complete_item(item=checklist.items.get(title="Blocking one"), by=PersonFactory())

        checklist.refresh_from_db()
        assert checklist.completed_at is not None

    def test_an_outstanding_blocking_step_keeps_it_open(self):
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Blocking one", blocks_completion=True)
        TaskTemplateItemFactory(template=template, title="Ordinary one", blocks_completion=False)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        services.complete_item(item=checklist.items.get(title="Ordinary one"), by=PersonFactory())

        checklist.refresh_from_db()
        assert checklist.completed_at is None
        assert services.blocking_items(checklist).count() == 1

    def test_a_skipped_blocking_step_stops_blocking(self):
        """Not needed is a decision somebody made with a reason attached, and it
        has to be able to unstick a checklist - otherwise it is not a decision."""
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Blocking one", blocks_completion=True)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        services.skip_item(item=checklist.items.get(), by=PersonFactory(), reason="Not a laptop role")

        checklist.refresh_from_db()
        assert checklist.completed_at is not None

    def test_a_checklist_cannot_be_deleted(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert checklist.can_be_deleted() is False

    def test_it_reads_without_naming_anybody(self):
        """It reaches logs, and "leaving checklist for Ada" says more about
        somebody than a log line should."""
        person = PersonFactory(legal_name="Ada Example")
        checklist = services.start_checklist(person=person, template=_joining_template(), event_date=START)

        assert str(checklist) == "somebody joining, 2026-10-01"
        assert "Ada Example" not in str(checklist)


class TestTheSmallPartsThatOtherStepsWillLeanOn:
    def test_templates_can_be_found_by_the_event_they_are_for(self):
        """Step 5.2 will ask for "the joining template" by name of event."""
        joining = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)

        assert list(TaskTemplate.objects.for_event(LifecycleEvent.JOINING)) == [joining]

    def test_a_retired_template_is_not_offered_for_its_event(self):
        TaskTemplateFactory(name="Old joining", event=LifecycleEvent.JOINING, is_active=False)

        assert list(TaskTemplate.objects.for_event(LifecycleEvent.JOINING)) == []

    def test_a_template_and_a_step_read_as_their_names(self):
        template = TaskTemplateFactory(name="Joining")
        step = TaskTemplateItemFactory(template=template, title="Send the contract")

        assert str(template) == "Joining"
        assert str(step) == "Send the contract"

    def test_a_template_step_can_be_removed_but_a_checklist_step_cannot(self):
        """A template is edited. A record of what somebody was asked to do is
        not."""
        template = _joining_template()
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        assert template.items.first().can_be_deleted() is True
        assert checklist.items.first().can_be_deleted() is False

    def test_overdue_finds_only_outstanding_steps_past_their_date(self):
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Late one", due_after_days=-30)
        TaskTemplateItemFactory(template=template, title="Not yet", due_after_days=30)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)

        overdue = checklist.items.overdue(on=dt.date(2026, 10, 1))

        assert [i.title for i in overdue] == ["Late one"]

    def test_a_step_done_late_is_not_still_overdue(self):
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Late one", due_after_days=-30)
        checklist = services.start_checklist(person=PersonFactory(), template=template, event_date=START)
        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.overdue(on=dt.date(2026, 10, 1)).count() == 0

    def test_a_step_marked_not_needed_without_a_reason_is_refused_by_the_model(self):
        """The service refuses it too. This is the layer a data migration or a
        shell would go round."""
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)
        item = checklist.items.first()
        item.status = ItemStatus.NOT_NEEDED

        with pytest.raises(ValidationError, match="Say why"):
            item.clean()

    def test_a_step_marked_not_needed_with_a_reason_is_accepted(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)
        item = checklist.items.first()
        item.status = ItemStatus.NOT_NEEDED
        item.note = "They already had a laptop."

        item.clean()  # does not raise

        assert item.note == "They already had a laptop."

    def test_an_unknown_assignee_role_resolves_to_nobody(self):
        """Rather than to somebody arbitrary. A step with no owner is visible to
        HR; a step with the wrong owner is visible to the wrong person."""
        assert services.resolve_assignee("SOMETHING_ELSE", PersonFactory()) is None

    def test_an_ordinary_step_is_waiting_on_nothing(self):
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert services.evidence_missing(checklist.items.first()) is None

    def test_a_checklist_step_reads_as_its_title(self):
        """It reaches the admin and the refusal messages, where "ChecklistItem
        object (uuid)" tells somebody nothing."""
        checklist = services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert str(checklist.items.get(position=1)) == "Send the contract"


class TestWhoCanSeeAChecklist:
    def test_an_anonymous_visitor_sees_none(self):
        from django.contrib.auth.models import AnonymousUser

        services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert Checklist.objects.visible_to(AnonymousUser()).count() == 0

    def test_an_inactive_account_sees_none(self):
        services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert Checklist.objects.visible_to(UserFactory(is_active=False)).count() == 0

    def test_a_superuser_sees_everything(self):
        from peopleos.apps.accounts.factories import SuperUserFactory

        services.start_checklist(person=PersonFactory(), template=_joining_template(), event_date=START)

        assert Checklist.objects.visible_to(SuperUserFactory()).count() == 1

    def test_somebody_who_owns_a_step_sees_the_checklist_it_is_on(self):
        """Even though the checklist is about somebody else. You cannot do a
        step you cannot see."""
        manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=manager)
        template = TaskTemplateFactory(name="Joining")
        TaskTemplateItemFactory(template=template, title="Catch-up", assignee=Assignee.LINE_MANAGER)
        services.start_checklist(person=person, template=template, event_date=START)

        assert Checklist.objects.visible_to(manager.user).count() == 1

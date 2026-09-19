"""Making a checklist, and finishing one.

The whole point of this module is the copy. A checklist is made from a template
once and then owes it nothing: editing the template afterwards must not reach
into somebody's half-finished joining and add steps they were never told about,
or remove one they still owe.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.accounts.roles import HR
from peopleos.apps.lifecycle.choices import Assignee, ItemStatus
from peopleos.apps.lifecycle.models import Checklist, ChecklistItem, TaskTemplate
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


def _hr_person():
    """Somebody in HR, for steps that fall to the function rather than a person."""
    from peopleos.apps.people.models import Person

    return Person.objects.filter(user__groups__name=HR, user__is_active=True).order_by("legal_name").first()


def _line_manager_of(person):
    """The first of their current reporting lines.

    Somebody split across two entities has two, and a task needs one owner -
    unlike an approval, where either may act. Which one is arbitrary and is
    recorded, so that a step landing on the wrong manager is visible rather than
    mysterious.
    """
    assignment = person.assignments.current().select_related("reports_to").first()
    return getattr(assignment, "reports_to", None)


def resolve_assignee(role: str, person):
    """Who a step actually lands on, now.

    Returns ``None`` when nobody holds the role. That is deliberate: an item
    with no owner is visible to HR rather than silently to nobody, which is what
    a role-shaped assignment does the day the role is vacant.
    """
    if role == Assignee.EMPLOYEE:
        return person
    if role == Assignee.LINE_MANAGER:
        return _line_manager_of(person)
    if role in (Assignee.HR, Assignee.IT):
        # IT has no role of its own yet, so both fall to HR for now. When a
        # technology role exists this is the one line that changes.
        return _hr_person()
    return None


@transaction.atomic
def start_checklist(*, person, template: TaskTemplate, event_date: dt.date) -> Checklist:
    """Copy a template onto a person.

    Copied, not referenced. The template is free to change tomorrow and this
    checklist will not.
    """
    if not template.is_active:
        raise ValidationError(
            _("%(name)s has been retired and cannot be started.") % {"name": template.name},
            code="template_retired",
        )
    if Checklist.objects.filter(person=person, template=template, event_date=event_date).exists():
        raise ValidationError(
            _("That checklist already exists for %(person)s.") % {"person": person},
            code="already_started",
        )

    checklist = Checklist.objects.create(person=person, template=template, event=template.event, event_date=event_date)
    ChecklistItem.objects.bulk_create(
        [
            ChecklistItem(
                checklist=checklist,
                position=item.position,
                title=item.title,
                detail=item.detail,
                assignee_role=item.assignee,
                assigned_to=resolve_assignee(item.assignee, person),
                due_on=event_date + dt.timedelta(days=item.due_after_days),
                blocks_completion=item.blocks_completion,
                document_type=item.document_type,
            )
            for item in template.items.all()
        ]
    )
    return checklist


def is_satisfied_by_a_document(item: ChecklistItem) -> bool:
    """Whether the vault already answers this step.

    "Signed contract received" ticked by somebody who meant to file it later is
    exactly the gap that matters in a dispute, so where a step names a document
    type the answer comes from the vault rather than from a tick.
    """
    if item.document_type_id is None:
        return False
    from peopleos.apps.documents.models import Document

    return (
        Document.objects.current()
        .filter(person_id=item.checklist.person_id, document_type_id=item.document_type_id)
        .exists()
    )


@transaction.atomic
def complete_item(*, item: ChecklistItem, by, note: str = "") -> ChecklistItem:
    """Mark a step done, refusing where the vault disagrees."""
    if item.status == ItemStatus.DONE:
        raise ValidationError(_("That step is already done."), code="already_done")
    if item.document_type_id and not is_satisfied_by_a_document(item):
        raise ValidationError(
            _("File the %(type)s first. This step is answered by the document, not by a tick.")
            % {"type": item.document_type.name},
            code="document_missing",
        )

    item.status = ItemStatus.DONE
    item.done_at = timezone.now()
    item.done_by = by
    item.note = note or item.note
    item.save(update_fields=["status", "done_at", "done_by", "note", "modified_date", "modified_user"])
    _finish_if_nothing_is_blocking(item.checklist)
    return item


@transaction.atomic
def skip_item(*, item: ChecklistItem, by, reason: str) -> ChecklistItem:
    """Record that a step was not needed, with why.

    A step waved through without a reason is a gap that reads as completeness.
    """
    if not reason.strip():
        raise ValidationError(_("Say why it was not needed."), code="no_reason")
    item.status = ItemStatus.NOT_NEEDED
    item.done_at = timezone.now()
    item.done_by = by
    item.note = reason.strip()
    item.save(update_fields=["status", "done_at", "done_by", "note", "modified_date", "modified_user"])
    _finish_if_nothing_is_blocking(item.checklist)
    return item


def blocking_items(checklist: Checklist):
    """The steps stopping this being called finished."""
    return checklist.items.outstanding().filter(blocks_completion=True)


def _finish_if_nothing_is_blocking(checklist: Checklist) -> None:
    if checklist.completed_at is None and not blocking_items(checklist).exists():
        checklist.completed_at = timezone.now()
        checklist.save(update_fields=["completed_at", "modified_date", "modified_user"])


def progress(checklist: Checklist, on: dt.date | None = None) -> dict:
    """What is left, what is late, and what is stopping it finishing.

    Three numbers rather than one. "Six of nine" says nothing about whether the
    three that are left are overdue, and a checklist that cannot say so is the
    kind that reads as assurance.
    """
    on = on or timezone.localdate()
    items = list(checklist.items.all())
    outstanding = [i for i in items if i.status == ItemStatus.OPEN]
    return {
        "total": len(items),
        "done": len([i for i in items if i.status != ItemStatus.OPEN]),
        "outstanding": len(outstanding),
        "overdue": len([i for i in outstanding if i.due_on < on]),
        "blocking": len([i for i in outstanding if i.blocks_completion]),
        "is_complete": checklist.completed_at is not None,
    }

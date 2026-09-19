"""Making a checklist, and finishing one.

The whole point of this module is the copy. A checklist is made from a template
once and then owes it nothing: editing the template afterwards must not reach
into somebody's half-finished joining and add steps they were never told about,
or remove one they still owe.
"""

import datetime as dt
from typing import NamedTuple

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.accounts.roles import HR
from peopleos.apps.lifecycle.choices import Assignee, ItemAction, ItemStatus, LifecycleEvent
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
                action=item.action,
                document_type=item.document_type,
            )
            for item in template.items.all()
        ]
    )
    return checklist


class MissingEvidence(NamedTuple):
    """What a step is waiting for, and where to go and do it.

    The message alone would be enough to refuse with. The link is here because
    a refusal is only useful if whoever reads it can act on it: "file the
    contract first", on a screen with no way to file the contract, is how a step
    stays open for three weeks.
    """

    code: str
    message: str
    url: str


def is_satisfied_by_an_account(item: ChecklistItem) -> bool:
    """Whether the person this checklist is about can actually sign in.

    The same argument as the document. An account does not come into existence
    because somebody remembered to tick that they had created one.
    """
    return item.checklist.person.user_id is not None


def _filed(pairs: set[tuple]) -> set[tuple]:
    """Which of these (person, document type) pairs the vault actually holds."""
    if not pairs:
        return set()
    from peopleos.apps.documents.models import Document

    return set(
        Document.objects.current()
        .filter(
            person_id__in={person_id for person_id, _ in pairs},
            document_type_id__in={type_id for _, type_id in pairs},
        )
        .values_list("person_id", "document_type_id")
    )


def evidence_missing(item: ChecklistItem, *, filed: set[tuple] | None = None) -> MissingEvidence | None:
    """What this step still needs, or ``None`` if it may be ticked.

    One function, so that a step answered by a document and a step answered by
    an account refuse in the same way, and so that a third kind later is a
    branch here rather than a second rule somewhere else.

    ``filed`` lets a page that is showing many steps do the vault lookup once
    for all of them. Left out, this asks for itself.
    """
    if item.document_type_id:
        pair = (item.checklist.person_id, item.document_type_id)
        known = _filed({pair}) if filed is None else filed
        if pair not in known:
            return MissingEvidence(
                code="document_missing",
                message=_("File the %(type)s first. This step is answered by the document, not by a tick.")
                % {"type": item.document_type.name},
                url=reverse("documents.DocumentUploadView", args=[item.checklist.person_id]),
            )
    if item.action == ItemAction.ISSUE_LOGIN and not is_satisfied_by_an_account(item):
        return MissingEvidence(
            code="account_missing",
            message=_("Issue the login first. This step is answered by the account, not by a tick."),
            url=reverse("people.IssueLoginView", args=[item.checklist.person_id]),
        )
    if item.action == ItemAction.REVOKE_ACCESS and not _access_is_gone(item):
        return MissingEvidence(
            code="access_not_revoked",
            message=_(
                "Withdraw their access first. A tick next to this that withdraws nothing is "
                "worse than no step at all, because everybody believes it."
            ),
            url=reverse("lifecycle.RevokeAccessView", args=[item.pk]),
        )
    if item.action == ItemAction.EXIT_INTERVIEW:
        return _exit_interview_evidence(item)
    if item.action == ItemAction.RETURN_ASSETS:
        return _outstanding_asset_evidence(item)
    return None


def _outstanding_asset_evidence(item) -> MissingEvidence | None:
    """Equipment still out, named rather than counted.

    "Two assets outstanding" sends somebody to another screen to find out which.
    The whole reason the register sits inside offboarding is that the laptop is
    only ever thought about on the way out, so the step says which laptop.
    """
    from peopleos.apps.assets import services as asset_services

    outstanding = asset_services.outstanding_for(item.checklist.person)
    if not outstanding:
        return None
    return MissingEvidence(
        code="assets_outstanding",
        message=_("Still out: %(assets)s.") % {"assets": ", ".join(str(held.asset) for held in outstanding)},
        url=reverse("assets.PersonAssetsView", args=[item.checklist.person_id]),
    )


def _access_is_gone(item) -> bool:
    """Whether the person this checklist is about can still get in.

    Asked of the account and not of the employment. The account belongs to the
    person - somebody split across two entities has one login - so "can they
    still get in" has an answer even when the leaving date has been corrected
    since the checklist was made.
    """
    from peopleos.apps.accounts import services as account_services

    user = item.checklist.person.user
    return user is None or not account_services.has_access(user)


def _leaving_employment(item):
    """The employment a leaving checklist is about.

    Matched on the leaving date rather than taken as "their latest". Somebody
    who left, came back and left again has two, and the checklist belongs to one
    of them.
    """
    from peopleos.apps.people.models import Employment

    return Employment.objects.filter(person_id=item.checklist.person_id, end_date=item.checklist.event_date).first()


def _exit_interview_evidence(item) -> MissingEvidence | None:
    """An exit interview hangs off an employment, so it has to find one.

    Where it cannot, the step says exactly that rather than reading as "not done
    yet". The two look identical on a checklist and are entirely different
    problems: one is a step somebody owes, the other is a leaving date that has
    been changed since the checklist was made, and only the second is fixed by
    editing the record.
    """
    from peopleos.apps.lifecycle import offboarding

    employment = _leaving_employment(item)
    if employment is None:
        return MissingEvidence(
            code="no_matching_employment",
            message=_(
                "No employment ending on %(date)s for this person, so this step cannot be "
                "checked. The leaving date has probably been changed since the checklist was made."
            )
            % {"date": item.checklist.event_date},
            url=reverse("people.PersonDetailView", args=[item.checklist.person_id]),
        )
    if offboarding.exit_interview_for(employment) is not None:
        return None
    return MissingEvidence(
        code="no_exit_interview",
        message=_("Record the exit interview, or record that they declined one."),
        url=reverse("lifecycle.ExitInterviewView", args=[item.pk]),
    )


def annotate_waiting_for(items) -> list[ChecklistItem]:
    """Attach ``waiting_for`` to each step, in one vault query rather than N.

    A page listing thirty steps should not ask the vault thirty times. The
    account side costs nothing extra as long as the caller has selected the
    person, which every caller does.
    """
    items = list(items)
    filed = _filed({(i.checklist.person_id, i.document_type_id) for i in items if i.document_type_id})
    for item in items:
        item.waiting_for = evidence_missing(item, filed=filed)
    return items


@transaction.atomic
def complete_item(*, item: ChecklistItem, by, note: str = "") -> ChecklistItem:
    """Mark a step done, refusing where the vault disagrees."""
    if item.status == ItemStatus.DONE:
        raise ValidationError(_("That step is already done."), code="already_done")
    missing = evidence_missing(item)
    if missing is not None:
        raise ValidationError(missing.message, code=missing.code)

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
        # Two different states, and calling both of them "finished" is how a
        # checklist reads as assurance. A checklist closes when nothing
        # *blocking* is left, which is deliberate - an optional step should not
        # hold the whole thing open. But a leaving checklist with the laptop
        # still out is not finished, whatever its completed_at says.
        "is_closed": checklist.completed_at is not None,
        "everything_done": not outstanding,
    }


# --- Onboarding -------------------------------------------------------------
#
# Deliberately not inside ``people.services.start_employment``. The roster
# importer creates employments too, and starting twenty-six joining checklists
# for people who joined three years ago would be worse than starting none: the
# page that is supposed to show who needs chasing would open on a backlog
# nobody owes. Starting a checklist is an intent expressed on one screen, by
# somebody taking one person on today.


def joining_templates() -> "models.QuerySet":
    """The templates HR may start a joiner on. Retired ones are not offered."""
    return TaskTemplate.objects.for_event(LifecycleEvent.JOINING)


def default_joining_template() -> TaskTemplate | None:
    """What to tick by default when there is only one sensible answer."""
    return joining_templates().first()


def start_onboarding(*, employment, template: TaskTemplate) -> Checklist:
    """The joining checklist for one employment.

    Hangs off the start date rather than today, so a hire recorded a week late
    has a step that was already due when it was written down, rather than a
    week of grace nobody granted.
    """
    return start_checklist(person=employment.person, template=template, event_date=employment.start_date)


def next_step(checklist: Checklist) -> ChecklistItem | None:
    """The one step to name when there is only room to name one.

    The oldest outstanding step, not the newest. "Where has this got to" is
    answered by what it is waiting on, and what it is waiting on is the thing
    that has been waiting longest.
    """
    return min(
        (i for i in checklist.items.all() if i.status == ItemStatus.OPEN),
        key=lambda i: (i.due_on, i.position),
        default=None,
    )


def joiners_without_a_checklist(*, since: dt.date, visible_to=None):
    """People who started recently and were never put on one.

    The failure this page exists to catch. A joiner with a stalled checklist is
    visible; a joiner nobody started a checklist for is invisible, and is the
    one whose contract is still unsigned in March.
    """
    from peopleos.apps.people.models import Employment, Person

    people = Person.objects.all() if visible_to is None else Person.objects.visible_to(visible_to)
    started = Checklist.objects.for_event(LifecycleEvent.JOINING).values("person_id", "event_date")
    pairs = {(row["person_id"], row["event_date"]) for row in started}
    return [
        employment
        for employment in Employment.objects.filter(
            person__in=people, start_date__gte=since, end_date__isnull=True
        ).select_related("person", "employer")
        if (employment.person_id, employment.start_date) not in pairs
    ]

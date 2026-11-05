"""Everything the Group holds about one person, enumerated rather than guessed.

**An export that misses a module is worse than no export**, because it is handed
over as though it were everything. So this does not gather what it happens to
know about: it walks the same list of models the retention schedule uses, and
**refuses to produce an export at all** if it meets one it has no instruction
for. A partial export that looks complete is the failure this module exists to
prevent.

The other half of the step is deciding what belongs to the subject. Two links to
a person mean different things and are treated differently:

* **subject** - the row is about them. Their leave request, their contract.
* **actor** - they did something to somebody else's record. They approved a
  colleague's leave, they read somebody's file.

Actor rows are **counted and not listed**. "You approved fourteen leave
requests" is the subject's own data; which fourteen, and whose, is not.
"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field

from django.apps import apps
from django.db.models import Q

from peopleos.apps.compliance.retention import RECORD_TYPE_OF

#: Fields on every row that say who typed it and when, not whose data it is.
AUDIT_FIELDS = frozenset({"id", "created_date", "created_user", "modified_date", "modified_user", "version"})


@dataclass(frozen=True)
class Export:
    """How to find one person's rows in one model, and what to show of them.

    ``subject`` and ``actor`` are ORM paths from the model to a ``Person`` or a
    ``User``, or a callable taking the person and returning a queryset for the
    cases a path cannot express.
    """

    label: str
    subject: tuple = ()
    actor: tuple = ()
    exclude: frozenset = field(default_factory=frozenset)
    subject_query: Callable | None = None


def _readers_of(person):
    """Access-log rows about this person's record rather than by them.

    A generic foreign key, so no ORM path reaches it. This is the "who has been
    through my file" half of the log, and it is the half the subject is entitled
    to - including the names of who looked, because they are part of the answer.
    """
    from django.contrib.contenttypes.models import ContentType

    from peopleos.apps.accounts.models import AccessLog
    from peopleos.apps.people.models import Person

    return AccessLog.objects.filter(content_type=ContentType.objects.get_for_model(Person), object_id=person.pk)


#: One entry per model on the retention schedule. Missing one stops the export.
EXPORTS: dict[str, Export] = {
    "people.Person": Export("Your record", subject=("pk",)),
    "people.ContactDetail": Export("Contact details", subject=("person",)),
    "people.NextOfKin": Export("Next of kin", subject=("person",)),
    "people.BankAccount": Export("Bank account", subject=("person",)),
    "people.StatutoryIdentity": Export("Statutory identifiers", subject=("person",)),
    "people.Employment": Export("Employment", subject=("person",)),
    "people.SalaryRecord": Export("Salary", subject=("employment__person",)),
    "people.Assignment": Export("Where your time was assigned", subject=("person",), actor=("reports_to",)),
    "people.ProfileChangeRequest": Export("Changes you asked for", subject=("person",), actor=("reviewed_by",)),
    "accounts.User": Export(
        "Your account",
        subject=("person",),
        # A password hash is not disclosed to anybody, including its owner.
        exclude=frozenset({"password", "last_login"}),
    ),
    "accounts.Invitation": Export("Invitations sent to you", subject=("user",)),
    "accounts.EntityMembership": Export("Companies your account can see", subject=("user",)),
    "accounts.AccessRevocation": Export("Access withdrawn", subject=("user",), actor=("revoked_by",)),
    "accounts.AccessLog": Export(
        "Who has read your record",
        actor=("user",),
        subject_query=_readers_of,
    ),
    "admin.LogEntry": Export("What you changed in the admin", subject=("user",)),
    "documents.Document": Export(
        "Documents on file",
        subject=("person",),
        # The path on disk is an implementation detail and is not the document.
        # The files themselves are handed over separately; see `attachments`.
        exclude=frozenset({"file"}),
    ),
    "leave.LeaveRequest": Export("Leave you asked for", subject=("person",), actor=("decided_by",)),
    "leave.LeaveLedgerEntry": Export("Your leave balance, entry by entry", subject=("person",)),
    "leave.ApprovalDelegation": Export("Approvals delegated", subject=("approver", "delegate")),
    "lifecycle.Checklist": Export("Joining and leaving checklists", subject=("person",)),
    "lifecycle.ChecklistItem": Export(
        "Steps on your checklists",
        subject=("checklist__person",),
        actor=("assigned_to", "done_by"),
    ),
    "lifecycle.Probation": Export("Probation", subject=("employment__person",)),
    "lifecycle.ProbationStandard": Export("What you were assessed against", subject=("probation__employment__person",)),
    "lifecycle.ProbationDecision": Export(
        "Probation decisions", subject=("probation__employment__person",), actor=("decided_by",)
    ),
    "lifecycle.ExitInterview": Export("Your exit interview", subject=("employment__person",), actor=("conducted_by",)),
    "assets.AssetIssue": Export("Equipment issued to you", subject=("person",), actor=("issued_by", "received_by")),
    "compliance.Acknowledgement": Export("Policies you acknowledged", subject=("person",), actor=("recorded_by",)),
    "compliance.ObligationInstance": Export("Statutory filings you own", actor=("owner",)),
    "compliance.SubjectAccessRequest": Export("Requests to see this record", subject=("person",)),
    # Nobody affected is named on a breach, so nobody is ever its subject. What
    # these record about a person is that they closed one or wrote a note on
    # one, which is their activity and not their record - counted, like every
    # other actor link.
    "compliance.Breach": Export("Breaches you closed", actor=("closed_by",)),
    "compliance.BreachNote": Export("Notes you wrote on a breach", actor=("noted_by",)),
    "pay.PayrollRun": Export(
        "Payroll runs you acted on",
        actor=("calculated_by", "reviewed_by", "approved_by", "disbursed_by"),
    ),
    "pay.Payslip": Export("Your payslips", subject=("person",)),
    "pay.AuditExport": Export("Payroll exports you created", actor=("exported_by",)),
}


class ExportIncomplete(RuntimeError):
    """Raised rather than handing over an export that is missing something.

    The whole point. An export that quietly omits a module is worse than no
    export, because the person receiving it is told it is everything.
    """


def check_complete() -> None:
    """Every model on the retention schedule has an instruction here."""
    missing = sorted(set(RECORD_TYPE_OF) - set(EXPORTS))
    if missing:
        raise ExportIncomplete(
            "These models hold personal data and have no export instruction: "
            f"{', '.join(missing)}. Add them to EXPORTS before anything is handed over."
        )


def _subject_for(model, person, export: Export):
    if export.subject_query is not None:
        return export.subject_query(person)
    if not export.subject:
        return model.objects.none()

    from peopleos.apps.accounts.models import User

    query = Q()
    for path in export.subject:
        if path == "pk":
            query |= Q(pk=person.pk)
            continue
        target = _target_of(model, path)
        if target is User:
            if person.user_id is None:
                continue
            query |= Q(**{path: person.user_id})
        else:
            query |= Q(**{path: person.pk})
    return model.objects.none() if not query else model.objects.filter(query)


def _target_of(model, path: str):
    current = model
    for part in path.split("__"):
        field_object = current._meta.get_field(part)
        current = field_object.related_model or current
    return current


def _actor_count(model, person, export: Export) -> int:
    from peopleos.apps.accounts.models import User

    if not export.actor:
        return 0
    query = Q()
    for path in export.actor:
        target = _target_of(model, path)
        if target is User:
            if person.user_id is None:
                continue
            query |= Q(**{path: person.user_id})
        else:
            query |= Q(**{path: person.pk})
    return 0 if not query else model.objects.filter(query).count()


def _row(instance, export: Export) -> dict:
    """One row, as plain values.

    Every concrete field except the audit columns, so that a field added later
    is in the export without anybody remembering to add it. Relations are shown
    as the thing they point at rather than as an identifier, because "Halima
    Bello" answers the question and a UUID does not.
    """
    values = {}
    for model_field in instance._meta.concrete_fields:
        name = model_field.name
        if name in AUDIT_FIELDS or name in export.exclude:
            continue
        value = getattr(instance, name, None)
        if hasattr(model_field, "choices") and model_field.choices and value is not None:
            value = getattr(instance, f"get_{name}_display")()
        elif value is not None and model_field.is_relation:
            value = str(value)
        elif isinstance(value, dt.date | dt.datetime):
            value = value.isoformat()
        elif value is not None and not isinstance(value, str | int | float | bool):
            value = str(value)
        values[name] = value
    return values


def export_for(person) -> dict:
    """Everything held about one person.

    Refuses rather than returning something partial.
    """
    check_complete()

    # Declaration order, not alphabetical. Somebody reading their own record
    # should meet it in the order a person would tell it - who they are, then
    # their job, then everything that hung off it - rather than sorted by the
    # name of a database table.
    sections = []
    for label, export in EXPORTS.items():
        model = apps.get_model(label)
        rows = [_row(instance, export) for instance in _subject_for(model, person, export)]
        acted_on = _actor_count(model, person, export)
        if rows or acted_on:
            sections.append(
                {
                    "model": label,
                    "label": export.label,
                    "rows": rows,
                    "acted_on_others": acted_on,
                }
            )
    return {
        "person": person.display_name,
        "produced_on": dt.date.today().isoformat(),
        "sections": sections,
        "attachments": _attachments(person),
        "note": (
            "Rows listed here are records about you. Where you acted on somebody else's "
            "record, the number of times is given and the records themselves are not: "
            "they are that person's, not yours."
        ),
    }


def _attachments(person) -> list:
    """Files are listed, not inlined. They are handed over alongside."""
    from peopleos.apps.documents.models import Document

    return [
        {
            "document_type": str(document.document_type),
            "filename": document.original_filename,
            "size_bytes": document.size_bytes,
            "checksum": document.checksum,
        }
        for document in Document.objects.filter(person=person).select_related("document_type")
    ]


# --- The request ------------------------------------------------------------


def record_request(*, person, requested_on: dt.date | None = None, how_it_arrived: str = "", note: str = ""):
    """Write down that somebody asked.

    The thirty days start from the day they asked, not the day somebody got
    round to entering it - which is why the date is a field rather than "now".
    """
    from django.core.exceptions import ValidationError
    from django.utils import timezone
    from django.utils.translation import gettext as _

    from peopleos.apps.compliance.models import SubjectAccessRequest

    requested_on = requested_on or timezone.localdate()
    if requested_on > timezone.localdate():
        raise ValidationError(_("Somebody cannot have asked in the future."), code="in_the_future")
    if SubjectAccessRequest.objects.filter(person=person, answered_on__isnull=True).exists():
        raise ValidationError(_("There is already an unanswered request for them."), code="already_outstanding")
    return SubjectAccessRequest.objects.create(
        person=person,
        requested_on=requested_on,
        due_on=requested_on + dt.timedelta(days=SubjectAccessRequest.DAYS_ALLOWED),
        how_it_arrived=how_it_arrived.strip(),
        note=note.strip(),
    )


def mark_answered(*, request, answered_on: dt.date | None = None):
    """Record that the export was handed over."""
    from django.core.exceptions import ValidationError
    from django.utils import timezone
    from django.utils.translation import gettext as _

    answered_on = answered_on or timezone.localdate()
    if request.is_answered:
        raise ValidationError(_("That was already answered."), code="already_answered")
    if answered_on < request.requested_on:
        raise ValidationError(_("It cannot be answered before it was asked."), code="before_it_was_asked")
    request.answered_on = answered_on
    request.save(update_fields=["answered_on", "modified_date", "modified_user"])
    return request

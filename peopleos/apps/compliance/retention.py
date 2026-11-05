"""The retention schedule, and what it would mean if anybody acted on it.

**Nothing in this module deletes or changes anything.** That is the whole reason
it is a step of its own: writing down a retention period is reversible and
running the erasure it implies is not, and they should not arrive in the same
pull request. Step 6.5 acts, and only after somebody has answered the question
in ADR-0013 about whether "delete" means delete.

The other thing here is the mapping from models to record types. It is code
rather than configuration because it is structural - which table holds what -
and a test walks every model with a link to a person and fails if one is not on
the list. A record type nobody mapped is personal data nobody is counting.
"""

import datetime as dt

from django.utils import timezone

from peopleos.apps.compliance.choices import RecordType
from peopleos.apps.compliance.models import RetentionRule
from peopleos.apps.documents.choices import RetentionBasis

#: Model label -> the kind of record it is, for the purposes of the schedule.
#:
#: Coarser than the models themselves on purpose. Somebody asking how long their
#: leave history is kept means one thing; this codebase means three tables.
RECORD_TYPE_OF: dict[str, str] = {
    "people.Person": RecordType.STAFF_RECORD,
    "people.ContactDetail": RecordType.STAFF_RECORD,
    "people.NextOfKin": RecordType.STAFF_RECORD,
    "people.BankAccount": RecordType.STAFF_RECORD,
    "people.StatutoryIdentity": RecordType.STAFF_RECORD,
    "people.Employment": RecordType.EMPLOYMENT,
    "people.SalaryRecord": RecordType.EMPLOYMENT,
    "people.Assignment": RecordType.EMPLOYMENT,
    "people.ProfileChangeRequest": RecordType.CHANGE_REQUEST,
    "accounts.User": RecordType.ACCOUNT,
    "accounts.Invitation": RecordType.ACCOUNT,
    "accounts.EntityMembership": RecordType.ACCOUNT,
    "accounts.AccessRevocation": RecordType.ACCOUNT,
    "accounts.AccessLog": RecordType.ACCESS_LOG,
    # Django's own admin log. Not our table, and it still records which of our
    # people did what - the Act does not care whose library made it. Mapped
    # rather than excluded, because an exclusion by app would also quietly hide
    # an app of ours added later.
    "admin.LogEntry": RecordType.ACCESS_LOG,
    "documents.Document": RecordType.DOCUMENT,
    "leave.LeaveRequest": RecordType.LEAVE,
    "leave.LeaveLedgerEntry": RecordType.LEAVE,
    "leave.ApprovalDelegation": RecordType.LEAVE,
    "lifecycle.Checklist": RecordType.CHECKLIST,
    "lifecycle.ChecklistItem": RecordType.CHECKLIST,
    "lifecycle.Probation": RecordType.PROBATION,
    "lifecycle.ProbationStandard": RecordType.PROBATION,
    "lifecycle.ProbationDecision": RecordType.PROBATION,
    "lifecycle.ExitInterview": RecordType.EXIT_INTERVIEW,
    "assets.AssetIssue": RecordType.ASSET_ISSUE,
    "compliance.Acknowledgement": RecordType.ACKNOWLEDGEMENT,
    "compliance.ObligationInstance": RecordType.STATUTORY_FILING,
    # The request is itself personal data, which is why it is on the schedule
    # it produces. Somebody asking what is held about them is entitled to know
    # that they asked.
    "compliance.SubjectAccessRequest": RecordType.SUBJECT_ACCESS,
    # Nobody affected is named on a breach - the count is what the regulator
    # asks for. These are on the schedule because they record who closed one
    # and who wrote each note.
    "compliance.Breach": RecordType.BREACH,
    "compliance.BreachNote": RecordType.BREACH,
    "pay.PayrollRun": RecordType.EMPLOYMENT,
    "pay.Payslip": RecordType.EMPLOYMENT,
    "pay.AuditExport": RecordType.EMPLOYMENT,
}


def models_holding_personal_data() -> list:
    """Every model with a link to a person or an account.

    The definition the completeness test uses. Audit columns are excluded:
    ``created_user`` and ``modified_user`` are on every row in the system and
    say who typed it, not whose data it is - counting them would make the
    schedule a list of every table in the codebase and tell nobody anything.
    """
    from django.apps import apps
    from django.db.models import ForeignKey, OneToOneField

    from peopleos.apps.accounts.models import User
    from peopleos.apps.people.models import Person

    audit = {"created_user", "modified_user"}
    subjects = {Person, User}
    found = []
    for model in apps.get_models():
        links = [
            field
            for field in model._meta.get_fields()
            if isinstance(field, (ForeignKey, OneToOneField))
            and field.related_model in subjects
            and field.name not in audit
        ]
        if links:
            found.append(model)
    return sorted(found, key=lambda m: m._meta.label)


def schedule() -> list:
    """Every kind of record the Group holds, answered or not.

    Rows with nothing recorded are **listed rather than omitted**. A gap that is
    invisible is one nobody fills, and the point of this page is to be a list of
    questions until it stops being one.
    """
    rules = {rule.record_type: rule for rule in RetentionRule.objects.all()}
    return [{"record_type": value, "label": label, "rule": rules.get(value)} for value, label in RecordType.choices]


def unanswered() -> list:
    """The kinds nobody has given a period for. The working list."""
    return [row for row in schedule() if row["rule"] is None or not row["rule"].is_answered]


def document_types_without_a_period() -> list:
    """Document types are their own schedule, and were built with the fields.

    Step 3.1 put ``retention_basis`` and ``retention_years`` on ``DocumentType``
    because HR knows them at the moment they define a type, and asking
    retrospectively across every type is a worse conversation. They are still
    empty on every one, which this surfaces rather than leaves to be discovered.
    """
    from peopleos.apps.documents.models import DocumentType

    return list(DocumentType.objects.filter(retention_years__isnull=True).order_by("name"))


def erasable_on(day: dt.date) -> list:
    """What **would** be due for erasure on a given day, if anything acted on it.

    Nothing does. This is a projection, and being able to ask it about a date in
    the future is the point: somebody deciding a retention period should be able
    to see what that decision would destroy before it destroys anything.

    Only the rules whose clock starts when somebody leaves are projected. The
    others hang off a date on the record itself - when a document was issued,
    when it expires - and belong with the record types that have one.
    """
    from peopleos.apps.people.models import Person

    rows = []
    for rule in RetentionRule.objects.filter(basis=RetentionBasis.AFTER_EXIT, years__isnull=False):
        cutoff = _years_before(day, rule.years)
        people = list(Person.objects.filter(pk__in=_people_whose_last_day_was_before(cutoff)).order_by("legal_name"))
        if people:
            rows.append({"rule": rule, "cutoff": cutoff, "people": people})
    return rows


def _years_before(day: dt.date, years: int) -> dt.date:
    """``day`` minus so many years, and 29 February does not break it."""
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def _people_whose_last_day_was_before(cutoff: dt.date):
    """Everybody whose employment has ended, all of it, before ``cutoff``.

    All of it. Somebody who left in 2019 and came back in 2021 has not left, and
    counting them would be the worst possible error this module could make.
    """
    from django.db.models import Exists, Max, OuterRef

    from peopleos.apps.people.models import Employment, Person

    still_here = Employment.objects.filter(person=OuterRef("pk"), end_date__isnull=True)
    return (
        Person.objects.filter(~Exists(still_here), employments__isnull=False)
        .annotate(last_day=Max("employments__end_date"))
        .filter(last_day__lt=cutoff)
        .values("pk")
    )


def projection(on: dt.date | None = None, *, horizon_years: int = 5) -> dict:
    """The page: the schedule, what is unanswered, and what a date would mean."""
    on = on or timezone.localdate()
    horizon = _years_before(on, -horizon_years)
    return {
        "on": on,
        "schedule": schedule(),
        "unanswered": unanswered(),
        "document_types_without_a_period": document_types_without_a_period(),
        "erasable_today": erasable_on(on),
        "erasable_at_horizon": erasable_on(horizon),
        "horizon": horizon,
    }

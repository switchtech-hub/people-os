"""Operations that touch more than one row, or that must be all-or-nothing.

Views call services; services call models. Anything here runs inside a
transaction, because the failure these guard against is a half-applied change -
a salary record closed with nothing opened to replace it, which reads as
"this person is paid nothing from today" and is very hard to notice.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from urllib.parse import urljoin

from django.contrib.auth.tokens import default_token_generator
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext_lazy as _

from peopleos.apps.accounts.models import Invitation, User
from peopleos.apps.accounts.roles import EMPLOYEE, TEAM_LEAD
from peopleos.apps.core.models import Entity
from peopleos.apps.people.models import (
    Assignment,
    ChangeRequestStatus,
    Employment,
    Person,
    ProfileChangeRequest,
    SalaryRecord,
)
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


@transaction.atomic
def start_employment(
    *,
    person: Person,
    employer: Entity,
    contract_type: str,
    start_date: dt.date,
    probation_end_date: dt.date | None = None,
    notice_period_days: int = 0,
    annual_gross: Decimal | None = None,
) -> Employment:
    """Take someone on.

    Refuses if the person already has an employment that has not ended. A person
    may hold several over a lifetime - a rehire, or an intern converting to
    staff - but only one at a time, and the second must not silently overlap the
    first.
    """
    if Employment.objects.filter(person=person, end_date__isnull=True).exists():
        raise ValidationError(
            _("%(person)s already has a current employment. End it before starting another.") % {"person": person},
            code="already_employed",
        )
    if not employer.is_legal_employer:
        raise ValidationError(
            _("%(entity)s is not a legal employer, so nobody can be employed by it.") % {"entity": employer.name},
            code="not_a_legal_employer",
        )

    employment = Employment.objects.create(
        person=person,
        employer=employer,
        contract_type=contract_type,
        start_date=start_date,
        probation_end_date=probation_end_date,
        notice_period_days=notice_period_days,
    )
    if annual_gross is not None:
        SalaryRecord.objects.create(employment=employment, annual_gross=annual_gross, effective_from=start_date)
    return employment


@transaction.atomic
def end_employment(*, employment: Employment, end_date: dt.date, reason: str = "") -> Employment:
    """Close an employment, and the salary that ran with it.

    Nothing is deleted. The employment keeps its dates, its salary history and
    everything that hung off it - which is the point, because the questions that
    get asked after someone leaves are exactly the ones about what was true
    while they were here.
    """
    if employment.end_date is not None:
        raise ValidationError(
            _("That employment already ended on %(date)s.") % {"date": employment.end_date},
            code="already_ended",
        )
    if end_date < employment.start_date:
        raise ValidationError(_("An employment cannot end before it began."), code="ends_before_it_starts")

    employment.end_date = end_date
    employment.end_reason = reason
    employment.save()

    current = employment.salary_records.current().first()
    if current is not None:
        current.effective_to = end_date
        current.save()
    return employment


@transaction.atomic
def change_salary(*, employment: Employment, annual_gross: Decimal, effective_from: dt.date) -> SalaryRecord:
    """Close the salary in force and open its replacement, as one operation.

    Both halves or neither. A close without an open would read as "paid nothing
    from this date", and the report that surfaces it is the payslip.

    ``effective_to`` is inclusive, so the outgoing record ends the day before the
    new one begins and no date falls in both or in neither.
    """
    if employment.end_date is not None:
        raise ValidationError(_("That employment has ended; its salary cannot be changed."), code="employment_ended")
    if effective_from < employment.start_date:
        raise ValidationError(_("A salary cannot start before the employment does."), code="before_employment")

    current = employment.salary_records.current().first()
    if current is not None:
        if effective_from <= current.effective_from:
            raise ValidationError(
                _("The new salary must start after the one it replaces (%(date)s).") % {"date": current.effective_from},
                code="not_after_current",
            )
        current.effective_to = effective_from - dt.timedelta(days=1)
        current.save()

    replacement = SalaryRecord.objects.create(
        employment=employment, annual_gross=annual_gross, effective_from=effective_from
    )
    if current is not None:
        current.superseded_by = replacement
        current.save()
    return replacement


@transaction.atomic
def set_assignments(*, person: Person, allocations: list[dict], effective_from: dt.date) -> list[Assignment]:
    """Replace where a person's work goes, as one operation.

    Allocations are set as a whole rather than added one at a time, because the
    rule that matters is about the set: concurrent shares must total 100. Adding
    a second assignment without adjusting the first would leave a person at 160%
    of themselves, and the moment that becomes possible is the moment it starts
    happening in an import.

    Each entry is ``{"entity": ..., "percentage": int, "department": ...,
    "reports_to": ...}``. The assignments in force are closed the day before the
    new ones begin, so no date falls in both or in neither.
    """
    if not allocations:
        raise ValidationError(_("Give at least one assignment."), code="no_allocations")

    total = sum(int(a["percentage"]) for a in allocations)
    if total != 100:
        raise ValidationError(
            _("Assignments must total 100%%. These come to %(total)s%%.") % {"total": total},
            code="allocations_not_100",
        )

    entities = [a["entity"] for a in allocations]
    if len(set(e.pk for e in entities)) != len(entities):
        raise ValidationError(
            _("The same entity appears twice. Combine them into one share."),
            code="duplicate_entity",
        )

    for allocation in allocations:
        reports_to = allocation.get("reports_to")
        if reports_to is not None and reports_to.pk == person.pk:
            raise ValidationError(_("Somebody cannot report to themselves."), code="self_reporting")

    current = list(person.assignments.current())
    for assignment in current:
        if effective_from <= assignment.effective_from:
            raise ValidationError(
                _("New assignments must start after the ones they replace (%(date)s).")
                % {"date": assignment.effective_from},
                code="not_after_current",
            )

    for assignment in current:
        assignment.effective_to = effective_from - dt.timedelta(days=1)
        assignment.save()

    return [
        Assignment.objects.create(
            person=person,
            entity=allocation["entity"],
            department=allocation.get("department"),
            reports_to=allocation.get("reports_to"),
            allocation_percentage=int(allocation["percentage"]),
            effective_from=effective_from,
        )
        for allocation in allocations
    ]


def org_chart_rows(*, when: dt.date | None = None) -> list[dict]:
    """Every current assignment, flat, with its reporting line resolved.

    Returned flat and assembled into a tree by the caller so that the whole
    chart costs a fixed number of queries however deep it goes. Walking the
    reporting line in the database would cost one query per level, and the point
    of an org chart is that you do not know the depth in advance.
    """
    when = when or dt.date.today()
    assignments = (
        Assignment.objects.as_of(when)
        .select_related("person", "entity", "department", "reports_to")
        .order_by("person__legal_name")
    )
    return [
        {
            "person": assignment.person,
            "entity": assignment.entity,
            "department": assignment.department,
            "reports_to": assignment.reports_to,
            "percentage": assignment.allocation_percentage,
        }
        for assignment in assignments
    ]


#: How many direct reports is worth flagging. Six is not wrong - one lead on the
#: current roster has six, three of them interns - but it is worth seeing.
SPAN_OF_CONTROL_LIMIT = 5


def _exception(kind: str, label, person: Person, detail) -> dict:
    return {"kind": kind, "label": label, "person": person, "detail": detail}


def _missing_reporting_lines(rows: list[dict]) -> list[dict]:
    return [
        _exception(
            "no_reporting_line",
            _("No reporting line recorded"),
            row["person"],
            _("Assigned to %(entity)s with nobody to report to.") % {"entity": row["entity"]},
        )
        for row in rows
        if row["reports_to"] is None
    ]


def _cross_entity_reporting(rows: list[dict], when: dt.date) -> list[dict]:
    found = []
    for row in rows:
        supervisor = row["reports_to"]
        if supervisor is None:
            continue
        supervisor_entities = {a.entity_id for a in supervisor.assignments.as_of(when)}
        if supervisor_entities and row["entity"].pk not in supervisor_entities:
            found.append(
                _exception(
                    "cross_entity_reporting",
                    _("Reports across an entity boundary"),
                    row["person"],
                    _("Assigned to %(entity)s but reports to %(supervisor)s, who is not.")
                    % {"entity": row["entity"], "supervisor": supervisor},
                )
            )
    return found


def _wide_spans_of_control(rows: list[dict]) -> list[dict]:
    counts: dict = {}
    for row in rows:
        if row["reports_to"] is not None:
            counts[row["reports_to"]] = counts.get(row["reports_to"], 0) + 1
    return [
        _exception(
            "wide_span_of_control",
            _("More than %(limit)s direct reports") % {"limit": SPAN_OF_CONTROL_LIMIT},
            supervisor,
            _("%(count)s people report to them.") % {"count": count},
        )
        for supervisor, count in counts.items()
        if count > SPAN_OF_CONTROL_LIMIT
    ]


def _unassigned_people(when: dt.date) -> list[dict]:
    return [
        _exception(
            "unassigned",
            _("Not assigned anywhere"),
            person,
            _("On the register with no current assignment."),
        )
        for person in Person.objects.active()
        if not person.assignments.as_of(when).exists()
    ]


def _allocations_not_totalling_100(rows: list[dict]) -> list[dict]:
    totals: dict = {}
    for row in rows:
        totals[row["person"]] = totals.get(row["person"], 0) + row["percentage"]
    return [
        _exception(
            "allocation_not_100",
            _("Allocation does not total 100%"),
            person,
            _("Currently %(total)s%%.") % {"total": total},
        )
        for person, total in totals.items()
        if total != 100
    ]


def data_quality_exceptions(*, when: dt.date | None = None) -> list[dict]:
    """Things about the reporting structure that somebody should have decided.

    None of these is an error. They are the shape of a group that grew quickly,
    and the point of surfacing them is that a system storing a supervisor as a
    name never could.

    Same-grade supervision is missing from this list because grades arrive with
    the cadre framework in Stage 8. It is the one exception in the roadmap's
    list that cannot be computed yet.
    """
    when = when or dt.date.today()
    rows = org_chart_rows(when=when)
    return [
        *_missing_reporting_lines(rows),
        *_cross_entity_reporting(rows, when),
        *_wide_spans_of_control(rows),
        *_unassigned_people(when),
        *_allocations_not_totalling_100(rows),
    ]


@transaction.atomic
def request_profile_changes(*, person: Person, requested_by, instance, changes: dict) -> list:
    """Record what an employee wants changed. Change nothing yet.

    Every field is checked against ``self_service.ALLOWED_FIELDS`` here, not only
    in the form. A form post can name any field it likes, and hiding one in a
    template is presentation rather than access control.

    Fields whose value is unchanged are skipped, so re-saving a form does not
    fill the queue with requests to set things to what they already are.
    """
    from peopleos.apps.people import self_service

    if instance is None:
        raise ValidationError(_("There is nothing to change yet."), code="no_record")

    disallowed = [name for name in changes if not self_service.is_allowed(instance, name)]
    if disallowed:
        raise ValidationError(
            _("You cannot ask to change: %(fields)s.") % {"fields": ", ".join(sorted(disallowed))},
            code="field_not_allowed",
        )

    content_type = ContentType.objects.get_for_model(instance)
    # Re-read from the database before comparing. A ModelForm writes the
    # submitted values onto its instance during validation, so the object handed
    # in here already carries the new values - comparing against it would find
    # nothing changed and silently queue nothing at all.
    stored = type(instance)._base_manager.get(pk=instance.pk)
    created = []
    for field_name, requested_value in changes.items():
        current = str(getattr(stored, field_name, "") or "")
        requested = str(requested_value or "")
        if current == requested:
            continue
        if ProfileChangeRequest.objects.filter(
            content_type=content_type,
            object_id=instance.pk,
            field_name=field_name,
            status=ChangeRequestStatus.PENDING,
        ).exists():
            raise ValidationError(
                _("There is already a request waiting for %(field)s.") % {"field": field_name},
                code="already_pending",
            )
        created.append(
            ProfileChangeRequest.objects.create(
                person=person,
                requested_by=requested_by,
                content_type=content_type,
                object_id=instance.pk,
                field_name=field_name,
                current_value=current,
                requested_value=requested,
            )
        )
    if not created:
        raise ValidationError(_("Nothing was changed."), code="no_changes")
    return created


@transaction.atomic
def approve_profile_change(*, request_obj: ProfileChangeRequest, reviewed_by) -> ProfileChangeRequest:
    """Apply the change and record who accepted it, and when."""
    from peopleos.apps.people import self_service

    if not request_obj.is_pending:
        raise ValidationError(_("That request has already been decided."), code="already_decided")

    instance = request_obj.content_type.get_object_for_this_type(pk=request_obj.object_id)
    # Checked again on the way in as well as on the way out: a request could have
    # been written before a field was removed from the allowlist.
    if not self_service.is_allowed(instance, request_obj.field_name):
        raise ValidationError(
            _("%(field)s is no longer a field employees may change.") % {"field": request_obj.field_name},
            code="field_not_allowed",
        )

    setattr(instance, request_obj.field_name, request_obj.requested_value)
    instance.full_clean(exclude=[f.name for f in instance._meta.fields if f.name != request_obj.field_name])
    instance.save()

    request_obj.status = ChangeRequestStatus.APPROVED
    request_obj.reviewed_by = reviewed_by
    request_obj.reviewed_at = timezone.now()
    request_obj.save()
    _tell_the_employee(request_obj)
    return request_obj


@transaction.atomic
def reject_profile_change(*, request_obj: ProfileChangeRequest, reviewed_by, reason: str) -> ProfileChangeRequest:
    """Decline the change, say why, and tell the person who asked."""
    if not request_obj.is_pending:
        raise ValidationError(_("That request has already been decided."), code="already_decided")
    if not (reason or "").strip():
        raise ValidationError(_("Give a reason. The employee is told what it says."), code="reason_required")

    request_obj.status = ChangeRequestStatus.REJECTED
    request_obj.reviewed_by = reviewed_by
    request_obj.reviewed_at = timezone.now()
    request_obj.decision_note = reason.strip()
    request_obj.save()
    _tell_the_employee(request_obj)
    return request_obj


#: Roles HR may grant when issuing a login.
#:
#: Not the group-wide ones. HR creating an Executive Director account would let
#: one role mint another that can see everything, which is the shape of every
#: privilege-escalation bug ever written. Those are granted by a superuser in
#: the admin, deliberately and rarely.
ROLES_HR_MAY_GRANT = (EMPLOYEE, TEAM_LEAD)


def issue_login(*, person: Person, email: str, role: str, issued_by, base_url: str) -> "Invitation":
    """Give somebody a way in, without anybody else ever knowing their password.

    The account is created with no usable password. The invitation carries a
    link built from Django's password-reset token, so the employee sets it
    themselves and the link stops working once they have. Nobody types a
    colleague's password, and no temporary one is ever spoken aloud or reused.
    """
    if person.user_id is not None:
        raise ValidationError(
            _("%(person)s already has a login. Send them the reset link instead.") % {"person": person},
            code="already_has_login",
        )
    if role not in ROLES_HR_MAY_GRANT:
        raise ValidationError(
            _("%(role)s is not a role that can be granted here.") % {"role": role},
            code="role_not_grantable",
        )

    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        raise ValidationError(
            _("%(email)s already belongs to an account.") % {"email": email},
            code="email_taken",
        )

    user = User.objects.create_user(email=email, full_name=person.display_name)
    user.assign_role(role)
    person.user = user
    person.save(update_fields=["user", "modified_date", "modified_user"])

    return send_invitation(user=user, issued_by=issued_by, base_url=base_url)


def send_invitation(*, user, issued_by, base_url: str) -> "Invitation":
    """Send, and record that we sent. Resending writes another row."""
    invitation = Invitation.objects.create(user=user, sent_to=user.email, created_user=issued_by)

    path = reverse(
        "accounts.PasswordResetConfirmView",
        kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": default_token_generator.make_token(user),
        },
    )
    context = {"full_name": user.full_name, "link": urljoin(base_url, path)}
    try:
        send_mail(
            subject=render_to_string("registration/invitation_subject.txt").strip(),
            message=render_to_string("registration/invitation_email.txt", context),
            from_email=None,
            recipient_list=[user.email],
        )
    except OSError:
        # The account exists and the invitation is recorded either way. A mail
        # server being unreachable is worth shouting about and nothing more -
        # undoing the account would lose the audit trail of having made it.
        logger.exception("Could not send an invitation. The account was created; resend it.")
    return invitation


def _tell_the_employee(request_obj: ProfileChangeRequest) -> None:
    """Email the outcome. Never let a mail failure undo the decision.

    The decision has been made and recorded by this point; a mail server being
    unreachable is worth logging loudly and nothing more.
    """
    recipient = getattr(request_obj.requested_by, "email", "")
    if not recipient:
        return
    approved = request_obj.status == ChangeRequestStatus.APPROVED
    subject = (
        _("Your change to %(field)s was approved") if approved else _("Your change to %(field)s was not approved")
    ) % {"field": request_obj.field_label}
    body = render_to_string(
        "people/email/change_request_decision.txt",
        {"request": request_obj, "approved": approved},
    )
    try:
        send_mail(str(subject), body, None, [recipient], fail_silently=False)
    except Exception:  # noqa: BLE001 - deliberately broad; see the docstring
        logger.exception(
            "failed to send change request decision request_id=%s status=%s",
            request_obj.pk,
            request_obj.status,
        )

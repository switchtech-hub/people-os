"""Submitting, approving, refusing and cancelling a leave request.

Ledger entries are written here and nowhere else, so that "what moved the
balance" has one answer. The balance itself is never stored - see
``leave/ledger.py``.
"""

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.leave import approval
from peopleos.apps.leave import calendar as cal
from peopleos.apps.leave import ledger
from peopleos.apps.leave.choices import HALF, LeaveRequestStatus, LedgerEntryKind
from peopleos.apps.leave.models import LeaveRequest
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


def cost_of(
    person,
    leave_type,
    start: dt.date,
    end: dt.date,
    half_start: str = "",
    half_end: str = "",
) -> Decimal:
    """What a request would spend, in working days.

    Counted against the entity the person's work is for, so a holiday declared
    for one company does not shorten leave at another.

    A half day at either end takes half off, and only if that day is a working
    day to begin with - asking for "the afternoon of Saturday" costs nothing and
    must not cost minus a half.
    """
    assignment = person.assignments.current().select_related("entity").first()
    entity = getattr(assignment, "entity", None)
    days = Decimal(cal.working_days_between(start, end, entity=entity))

    if half_start and cal.is_working_day(start, entity):
        days -= HALF
    if half_end and end != start and cal.is_working_day(end, entity):
        days -= HALF
    return max(days, Decimal("0.0"))


@transaction.atomic
def submit(
    *,
    person,
    leave_type,
    start: dt.date,
    end: dt.date,
    note: str = "",
    certificate=None,
    half_day_start: str = "",
    half_day_end: str = "",
) -> LeaveRequest:
    """Ask for time off.

    Everything that can be refused is refused here rather than at approval, so
    that somebody finds out before their manager does.
    """
    if end < start:
        raise ValidationError(_("The last day cannot be before the first."), code="backwards")

    if (half_day_start or half_day_end) and not leave_type.allows_half_days:
        raise ValidationError(
            _("%(type)s cannot be taken in half days.") % {"type": leave_type.name},
            code="half_days_not_allowed",
        )

    days = cost_of(person, leave_type, start, end, half_day_start, half_day_end)
    if days <= 0:
        raise ValidationError(
            _("Those dates are all weekends or public holidays, so there is nothing to book."),
            code="no_working_days",
        )

    if leave_type.certificate_needed_for(days) and not certificate:
        raise ValidationError(
            _("%(type)s of this length needs a certificate attached.") % {"type": leave_type.name},
            code="certificate_required",
        )

    approvers = approval.approvers_for(person, on=timezone.localdate())
    if not approvers:
        raise ValidationError(
            _("There is nobody recorded who can approve this. Ask HR to set a reporting line."),
            code="no_approver",
        )

    balance = ledger.balance_for(person, leave_type, on=end)
    if days > balance:
        raise ValidationError(
            _("That is %(days)s days and you have %(balance)s.") % {"days": days, "balance": balance},
            code="insufficient_balance",
        )

    request = LeaveRequest.objects.create(
        person=person,
        leave_type=leave_type,
        start_date=start,
        end_date=end,
        days=days,
        note=note,
        certificate=certificate or "",
        half_day_start=half_day_start,
        half_day_end=half_day_end,
        status=LeaveRequestStatus.SUBMITTED,
        submitted_at=timezone.now(),
    )
    request.approvers.set(approvers)
    _tell(request, approvers, "submitted")
    return request


@transaction.atomic
def approve(*, request: LeaveRequest, decided_by) -> LeaveRequest:
    """Grant it, and spend the days.

    The balance is re-checked inside a lock on the person, so two requests
    submitted a second apart - each affordable on its own - cannot both be
    approved into a negative balance. Reading the balance and then writing is
    the bug this exists to avoid.
    """
    from peopleos.apps.people.models import Person

    _must_become(request, LeaveRequestStatus.APPROVED)
    Person.objects.select_for_update().get(pk=request.person_id)

    balance = ledger.balance_for(request.person, request.leave_type, on=request.end_date)
    if request.days > balance:
        raise ValidationError(
            _("There is no longer enough left: this is %(days)s days and the balance is %(balance)s.")
            % {"days": request.days, "balance": balance},
            code="insufficient_balance",
        )

    ledger.LeaveLedgerEntry.objects.create(
        person=request.person,
        leave_type=request.leave_type,
        days=-request.days,
        kind=LedgerEntryKind.TAKEN,
        effective_date=request.start_date,
        reason=f"Leave from {request.start_date:%d %b %Y} to {request.end_date:%d %b %Y}",
    )
    _decide(request, LeaveRequestStatus.APPROVED, decided_by, "")
    _tell(request, [request.person], "approved")
    return request


@transaction.atomic
def refuse(*, request: LeaveRequest, decided_by, reason: str) -> LeaveRequest:
    """Turn it down, with a reason.

    A refusal without one is the thing employees complain about most in every HR
    system ever built, so it is not possible here.
    """
    if not reason.strip():
        raise ValidationError(
            _("Say why. A refusal with no reason is the commonest complaint there is."), code="no_reason"
        )
    _must_become(request, LeaveRequestStatus.REFUSED)
    _decide(request, LeaveRequestStatus.REFUSED, decided_by, reason.strip())
    _tell(request, [request.person], "refused")
    return request


@transaction.atomic
def cancel(*, request: LeaveRequest, cancelled_by, on: dt.date | None = None) -> LeaveRequest:
    """Call it off.

    Days come back only if the leave has not started. Cancelling next month's
    holiday returns it; cancelling a week somebody has already had does not, and
    calling both "cancel" without the distinction is how a balance quietly grows.
    """
    on = on or timezone.localdate()
    was_approved = request.status == LeaveRequestStatus.APPROVED
    _must_become(request, LeaveRequestStatus.CANCELLED)

    if was_approved and request.start_date > on:
        ledger.LeaveLedgerEntry.objects.create(
            person=request.person,
            leave_type=request.leave_type,
            days=request.days,
            kind=LedgerEntryKind.RETURNED,
            effective_date=on,
            reason=f"Cancelled leave that was to start {request.start_date:%d %b %Y}",
        )

    request.status = LeaveRequestStatus.CANCELLED
    request.cancelled_at = timezone.now()
    request.save(update_fields=["status", "cancelled_at", "modified_date", "modified_user"])
    _tell(request, [request.person], "cancelled")
    return request


def _must_become(request: LeaveRequest, status: str) -> None:
    if not request.may_become(status):
        raise ValidationError(
            _("A request that is %(from)s cannot become %(to)s.")
            % {"from": request.get_status_display(), "to": status.lower()},
            code="bad_transition",
        )


def _decide(request: LeaveRequest, status: str, decided_by, reason: str) -> None:
    request.status = status
    request.decided_by = decided_by
    request.decided_at = timezone.now()
    request.decision_reason = reason
    request.save(
        update_fields=["status", "decided_by", "decided_at", "decision_reason", "modified_date", "modified_user"]
    )


def _tell(request: LeaveRequest, people, what: str) -> None:
    """Email, and never let a mail failure undo the decision.

    The decision is made and recorded by this point; a mail server being
    unreachable is worth shouting about and nothing more.
    """
    recipients = sorted({p.user.email for p in people if getattr(p, "user", None) and p.user.email})
    if not recipients:
        return
    context = {"request": request, "what": what}
    try:
        send_mail(
            str(_("Leave %(what)s: %(person)s") % {"what": what, "person": request.person.display_name}),
            render_to_string("leave/email/request_update.txt", context),
            None,
            recipients,
            fail_silently=False,
        )
    except Exception:  # noqa: BLE001 - deliberately broad; a mail server is not our problem to solve
        logger.exception("failed to send a leave notification request_id=%s what=%s", request.pk, what)

"""Somebody leaving.

Three things here are different in kind from the rest of the stage.

**Access revocation has to actually revoke.** A tick next to "revoke access"
that revokes nothing is the worst outcome in this stage, because everybody
believes it. So the step cannot be ticked by hand at all: it reads whether the
account still has access, and the only way to close it is the action that takes
access away.

**Nothing about the leaver is closed down beyond access.** The record, the
documents, the leave history and the employment all stay, because the questions
asked after somebody leaves are the ones about what was true while they were
here. Retention and deletion are Stage 6.4 and are a separate decision.

**The final leave balance is produced, not paid.** It is a number Finance acts
on, and this module must not imply it has been settled.
"""

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.accounts import services as account_services
from peopleos.apps.lifecycle.choices import LifecycleEvent
from peopleos.apps.lifecycle.models import Checklist, ExitInterview, TaskTemplate
from peopleos.apps.lifecycle.services import start_checklist
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


def leaving_templates():
    """The templates HR may put a leaver on. Retired ones are not offered."""
    return TaskTemplate.objects.for_event(LifecycleEvent.LEAVING)


def notice_ends_on(employment) -> dt.date | None:
    """The day the notice period runs to, worked out rather than typed.

    Returns ``None`` where no notice period is recorded, which is different from
    zero: zero means notice was waived and none means nobody wrote it down. A
    date invented for the second case is a date somebody will rely on.
    """
    if employment.end_date is None or not employment.notice_period_days:
        return None
    return employment.end_date + dt.timedelta(days=employment.notice_period_days)


def start_offboarding(*, employment, template: TaskTemplate) -> Checklist:
    """The leaving checklist for one employment.

    Hangs off the last working day, so a step due "three days before" is three
    days before the day they actually go, not three days before somebody got
    round to recording it.
    """
    if employment.end_date is None:
        raise ValidationError(
            _("That employment has not ended, so there is nothing to offboard."), code="still_current"
        )
    return start_checklist(person=employment.person, template=template, event_date=employment.end_date)


# --- The exit interview -----------------------------------------------------


@transaction.atomic
def record_exit_interview(*, employment, conducted_by, notes: str, on: dt.date | None = None) -> ExitInterview:
    """What they said, kept as they said it."""
    written = (notes or "").strip()
    if not written:
        raise ValidationError(
            _("Write down what was said. An interview recorded with nothing in it is the same as none."),
            code="no_notes",
        )
    _refuse_a_second_one(employment)
    return ExitInterview.objects.create(
        employment=employment,
        held_on=on or timezone.localdate(),
        declined=False,
        conducted_by=conducted_by,
        notes=written,
    )


@transaction.atomic
def decline_exit_interview(*, employment, on: dt.date | None = None, note: str = "") -> ExitInterview:
    """That they would not have one.

    A record in its own right. An employment with nothing against it cannot say
    whether the person declined or nobody asked, and only one of those is
    anybody's fault.
    """
    _refuse_a_second_one(employment)
    return ExitInterview.objects.create(
        employment=employment, held_on=on or timezone.localdate(), declined=True, notes=(note or "").strip()
    )


def _refuse_a_second_one(employment) -> None:
    if ExitInterview.objects.filter(employment=employment).exists():
        raise ValidationError(_("An exit interview is already recorded against this employment."), code="already_held")


def exit_interview_for(employment) -> ExitInterview | None:
    return ExitInterview.objects.filter(employment=employment).first()


# --- Access -----------------------------------------------------------------


@transaction.atomic
def revoke_access_for(*, employment, by=None, on: dt.date | None = None):
    """Withdraw the leaver's access, for real.

    The person, not the employment, holds the account: somebody split across two
    entities has one login, and ending one of their employments must not take it
    away. This refuses rather than guesses where another employment is still
    running.
    """
    from peopleos.apps.people.models import Employment

    user = employment.person.user
    if user is None:
        raise ValidationError(_("They have no account, so there is nothing to withdraw."), code="no_account")
    still_employed = (
        Employment.objects.filter(person=employment.person, end_date__isnull=True).exclude(pk=employment.pk).exists()
    )
    if still_employed:
        raise ValidationError(
            _("They are still employed elsewhere in the Group. Their access belongs to that employment."),
            code="still_employed",
        )
    return account_services.revoke_access(
        user=user, by=by, reason=employment.end_reason or "", on=on or timezone.localdate()
    )


def access_was_revoked(employment) -> bool:
    """Whether the leaver can still get in.

    Asked of the account rather than of a checklist tick, which is the whole
    point of the step.
    """
    user = employment.person.user
    if user is None:
        return True
    return not account_services.has_access(user)


# --- What Finance is handed -------------------------------------------------


def final_leave_balance(employment) -> dict:
    """Untaken days as at the last working day.

    **Produced here and paid elsewhere.** Nothing in this module settles
    anything, and the page that shows this says so, because a number on an HR
    screen that looks like a payment is how somebody gets told they have been
    paid twice.
    """
    from peopleos.apps.leave.balances import balance_rows

    on = employment.end_date or timezone.localdate()
    rows = [row for row in balance_rows([employment.person], on=on)]
    return {
        "as_at": on,
        "rows": rows,
        "total": sum((row["days"] for row in rows), Decimal("0.0")),
    }

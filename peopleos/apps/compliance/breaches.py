"""Recording a data breach, and the clock that starts when somebody notices.

Seventy-two hours, **from discovery**. That is what the Act says and it is the
only workable reading: nobody knows when a breach occurred until they have
looked, and a clock starting at a time worked out afterwards has often already
run out before anybody could have acted.

Nothing here names the people affected. The count is what the regulator asks
for, and a register listing the individuals whose data leaked is itself a
concentration of exactly that data.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.compliance.models import Breach, BreachNote
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


@transaction.atomic
def record(
    *,
    reference: str,
    discovered_at,
    what_happened: str,
    categories: list,
    occurred_on: dt.date | None = None,
    people_affected: int | None = None,
) -> Breach:
    """Open a breach record.

    The deadline is worked out once and stored. A change to the law later must
    not silently re-date every breach already recorded, and somebody reading
    this in a year needs the deadline that applied at the time.
    """
    written = (reference or "").strip()
    if not written:
        raise ValidationError(_("Give it a reference."), code="no_reference")
    if not (what_happened or "").strip():
        raise ValidationError(
            _("Say what happened, plainly, as it would be explained to the people affected."),
            code="no_description",
        )
    if Breach.objects.filter(reference=written).exists():
        # The unique constraint would catch this, but as a 500 rather than as a
        # sentence. The database is the backstop; this is the answer.
        raise ValidationError(
            _("There is already a breach with reference %(reference)s.") % {"reference": written},
            code="reference_already_used",
        )
    if discovered_at > timezone.now():
        raise ValidationError(_("It cannot have been discovered in the future."), code="in_the_future")
    if occurred_on and occurred_on > discovered_at.date():
        raise ValidationError(_("It cannot have happened after it was discovered."), code="after_discovery")

    breach = Breach.objects.create(
        reference=written,
        discovered_at=discovered_at,
        notify_by=discovered_at + dt.timedelta(hours=Breach.HOURS_ALLOWED),
        occurred_on=occurred_on,
        what_happened=what_happened.strip(),
        categories=list(categories),
        people_affected=people_affected,
    )
    logger.info("breach recorded", extra={"breach_reference": breach.reference})
    return breach


@transaction.atomic
def add_note(*, breach: Breach, note: str, by=None, at=None) -> BreachNote:
    """One thing learned or done, on the day it was.

    The description of a breach stays as it was first written and the trail is
    added to. Editing it as facts arrive would rewrite the history of the
    investigation, which is what a regulator is reading it for.
    """
    written = (note or "").strip()
    if not written:
        raise ValidationError(_("Say what was learned or done."), code="empty_note")
    return BreachNote.objects.create(breach=breach, noted_at=at or timezone.now(), noted_by=by, note=written)


@transaction.atomic
def notified_regulator(*, breach: Breach, at=None, reference: str = "") -> Breach:
    if breach.regulator_notified_at is not None:
        raise ValidationError(_("The regulator is already recorded as told."), code="already_notified")
    breach.regulator_notified_at = at or timezone.now()
    breach.regulator_reference = (reference or "").strip()
    breach.save(update_fields=["regulator_notified_at", "regulator_reference", "modified_date", "modified_user"])
    return breach


@transaction.atomic
def decided_not_to_notify(*, breach: Breach, reason: str) -> Breach:
    """Record that the regulator was deliberately not told, and why.

    The Act allows it where there is no real risk to anybody. What it does not
    allow is the decision going unrecorded, which from the outside is
    indistinguishable from nobody having thought about it.
    """
    written = (reason or "").strip()
    if not written:
        raise ValidationError(
            _("Say why. A decision not to notify that nobody wrote down looks like a decision nobody made."),
            code="no_reason",
        )
    if breach.regulator_notified_at is not None:
        raise ValidationError(_("The regulator has already been told."), code="already_notified")
    breach.regulator_not_notified_reason = written
    breach.save(update_fields=["regulator_not_notified_reason", "modified_date", "modified_user"])
    return breach


@transaction.atomic
def close(*, breach: Breach, action_taken: str, by=None, at=None) -> Breach:
    """Finish with it, which needs saying what was done."""
    written = (action_taken or "").strip()
    if breach.is_closed:
        raise ValidationError(_("That is already closed."), code="already_closed")
    if not written:
        raise ValidationError(
            _("Say what was done about it. A breach closed with nothing recorded is not closed."),
            code="no_action",
        )
    if not breach.regulator_is_settled:
        raise ValidationError(
            _("Record whether the regulator was told, or why they were not, before closing it."),
            code="regulator_unsettled",
        )
    breach.action_taken = written
    breach.closed_at = at or timezone.now()
    breach.closed_by = by
    breach.save(update_fields=["action_taken", "closed_at", "closed_by", "modified_date", "modified_user"])
    return breach


def register(now=None) -> dict:
    """The page. What is still owed to the regulator leads."""
    now = now or timezone.now()
    breaches = Breach.objects.prefetch_related("notes")
    return {
        "now": now,
        "late": [b for b in breaches.open() if b.notification_is_late(now)],
        "open": [b for b in breaches.open() if not b.notification_is_late(now)],
        "closed": list(breaches.filter(closed_at__isnull=False)[:20]),
    }

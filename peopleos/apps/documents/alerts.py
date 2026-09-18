"""Warning people before something expires.

The rule, stated once so the code below can be read against it:

    A threshold fires when today is **on or past** the day it points at, and
    nothing has been recorded for that threshold yet.

Not "when today is exactly sixty days before". That version fires only if the
job runs on precisely that day, so a deploy, an outage or an hour the scheduler
skipped does not make the warning late - it makes it never happen, silently, and
the first anybody knows is the day the document expired. The same change is what
makes running twice harmless, because both questions have the same answer: the
state belongs in the database, not in the calendar.

**Dates are Lagos dates.** ``timezone.localdate()`` and never ``date.today()``
or ``timezone.now().date()``. Sixty days before an expiry is a different day in
UTC than it is in Africa/Lagos, and at one in the morning in Lagos the two
disagree about what day it even is. TIME_ZONE is Africa/Lagos, the people using
this are in Lagos and Abuja, and the deadline is a Nigerian one.
"""

import datetime as dt
from dataclasses import dataclass, field

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.accounts.models import User
from peopleos.apps.accounts.roles import HR
from peopleos.apps.documents.models import Document, ExpiryAlert
from peopleos.lib.log import getLogger

logger = getLogger(__name__)

#: Fallback if nothing is configured. Sixty days to act, thirty to chase, seven
#: to escalate.
DEFAULT_THRESHOLDS = (60, 30, 7)


def thresholds() -> tuple[int, ...]:
    """Configuration, so changing them is a setting rather than a deployment."""
    configured = getattr(settings, "DOCUMENT_EXPIRY_ALERT_DAYS", None) or DEFAULT_THRESHOLDS
    return tuple(sorted({int(days) for days in configured}, reverse=True))


@dataclass
class AlertRun:
    """What one run did, for the command to print and the tests to assert on."""

    considered: int = 0
    emailed: int = 0
    recorded: int = 0
    skipped_no_recipient: int = 0
    failed: int = 0
    subjects: list = field(default_factory=list)


def documents_to_consider() -> "list[Document]":
    """Everything that could still be worth warning about.

    Three exclusions, and each is here because the alternative trains people to
    ignore the alerts:

    * no expiry date - there is nothing to count down to;
    * superseded - the replacement is the live document, and warning about the
      one it replaced is warning about the past;
    * the person has left - their passport expiring is not the Group's business,
      and a stream of alerts about leavers is how a real one gets missed.
    """
    from peopleos.apps.people.models import Employment

    # Exists() rather than filter(person__employments__end_date__isnull=True).
    # That reads correctly and is wrong: Django turns a __isnull=True across a
    # reverse relation into a LEFT JOIN, so it also matches people with no
    # employment at all - somebody half set up would have been warned about.
    still_employed = Employment.objects.filter(person=OuterRef("person_id"), end_date__isnull=True)

    return list(
        Document.objects.current()
        .exclude(expires_on__isnull=True)
        .filter(Exists(still_employed))
        .select_related("person", "document_type")
    )


def due_thresholds(expires_on: dt.date, today: dt.date, already: set[int]) -> list[int]:
    """Which warnings are owed today, most urgent first.

    "On or past", not "exactly on". A threshold whose day went by while nothing
    was running is still owed.
    """
    return sorted(
        (days for days in thresholds() if days not in already and today >= expires_on - dt.timedelta(days=days)),
        reverse=False,
    )


def recipients() -> list[str]:
    """Who hears about it.

    HR, because document compliance is what the role is for. Routing per
    document type - the line manager for a probation certificate, the employee
    for their own passport - is a question for Phibi and is deliberately not
    guessed at here. See the PR for Step 3.2.
    """
    return sorted(
        {
            email
            for email in User.objects.filter(groups__name=HR, is_active=True).values_list("email", flat=True)
            if email
        }
    )


def send_expiry_alerts(*, today: dt.date | None = None, dry_run: bool = False) -> AlertRun:
    """Warn about everything that is owed a warning, once each.

    Safe to run every hour and safe to run twice in a minute: what has already
    been recorded is not sent again, and the database refuses a second row at
    the same threshold even if two runs overlap.
    """
    today = today or timezone.localdate()
    run = AlertRun()
    to = recipients()

    for document in documents_to_consider():
        run.considered += 1
        already = set(ExpiryAlert.objects.about(document).values_list("threshold_days", flat=True))
        due = due_thresholds(document.expires_on, today, already)
        if not due:
            continue

        if not to:
            run.skipped_no_recipient += 1
            logger.warning("no HR recipient for an expiry alert document_id=%s", document.pk)
            continue

        if dry_run:
            run.emailed += 1
            run.subjects.append((document, due[0]))
            continue

        if _warn(document=document, most_urgent=due[0], to=to, today=today):
            _record(document=document, due=due, emailed_threshold=due[0], to=to)
            run.emailed += 1
            run.recorded += len(due)
            run.subjects.append((document, due[0]))
        else:
            run.failed += 1

    return run


def _warn(*, document: Document, most_urgent: int, to: list[str], today: dt.date) -> bool:
    """One email, for the nearest threshold that is owed.

    Not one per threshold. A document filed a week before it expires owes the
    sixty, thirty and seven day warnings all at once, and three emails about one
    document is how somebody learns to filter the sender.
    """
    days_left = (document.expires_on - today).days
    subject = _("Expiring in %(days)s days: %(type)s for %(person)s") % {
        "days": max(days_left, 0),
        "type": document.document_type.name,
        "person": document.person.display_name,
    }
    body = render_to_string(
        "documents/email/expiry_alert.txt",
        {"document": document, "days_left": days_left, "threshold": most_urgent},
    )
    try:
        send_mail(str(subject), body, None, to, fail_silently=False)
    except Exception:  # noqa: BLE001 - deliberately broad; a mail server is not our problem to solve
        # Nothing is recorded, so the next run tries again. Recording first and
        # emailing second would turn one unreachable mail server into a warning
        # that never arrives and looks, in the table, as though it did.
        logger.exception(
            "failed to send an expiry alert document_id=%s threshold=%s",
            document.pk,
            most_urgent,
        )
        return False
    return True


@transaction.atomic
def _record(*, document: Document, due: list[int], emailed_threshold: int, to: list[str]) -> None:
    """Write a row for every threshold this covers, not only the one emailed.

    The further-out thresholds were overtaken before anything ran. Recording
    them stops them being warned about tomorrow as though they were news.
    """
    content_type = ContentType.objects.get_for_model(Document)
    ExpiryAlert.objects.bulk_create(
        [
            ExpiryAlert(
                content_type=content_type,
                object_id=document.pk,
                threshold_days=days,
                expires_on=document.expires_on,
                sent_to=", ".join(to)[:254] if days == emailed_threshold else "",
                emailed=(days == emailed_threshold),
            )
            for days in due
        ],
        ignore_conflicts=True,
    )

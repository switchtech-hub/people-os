"""Warning people before a deadline arrives.

The rule, stated once so the code below can be read against it:

    A threshold fires when today is **on or past** the day it points at, and
    nothing has been recorded for that threshold yet.

Not "when today is exactly sixty days before". That version fires only if the
job runs on precisely that day, so a deploy, an outage or an hour the scheduler
skipped does not make the warning late - it makes it never happen, silently, and
the first anybody knows is the day the deadline passed. The same change is what
makes running twice harmless, because both questions have the same answer: the
state belongs in the database, not in the calendar.

**Dates are Lagos dates.** ``timezone.localdate()`` and never ``date.today()``
or ``timezone.now().date()``. Sixty days before a deadline is a different day in
UTC than it is in Africa/Lagos, and at one in the morning in Lagos the two
disagree about what day it even is.

**Adding a fourth kind of deadline is a function in SOURCES.** Everything below
``collect`` works on ``Deadline`` and knows nothing about documents, contracts or
probation. That is the point: the sending, the recording, the idempotency and the
failure handling are written once and are the same for every kind, so a new kind
cannot quietly get a worse version of any of them.
"""

import datetime as dt
from dataclasses import dataclass, field

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.mail import send_mail
from django.db import models, transaction
from django.db.models import Exists, OuterRef
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.accounts.models import User
from peopleos.apps.accounts.roles import HR
from peopleos.apps.documents.choices import ExpiryKind
from peopleos.apps.documents.models import Document, ExpiryAlert
from peopleos.lib.log import getLogger

logger = getLogger(__name__)

#: Fallback if nothing is configured. Sixty days to act, thirty to chase, seven
#: to escalate.
DEFAULT_THRESHOLDS = (60, 30, 7)

#: How far ahead the "what is coming up" view looks.
HORIZON_DAYS = 90


def thresholds() -> tuple[int, ...]:
    """Configuration, so changing them is a setting rather than a deployment."""
    configured = getattr(settings, "DOCUMENT_EXPIRY_ALERT_DAYS", None) or DEFAULT_THRESHOLDS
    return tuple(sorted({int(days) for days in configured}, reverse=True))


@dataclass(frozen=True)
class Deadline:
    """One thing with a date that matters, in the only shape the engine knows.

    ``subject`` is the row the alert is recorded against; ``kind`` separates two
    deadlines that hang off the same row, which a contract end and a probation
    end do.

    ``about`` is a display string rather than the object it came from. Most
    deadlines here are about a person, but a statutory filing is about a
    company - and an engine that knows which is which is an engine that has to
    be changed every time a new kind arrives. It needs a name to put in a
    subject line and nothing else.
    """

    subject: object
    kind: str
    expires_on: dt.date
    about: str
    label: str
    recipients: tuple[str, ...]


@dataclass
class AlertRun:
    """What one run did, for the command to print and the tests to assert on."""

    considered: int = 0
    emailed: int = 0
    recorded: int = 0
    skipped_no_recipient: int = 0
    failed: int = 0
    sent: list = field(default_factory=list)


# --- who hears about what -------------------------------------------------


def hr_recipients() -> tuple[str, ...]:
    """HR, because compliance is what the role is for.

    Routing per document type - the line manager for one thing, the employee for
    another - is a question for Phibi and is deliberately not guessed at here.
    """
    return tuple(
        sorted(
            email
            for email in User.objects.filter(groups__name=HR, is_active=True).values_list("email", flat=True)
            if email
        )
    )


def line_managers_for(person_ids) -> dict:
    """person id -> the addresses of whoever they report to. One query, always.

    Looked up in bulk rather than per person. The obvious version asks for each
    person's assignment inside the loop, which is a query per row: harmless with
    twenty-six people on a page and not harmless at all in a command that will
    one day run over everybody every hour.

    All of their managers, not the first. Somebody split across two entities
    reports to two people, and telling only one of them that a probation
    decision is due is telling the wrong one half the time.
    """
    from collections import defaultdict

    from peopleos.apps.people.models import Assignment

    found: dict = defaultdict(tuple)
    rows = (
        Assignment.objects.current()
        .filter(person_id__in=list(person_ids))
        .exclude(reports_to__user__email="")
        .exclude(reports_to__user__isnull=True)
        .values_list("person_id", "reports_to__user__email")
    )
    for person_id, email in rows:
        if email not in found[person_id]:
            found[person_id] += (email,)
    return found


# --- where deadlines come from --------------------------------------------


def _still_employed_person():
    """A leaver's deadlines are not the Group's business, and a stream of alerts
    about people who have gone is how a real one gets missed."""
    from peopleos.apps.people.models import Employment

    return Employment.objects.filter(person=OuterRef("person_id"), end_date__isnull=True)


def documents_due(today: dt.date) -> list[Deadline]:
    """Documents with an expiry, still current, about somebody still employed."""
    to = hr_recipients()
    return [
        Deadline(
            subject=document,
            kind=ExpiryKind.DOCUMENT,
            expires_on=document.expires_on,
            about=document.person.display_name,
            label=document.document_type.name,
            recipients=to,
        )
        for document in (
            Document.objects.current()
            .exclude(expires_on__isnull=True)
            .filter(Exists(_still_employed_person()))
            .select_related("person", "document_type")
        )
    ]


def contract_ends_due(today: dt.date) -> list[Deadline]:
    """Fixed-term employments approaching their end.

    A fixed term is an employment with an end date, not a kind of contract -
    ``ContractType`` has no fixed-term value. An employment with no end date is
    a permanent one and raises nothing, ever.

    Only ends that have not yet arrived. Once the date has passed the employment
    is over and the person has left; warning then is warning about history. This
    matters most on the first run after deployment, when every fixed term the
    Group has ever had is sitting in the table - without it, day one is a wave of
    alerts about people who left years ago, which is how everybody learns to
    ignore the sender before a real one arrives.

    A contract that ends without anyone noticing is not an administrative slip.
    The person keeps working, nobody knows what their status is, and the Group's
    position if it is ever tested is that it did not know either.
    """
    from peopleos.apps.people.models import Employment

    to = hr_recipients()
    employments = list(Employment.objects.filter(end_date__gte=today).select_related("person", "employer"))
    managers = line_managers_for({e.person_id for e in employments})
    return [
        Deadline(
            subject=employment,
            kind=ExpiryKind.CONTRACT_END,
            expires_on=employment.end_date,
            about=employment.person.display_name,
            label=_("Fixed-term contract with %(employer)s") % {"employer": employment.employer.name},
            recipients=to + managers[employment.person_id],
        )
        for employment in employments
    ]


def probation_ends_due(today: dt.date) -> list[Deadline]:
    """Probation periods approaching their end.

    A probation that ends without a decision has, in practice, been passed - with
    nothing written down to say so. The line manager is told as well as HR,
    because the decision is theirs to make.

    "Has not ended yet" rather than ``Employment.current()``. Current means no
    end date at all, which would quietly exclude every fixed-term hire - and
    somebody on a six-month contract with a three-month probation is exactly the
    person whose probation decision is most likely to go unmade.

    Unlike a contract end, a probation date that has already passed still warns.
    A contract that ended is over; a probation nobody decided on is a live
    problem and stays one.

    **A decision silences it; an extension moves it.** Step 5.3 records both.
    Where a ``Probation`` exists its date is the one that counts, because an
    extension moves that date and leaves ``Employment.probation_end_date``
    holding what was originally agreed. Where none exists - every hire recorded
    before 5.3 - the employment's own date still warns, so nobody falls out of
    the net by having been entered early.
    """
    from peopleos.apps.lifecycle.models import Probation
    from peopleos.apps.people.models import Employment

    to = hr_recipients()
    employments = list(
        Employment.objects.exclude(probation_end_date__isnull=True)
        .filter(models.Q(end_date__isnull=True) | models.Q(end_date__gte=today))
        .select_related("person", "employer")
    )
    probations = {p.employment_id: p for p in Probation.objects.filter(employment__in=employments)}
    managers = line_managers_for({e.person_id for e in employments})
    deadlines = []
    for employment in employments:
        probation = probations.get(employment.pk)
        if probation is not None and probation.closed_at is not None:
            continue
        deadlines.append(
            Deadline(
                subject=employment,
                kind=ExpiryKind.PROBATION_END,
                expires_on=probation.ends_on if probation else employment.probation_end_date,
                about=employment.person.display_name,
                label=_("Probation decision due"),
                recipients=to + managers[employment.person_id],
            )
        )
    return deadlines


def statutory_filings_due(today: dt.date) -> list[Deadline]:
    """Filings the Group owes somebody outside it.

    The first deadline here that is not about a person. It goes through the same
    engine as the rest - one function added to ``SOURCES`` and nothing below
    that line changed - because the sending, the recording, the idempotency and
    the failure handling are written once and a new kind must not quietly get a
    worse version of any of them.

    A filing already made stops warning. One that is late goes on warning: the
    same rule as an undecided probation, because a missed statutory deadline is
    a live problem and stays one.
    """
    from peopleos.apps.compliance.choices import FilingStatus
    from peopleos.apps.compliance.models import ObligationInstance

    to = hr_recipients()
    instances = (
        ObligationInstance.objects.filter(status=FilingStatus.DUE)
        .select_related("obligation", "entity")
        .order_by("due_on")
    )
    return [
        Deadline(
            subject=instance,
            kind=ExpiryKind.STATUTORY_FILING,
            expires_on=instance.due_on,
            about=instance.entity.name,
            label=_("%(filing)s for %(period)s")
            % {
                "filing": instance.obligation.name,
                "period": instance.period_start.strftime("%B %Y"),
            },
            recipients=to,
        )
        for instance in instances
    ]


def subject_access_requests_due(today: dt.date) -> list[Deadline]:
    """Requests for a copy of somebody's record, against the clock the Act sets.

    Thirty days, and an unanswered one goes on warning past it. The same rule as
    an undecided probation and an unfiled return: a deadline that has passed is
    a live problem and stays one.
    """
    from peopleos.apps.compliance.models import SubjectAccessRequest

    to = hr_recipients()
    return [
        Deadline(
            subject=request,
            kind=ExpiryKind.SUBJECT_ACCESS,
            expires_on=request.due_on,
            about=request.person.display_name,
            label=_("Request for a copy of their record"),
            recipients=to,
        )
        for request in SubjectAccessRequest.objects.outstanding().select_related("person").order_by("due_on")
    ]


#: Add a kind by adding a function here. Nothing below this line changes.
SOURCES = (
    documents_due,
    contract_ends_due,
    probation_ends_due,
    statutory_filings_due,
    subject_access_requests_due,
)


def collect(today: dt.date) -> list[Deadline]:
    return [deadline for source in SOURCES for deadline in source(today)]


# --- the engine -----------------------------------------------------------


def due_thresholds(expires_on: dt.date, today: dt.date, already: set[int]) -> list[int]:
    """Which warnings are owed today, most urgent first.

    "On or past", not "exactly on". A threshold whose day went by while nothing
    was running is still owed.
    """
    return sorted(
        days for days in thresholds() if days not in already and today >= expires_on - dt.timedelta(days=days)
    )


def send_expiry_alerts(*, today: dt.date | None = None, dry_run: bool = False) -> AlertRun:
    """Warn about everything that is owed a warning, once each.

    Safe to run every hour and safe to run twice in a minute: what has already
    been recorded is not sent again, and the database refuses a second row at the
    same threshold for the same kind even if two runs overlap.
    """
    today = today or timezone.localdate()
    run = AlertRun()

    for deadline in collect(today):
        run.considered += 1
        already = set(
            ExpiryAlert.objects.about(deadline.subject, deadline.kind).values_list("threshold_days", flat=True)
        )
        due = due_thresholds(deadline.expires_on, today, already)
        if not due:
            continue

        if not deadline.recipients:
            run.skipped_no_recipient += 1
            logger.warning("no recipient for an expiry alert kind=%s subject_id=%s", deadline.kind, deadline.subject.pk)
            continue

        if dry_run:
            run.emailed += 1
            run.sent.append((deadline, due[0]))
            continue

        if _warn(deadline=deadline, most_urgent=due[0], today=today):
            _record(deadline=deadline, due=due, emailed_threshold=due[0])
            run.emailed += 1
            run.recorded += len(due)
            run.sent.append((deadline, due[0]))
        else:
            run.failed += 1

    return run


def _warn(*, deadline: Deadline, most_urgent: int, today: dt.date) -> bool:
    """One email, for the nearest threshold that is owed.

    Not one per threshold. Something recorded a week before its deadline owes the
    sixty, thirty and seven day warnings all at once, and three emails about one
    thing is how somebody learns to filter the sender.
    """
    days_left = (deadline.expires_on - today).days
    subject = _("%(label)s for %(person)s — %(days)s days") % {
        "label": deadline.label,
        "person": deadline.about,
        "days": max(days_left, 0),
    }
    body = render_to_string(
        "documents/email/expiry_alert.txt",
        {"deadline": deadline, "days_left": days_left, "threshold": most_urgent},
    )
    try:
        send_mail(str(subject), body, None, list(deadline.recipients), fail_silently=False)
    except Exception:  # noqa: BLE001 - deliberately broad; a mail server is not our problem to solve
        # Nothing is recorded, so the next run tries again. Recording first and
        # emailing second would turn one unreachable mail server into a warning
        # that never arrives and looks, in the table, as though it did.
        logger.exception(
            "failed to send an expiry alert kind=%s subject_id=%s threshold=%s",
            deadline.kind,
            deadline.subject.pk,
            most_urgent,
        )
        return False
    return True


@transaction.atomic
def _record(*, deadline: Deadline, due: list[int], emailed_threshold: int) -> None:
    """Write a row for every threshold this covers, not only the one emailed.

    The further-out thresholds were overtaken before anything ran. Recording them
    stops them being warned about tomorrow as though they were news.
    """
    content_type = ContentType.objects.get_for_model(type(deadline.subject))
    to = ", ".join(deadline.recipients)[:254]
    ExpiryAlert.objects.bulk_create(
        [
            ExpiryAlert(
                content_type=content_type,
                object_id=deadline.subject.pk,
                kind=deadline.kind,
                threshold_days=days,
                expires_on=deadline.expires_on,
                sent_to=to if days == emailed_threshold else "",
                emailed=(days == emailed_threshold),
            )
            for days in due
        ],
        ignore_conflicts=True,
    )


def upcoming(*, today: dt.date | None = None, within_days: int = HORIZON_DAYS) -> list[Deadline]:
    """Everything falling due in the next so many days, soonest first.

    The same sources the alerts run from, so the page and the emails can never
    disagree about what is coming.
    """
    today = today or timezone.localdate()
    horizon = today + dt.timedelta(days=within_days)
    return sorted(
        (d for d in collect(today) if d.expires_on <= horizon),
        key=lambda d: (d.expires_on, d.about),
    )

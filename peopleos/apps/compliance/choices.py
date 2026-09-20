"""Constants for compliance."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class AcknowledgementSource(models.TextChoices):
    """How the record came to exist, which is not a detail.

    Somebody ticking a box for themselves and HR writing down that a signed
    paper copy exists are different facts about different acts. A record that
    cannot tell them apart claims more than it can support, and the place that
    matters is a hearing.
    """

    SELF = "SELF", _("they acknowledged it themselves")
    ON_BEHALF = "ON_BEHALF", _("recorded by somebody else, from evidence")


class Cadence(models.TextChoices):
    MONTHLY = "MONTHLY", _("every month")
    ANNUAL = "ANNUAL", _("every year")


class DeadlineRule(models.TextChoices):
    """How a due date is worked out from the period it covers.

    Four rules cover every filing the Group makes, and each one is a fact of
    Nigerian law rather than a Group preference - which is why they can be
    written down here, unlike a probation length.
    """

    DAY_OF_NEXT_MONTH = "DAY_OF_NEXT_MONTH", _("by a day of the following month")
    WORKING_DAYS_AFTER = "WORKING_DAYS_AFTER", _("within so many working days of the period ending")
    MONTHS_AFTER = "MONTHS_AFTER", _("within so many calendar months of the period ending")
    FIXED_DATE_NEXT_YEAR = "FIXED_DATE_NEXT_YEAR", _("by a fixed date in the following year")


class FilingStatus(models.TextChoices):
    DUE = "DUE", _("not filed")
    FILED = "FILED", _("filed")


class RecordType(models.TextChoices):
    """A kind of personal data the Group holds.

    Coarser than a model on purpose. "Leave" is one thing to a person asking how
    long their leave history is kept, and three tables to this codebase, and the
    answer they need is about the first. The mapping from models to these lives
    in ``retention.RECORD_TYPE_OF`` and is checked by a test, so a model added in
    a later stage cannot quietly escape the schedule.
    """

    STAFF_RECORD = "STAFF_RECORD", _("the staff record itself")
    EMPLOYMENT = "EMPLOYMENT", _("employment, pay and assignments")
    CHANGE_REQUEST = "CHANGE_REQUEST", _("requests to change a record")
    ACCOUNT = "ACCOUNT", _("accounts and access")
    ACCESS_LOG = "ACCESS_LOG", _("the log of who read what")
    DOCUMENT = "DOCUMENT", _("documents in the vault")
    LEAVE = "LEAVE", _("leave requests and balances")
    CHECKLIST = "CHECKLIST", _("joining and leaving checklists")
    PROBATION = "PROBATION", _("probation standards and decisions")
    EXIT_INTERVIEW = "EXIT_INTERVIEW", _("exit interviews")
    ASSET_ISSUE = "ASSET_ISSUE", _("equipment issued to somebody")
    ACKNOWLEDGEMENT = "ACKNOWLEDGEMENT", _("policy acknowledgements")
    STATUTORY_FILING = "STATUTORY_FILING", _("who filed a statutory return")
    SUBJECT_ACCESS = "SUBJECT_ACCESS", _("requests to see a record")
    BREACH = "BREACH", _("the data breach register")


class LawfulBasis(models.TextChoices):
    """Why the Group is allowed to hold it at all.

    Section 25 of the Nigeria Data Protection Act 2023. Recorded per record type
    because the Act requires it and because the answer differs: a bank account is
    held to perform the contract, PAYE details because the law says so, and a
    photograph on an ID card because somebody agreed to it.

    **Which one applies to what is a legal judgement, not a technical one.**
    Every row starts blank.
    """

    CONSENT = "CONSENT", _("they consented")
    CONTRACT = "CONTRACT", _("performing the contract of employment")
    LEGAL_OBLIGATION = "LEGAL_OBLIGATION", _("a legal obligation on the Group")
    VITAL_INTERESTS = "VITAL_INTERESTS", _("somebody's vital interests")
    PUBLIC_INTEREST = "PUBLIC_INTEREST", _("a task in the public interest")
    LEGITIMATE_INTERESTS = "LEGITIMATE_INTERESTS", _("the Group's legitimate interests")


class BreachCategory(models.TextChoices):
    """What kind of personal data was exposed.

    What the regulator asks first, and what decides whether the people affected
    have to be told. A leaked phone list and a leaked set of bank details are
    not the same event however similar the cause.
    """

    CONTACT = "CONTACT", _("contact details")
    IDENTITY = "IDENTITY", _("identity documents or numbers")
    BANK = "BANK", _("bank or payment details")
    PAY = "PAY", _("pay and salary")
    HEALTH = "HEALTH", _("health or medical")
    DISCIPLINARY = "DISCIPLINARY", _("disciplinary or grievance")
    CREDENTIALS = "CREDENTIALS", _("passwords or access credentials")
    OTHER = "OTHER", _("something else")

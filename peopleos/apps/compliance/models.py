"""Policies, and what they said at the time.

The question asked in a dispute is **what the policy said in March**, not what it
says now. A single model with an editable file answers only the second, and
answers it in a way that looks authoritative - which is worse than not answering
at all.

So a ``Policy`` is a name that survives rewrites and a ``PolicyVersion`` is what
was actually in force over a period. Publishing a new version closes the old one
the day before; nothing is replaced and nothing is overwritten.

**A policy file is deliberately not a ``Document``.** Every row in the vault is
filed against a person and takes its visibility from that person. A policy has no
person to follow, and making ``Document.person`` nullable to accommodate one
would put a hole in the middle of the rule that keeps personal files private.
"""

import datetime as dt

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.compliance.choices import (
    AcknowledgementSource,
    BreachCategory,
    Cadence,
    DeadlineRule,
    FilingStatus,
    LawfulBasis,
    RecordType,
)
from peopleos.apps.compliance.storage import receipt_upload_to, upload_to
from peopleos.apps.documents.choices import RetentionBasis
from peopleos.apps.people.choices import ContractType
from peopleos.lib.models import ProjectBaseModel
from peopleos.lib.models.effective import EffectiveDatedModel


class PolicyQuerySet(models.QuerySet):
    def active(self) -> "PolicyQuerySet":
        return self.filter(is_active=True)

    def published(self) -> "PolicyQuerySet":
        """Policies that have at least one version.

        ``Exists`` rather than ``filter(versions__isnull=False)``: the second
        turns the join into a LEFT OUTER JOIN and matches policies with no
        versions at all, which is the opposite of what it says.
        """
        return self.filter(models.Exists(PolicyVersion.objects.filter(policy=models.OuterRef("pk"))))


class Policy(ProjectBaseModel):
    """A named thing that persists across rewrites.

    "Disciplinary procedure" is one policy however many times it is rewritten.
    Somebody asking whether they breached it needs the version that was in force
    when they did, and that question only has an answer if the name outlives the
    file.
    """

    name = models.CharField(max_length=160, unique=True, verbose_name=_("name"))
    reference = models.CharField(
        max_length=40,
        blank=True,
        verbose_name=_("reference"),
        help_text=_("Whatever HR calls it on paper, if anything. HR-03, or blank."),
    )
    description = models.CharField(max_length=255, blank=True, verbose_name=_("what it covers"))
    applies_to = ArrayField(
        models.CharField(max_length=20, choices=ContractType.choices),
        default=list,
        blank=True,
        verbose_name=_("applies to contract types"),
        help_text=_("Leave empty to apply to everybody. The same shape as a document type."),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire a policy rather than removing it. Versions already published stay readable."),
    )

    objects = PolicyQuerySet.as_manager()

    class Meta:
        verbose_name = _("policy")
        verbose_name_plural = _("policies")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        """Somebody was disciplined under it. That does not stop being true."""
        return False

    def current_version(self, on: dt.date | None = None) -> "PolicyVersion | None":
        """What was in force on a given day, or today.

        A method rather than a flag. A boolean gets out of step the first time
        somebody publishes a version dated last month, and the answer it gives
        then is wrong in the one situation the model exists for.
        """
        from django.utils import timezone

        return self.versions.as_of(on or timezone.localdate()).first()


class PolicyVersion(EffectiveDatedModel):
    """One version of one policy, in force over a period.

    ``effective_to`` is inclusive, the same as everywhere else in this codebase:
    the outgoing version ends the day before the incoming one begins, so no date
    falls in both and none falls in neither.
    """

    policy = models.ForeignKey(Policy, on_delete=models.PROTECT, related_name="versions", verbose_name=_("policy"))
    label = models.CharField(
        max_length=40,
        verbose_name=_("version"),
        help_text=_(
            "Whatever HR's convention is. 1.0, 2026-09, Third edition. Called "
            "``label`` and not ``version`` because every model in this codebase "
            "already has a ``version`` - the optimistic-locking counter on "
            "ProjectBaseModel - and shadowing it silently breaks concurrent-write "
            "protection on this model."
        ),
    )
    file = models.FileField(upload_to=upload_to, max_length=255, verbose_name=_("file"))
    original_filename = models.CharField(
        max_length=255,
        verbose_name=_("original filename"),
        help_text=_("What it was called when it was uploaded. Shown, never used as a path."),
    )
    content_type = models.CharField(max_length=100, verbose_name=_("content type"))
    size_bytes = models.PositiveIntegerField(verbose_name=_("size in bytes"))
    checksum = models.CharField(
        max_length=64,
        verbose_name=_("SHA-256 checksum"),
        help_text=_("Taken at upload. How the file is shown to be the one that was published."),
    )
    summary_of_changes = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("what changed"),
        help_text=_(
            "Shown to people when a new version asks for their acknowledgement. "
            "Nobody re-reads forty pages to find the paragraph that moved."
        ),
    )

    immutable_fields = ("policy", "label", "effective_from", "checksum")

    class Meta:
        verbose_name = _("policy version")
        verbose_name_plural = _("policy versions")
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(fields=["policy", "label"], name="one_version_label_per_policy"),
            models.CheckConstraint(
                condition=models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=models.F("effective_from")),
                name="policy_version_ends_after_it_starts",
            ),
        ]

    def __str__(self) -> str:
        """No filename: a filename is a display string, not an identifier, and
        this reaches the admin and the logs."""
        return f"{self.policy.name} {self.label}"

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.superseded_by_id and self.superseded_by_id == self.pk:
            raise ValidationError({"superseded_by": _("A version cannot supersede itself.")})


class AcknowledgementQuerySet(models.QuerySet):
    def visible_to(self, user) -> "AcknowledgementQuerySet":
        """Never more visible than the person it is about.

        Whether somebody may read acknowledgements at all is a permission; whose
        is this. An employee sees their own, a team lead their team's, HR
        everybody's - the same scope the register uses, because it is the same
        question.
        """
        from peopleos.apps.people.models import Person

        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(person__in=Person.objects.visible_to(user))


class Acknowledgement(ProjectBaseModel):
    """This person, this **version**, this moment.

    The version and not the policy. Somebody who agreed to the March wording has
    not agreed to the September one, and a record that cannot tell those apart is
    worth nothing in the hearing it exists for.

    **What this does and does not prove.** It records that somebody said they had
    read a particular file, on a particular day, with that file's checksum
    reachable through the version it names. It does not prove they read it, and
    no software can. What it can do - and does - is put the document one click
    away at the moment of acknowledging, and refuse to let anybody tick it for
    somebody else without saying so on the face of the record.
    """

    person = models.ForeignKey(
        "people.Person", on_delete=models.PROTECT, related_name="acknowledgements", verbose_name=_("person")
    )
    policy_version = models.ForeignKey(
        PolicyVersion, on_delete=models.PROTECT, related_name="acknowledgements", verbose_name=_("version")
    )
    acknowledged_at = models.DateTimeField(verbose_name=_("acknowledged"))
    source = models.CharField(
        max_length=12,
        choices=AcknowledgementSource.choices,
        default=AcknowledgementSource.SELF,
        verbose_name=_("how it was recorded"),
    )
    recorded_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="acknowledgements_recorded",
        verbose_name=_("recorded by"),
        help_text=_("Set only where somebody else entered it. Empty means they did it themselves."),
    )
    evidence = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("evidence"),
        help_text=_("What the record rests on. “Signed paper copy in her file, dated 3 March.”"),
    )

    immutable_fields = ("person", "policy_version", "acknowledged_at", "source", "recorded_by")

    objects = AcknowledgementQuerySet.as_manager()

    class Meta:
        verbose_name = _("acknowledgement")
        verbose_name_plural = _("acknowledgements")
        ordering = ["-acknowledged_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["person", "policy_version"], name="one_acknowledgement_per_person_per_version"
            ),
        ]
        indexes = [models.Index(fields=["policy_version", "person"], name="acknowledgement_version_idx")]
        permissions = [
            # Distinct from add_acknowledgement, which is what somebody holds to
            # acknowledge for themselves. Writing down that a colleague agreed to
            # something is a different act and should need a different grant.
            ("record_acknowledgement_for_others", _("Can record an acknowledgement on somebody's behalf")),
        ]

    def __str__(self) -> str:
        """No name: this reaches logs, and who has acknowledged which policy is
        not a log line's business."""
        return f"acknowledged {self.acknowledged_at:%Y-%m-%d}"

    def can_be_deleted(self) -> bool:
        """Somebody who acknowledged and later disputes it is precisely when the
        row matters."""
        return False

    def clean(self) -> None:
        super().clean()
        if self.source == AcknowledgementSource.ON_BEHALF and not self.evidence:
            raise ValidationError(
                {
                    "evidence": _(
                        "Say what the record rests on. An entry on somebody's behalf with no "
                        "evidence behind it is somebody's memory written down as a fact."
                    )
                }
            )

    @property
    def was_recorded_by_somebody_else(self) -> bool:
        return self.source == AcknowledgementSource.ON_BEHALF


class StatutoryObligation(ProjectBaseModel):
    """A kind of filing the Group owes somebody outside it.

    Configuration, not code. The deadlines are facts of Nigerian law and are
    seeded, but which of them the Group actually carries, and whether a new one
    arrives next year, is HR and Finance's to say without a release.
    """

    name = models.CharField(max_length=120, unique=True, verbose_name=_("filing"))
    authority = models.CharField(
        max_length=120,
        blank=True,
        verbose_name=_("filed with"),
        help_text=_("FCT-IRS, PenCom, the Federal Mortgage Bank, NSITF, ITF, NDPC."),
    )
    cadence = models.CharField(max_length=10, choices=Cadence.choices, verbose_name=_("how often"))
    rule = models.CharField(max_length=24, choices=DeadlineRule.choices, verbose_name=_("deadline rule"))
    rule_value = models.PositiveSmallIntegerField(
        verbose_name=_("deadline value"),
        help_text=_("The day of the month, the number of working days, or the number of months."),
    )
    rule_month = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name=_("deadline month"),
        help_text=_("Only for a fixed date in the following year. 4 for 1 April."),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire an obligation rather than removing it. Filings already recorded stay."),
    )

    class Meta:
        verbose_name = _("statutory obligation")
        verbose_name_plural = _("statutory obligations")
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(rule=DeadlineRule.FIXED_DATE_NEXT_YEAR) | models.Q(rule_month__isnull=False),
                name="fixed_date_needs_a_month",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        return False


class ObligationInstanceQuerySet(models.QuerySet):
    def outstanding(self) -> "ObligationInstanceQuerySet":
        return self.filter(status=FilingStatus.DUE)

    def overdue(self, on: dt.date) -> "ObligationInstanceQuerySet":
        """Past the deadline and still not filed.

        These do not age off. One nobody filed in March is still unfiled in
        September, and a page that stops showing it has hidden the problem
        rather than solved it.
        """
        return self.outstanding().filter(due_on__lt=on)

    def visible_to(self, user) -> "ObligationInstanceQuerySet":
        """Scoped by the entity that owes the filing.

        Not by a person - there isn't one. Somebody who may not see a company
        has no business reading what it has and has not filed.
        """
        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(entity_id__in=user.accessible_entity_ids())


class ObligationInstance(ProjectBaseModel):
    """One filing, for one entity, for one period.

    **Three of everything.** CISD, GX Media House and Switch each file
    separately, so a register that reported at group level would say "done" when
    one entity had filed and two had not. Every instance belongs to exactly one
    legal employer.

    ``owner`` is nullable and blank on every seeded row, deliberately: who files
    each of these, per entity, is a fact about the Group that nobody has stated
    yet. A name invented here would be read as an answer.
    """

    obligation = models.ForeignKey(
        StatutoryObligation, on_delete=models.PROTECT, related_name="instances", verbose_name=_("filing")
    )
    entity = models.ForeignKey(
        "core.Entity", on_delete=models.PROTECT, related_name="obligations", verbose_name=_("entity")
    )
    period_start = models.DateField(verbose_name=_("period from"))
    period_end = models.DateField(verbose_name=_("period to"))
    due_on = models.DateField(verbose_name=_("due"))
    owner = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="statutory_filings",
        verbose_name=_("who files it"),
        help_text=_("Empty until somebody says. Nobody has been guessed at."),
    )
    status = models.CharField(
        max_length=10, choices=FilingStatus.choices, default=FilingStatus.DUE, verbose_name=_("status")
    )
    filed_on = models.DateField(null=True, blank=True, verbose_name=_("filed on"))
    reference = models.CharField(
        max_length=80, blank=True, verbose_name=_("reference"), help_text=_("Whatever the receipt calls itself.")
    )
    note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    receipt = models.FileField(upload_to=receipt_upload_to, max_length=255, blank=True, verbose_name=_("receipt"))
    receipt_filename = models.CharField(max_length=255, blank=True, verbose_name=_("original filename"))
    receipt_content_type = models.CharField(max_length=100, blank=True, verbose_name=_("content type"))
    receipt_size_bytes = models.PositiveIntegerField(null=True, blank=True, verbose_name=_("size in bytes"))
    receipt_checksum = models.CharField(max_length=64, blank=True, verbose_name=_("SHA-256 checksum"))

    immutable_fields = ("obligation", "entity", "period_start", "period_end")

    objects = ObligationInstanceQuerySet.as_manager()

    class Meta:
        verbose_name = _("statutory filing")
        verbose_name_plural = _("statutory filings")
        ordering = ["due_on", "entity__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["obligation", "entity", "period_start"], name="one_filing_per_entity_per_period"
            ),
            models.CheckConstraint(
                condition=models.Q(period_end__gte=models.F("period_start")), name="filing_period_ends_after_it_starts"
            ),
        ]
        indexes = [models.Index(fields=["status", "due_on"], name="filing_due_idx")]

    def __str__(self) -> str:
        return f"{self.obligation.name} {self.period_start:%Y-%m} ({self.entity.code})"

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.status == FilingStatus.FILED and not self.filed_on:
            raise ValidationError({"filed_on": _("Say when it was filed.")})

    @property
    def is_evidenced(self) -> bool:
        """Whether there is a receipt behind the claim.

        A filing marked done with nothing attached is a claim, not evidence -
        the same shape as a probation decision with no letter. It is recorded
        when it happens and stays visibly incomplete until the receipt arrives.
        """
        return bool(self.receipt)

    def is_overdue(self, on: dt.date) -> bool:
        return self.status == FilingStatus.DUE and self.due_on < on

    def days_overdue(self, on: dt.date) -> int:
        return max((on - self.due_on).days, 0) if self.is_overdue(on) else 0


class RetentionRule(ProjectBaseModel):
    """How long one kind of personal data is kept, and why it is held at all.

    Two things on one row, deliberately. The Act wants a record of processing
    activities - what is held, for what purpose, on what lawful basis - and a
    retention schedule. They are the same list looked at twice, and keeping them
    apart would mean two lists that drift.

    **Every field that is a judgement starts empty, and stays empty until
    somebody qualified says otherwise.** Six years and seven years are both
    ordinary for employment records, and a file destroyed a year early is not a
    tidy-up: it is evidence the Group no longer has in a dispute it did not know
    was coming. There is no default and there must not be one.
    """

    record_type = models.CharField(
        max_length=20, choices=RecordType.choices, unique=True, verbose_name=_("kind of record")
    )
    purpose = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("why it is held"),
        help_text=_("In a sentence somebody outside HR would understand."),
    )
    lawful_basis = models.CharField(
        max_length=24, choices=LawfulBasis.choices, blank=True, verbose_name=_("lawful basis")
    )
    basis = models.CharField(
        max_length=20,
        choices=RetentionBasis.choices,
        blank=True,
        verbose_name=_("the clock starts"),
        help_text=_("Seven years after issue and seven years after somebody leaves are different dates."),
    )
    years = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name=_("kept for (years)"),
        help_text=_("Empty means nobody has said. It does not mean forever, and it does not mean zero."),
    )
    authority = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("what that rests on"),
        help_text=_("The statute, the contract clause or the advice this period comes from."),
    )

    immutable_fields = ("record_type",)

    class Meta:
        verbose_name = _("retention rule")
        verbose_name_plural = _("retention rules")
        ordering = ["record_type"]

    def __str__(self) -> str:
        return self.get_record_type_display()

    def can_be_deleted(self) -> bool:
        """The schedule is the list of what the Group holds. Removing a row
        does not stop it holding the thing."""
        return False

    def clean(self) -> None:
        super().clean()
        if self.years is not None and not self.basis:
            raise ValidationError(
                {"basis": _("Say when the clock starts. A number of years with no starting point is not a rule.")}
            )

    @property
    def is_answered(self) -> bool:
        """Whether somebody has actually said how long this is kept."""
        return self.years is not None and bool(self.basis)


class SubjectAccessRequestQuerySet(models.QuerySet):
    def outstanding(self) -> "SubjectAccessRequestQuerySet":
        return self.filter(answered_on__isnull=True)

    def overdue(self, on: dt.date) -> "SubjectAccessRequestQuerySet":
        """Past the thirty days the Act allows and still unanswered.

        These do not age off, for the same reason an undecided probation does
        not: one nobody answered in March is still unanswered in September.
        """
        return self.outstanding().filter(due_on__lt=on)

    def visible_to(self, user) -> "SubjectAccessRequestQuerySet":
        from peopleos.apps.people.models import Person

        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(person__in=Person.objects.visible_to(user))


class SubjectAccessRequest(ProjectBaseModel):
    """Somebody asking for everything held about them.

    **The request is itself personal data**, so it appears on the retention
    schedule and in the export it produces. That is not a curiosity: a person
    asking what is held about them is entitled to know that they asked, and when
    the Group answered.

    Thirty days is what the Act allows. It is stored rather than worked out on
    the fly so that a change to the law later does not silently re-date every
    request already made.
    """

    #: What the Nigeria Data Protection Act 2023 allows for a response.
    DAYS_ALLOWED = 30

    person = models.ForeignKey(
        "people.Person", on_delete=models.PROTECT, related_name="access_requests", verbose_name=_("about")
    )
    requested_on = models.DateField(verbose_name=_("asked on"))
    due_on = models.DateField(verbose_name=_("due"))
    how_it_arrived = models.CharField(
        max_length=160,
        blank=True,
        verbose_name=_("how it arrived"),
        help_text=_("In person, by email, through a solicitor. Part of the record of having received it."),
    )
    answered_on = models.DateField(null=True, blank=True, verbose_name=_("answered on"))
    note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    immutable_fields = ("person", "requested_on", "due_on")

    objects = SubjectAccessRequestQuerySet.as_manager()

    class Meta:
        verbose_name = _("subject access request")
        verbose_name_plural = _("subject access requests")
        ordering = ["-requested_on"]
        indexes = [models.Index(fields=["answered_on", "due_on"], name="sar_due_idx")]

    def __str__(self) -> str:
        """No name: this reaches logs, and the fact that a named person asked
        what is held about them is not a log line's business."""
        return f"asked {self.requested_on}"

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.answered_on and self.answered_on < self.requested_on:
            raise ValidationError({"answered_on": _("It cannot be answered before it was asked.")})

    @property
    def is_answered(self) -> bool:
        return self.answered_on is not None

    def days_late(self, on: dt.date) -> int:
        if self.is_answered or self.due_on >= on:
            return 0
        return (on - self.due_on).days


class BreachQuerySet(models.QuerySet):
    def open(self) -> "BreachQuerySet":
        return self.filter(closed_at__isnull=True)

    def awaiting_notification(self) -> "BreachQuerySet":
        """Not yet notified to the regulator, and no reason recorded for not.

        Two ways to be finished with this: tell them, or write down why you did
        not. An empty pair is the state that matters.
        """
        return self.filter(regulator_notified_at__isnull=True, regulator_not_notified_reason="")


class Breach(ProjectBaseModel):
    """A personal data breach, and what was done about it.

    **Small and almost entirely unused, which is the point.** A register built
    after the first breach is one written under pressure by somebody guessing
    what should have been recorded - and guessing in the week a regulator is
    asking.

    The seventy-two hours run **from discovery**, not from when it happened.
    That is what the Act says and it is also the only workable reading: nobody
    knows when a breach occurred until they have looked, and a clock that starts
    at a time discovered afterwards has often already run out.

    The deadline is stored rather than worked out on the fly. A change to the
    law later must not silently re-date every breach already recorded.
    """

    #: What the Nigeria Data Protection Act 2023 allows before the regulator is told.
    HOURS_ALLOWED = 72

    reference = models.CharField(
        max_length=40,
        unique=True,
        verbose_name=_("reference"),
        help_text=_("Whatever it is called in the correspondence about it."),
    )
    discovered_at = models.DateTimeField(
        verbose_name=_("discovered"),
        help_text=_("When somebody here first knew. The seventy-two hours run from this."),
    )
    notify_by = models.DateTimeField(verbose_name=_("tell the regulator by"))
    occurred_on = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("happened on"),
        help_text=_("If it is known. Often it is not, and guessing here would be worse than leaving it."),
    )
    what_happened = models.TextField(
        verbose_name=_("what happened"), help_text=_("Plainly, as it would be explained to the people affected.")
    )
    categories = ArrayField(
        models.CharField(max_length=16, choices=BreachCategory.choices),
        default=list,
        verbose_name=_("what data"),
    )
    people_affected = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("how many people"),
        help_text=_("Empty while it is unknown. Nobody is named here - see the note on the model."),
    )

    regulator_notified_at = models.DateTimeField(null=True, blank=True, verbose_name=_("regulator told"))
    regulator_reference = models.CharField(max_length=80, blank=True, verbose_name=_("their reference"))
    regulator_not_notified_reason = models.TextField(
        blank=True,
        verbose_name=_("why the regulator was not told"),
        help_text=_("The Act allows this where there is no real risk. The reasoning is the record."),
    )

    subjects_notified_at = models.DateTimeField(null=True, blank=True, verbose_name=_("people told"))
    subjects_not_notified_reason = models.TextField(blank=True, verbose_name=_("why the people affected were not told"))

    action_taken = models.TextField(blank=True, verbose_name=_("what was done about it"))
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name=_("closed"))
    closed_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="breaches_closed",
        verbose_name=_("closed by"),
    )

    # Nobody is named on a breach. The count is what the regulator asks for, and
    # a register that lists the individuals affected is itself a concentration
    # of exactly the data that leaked.
    immutable_fields = ("reference", "discovered_at", "notify_by")

    objects = BreachQuerySet.as_manager()

    class Meta:
        verbose_name = _("data breach")
        verbose_name_plural = _("data breaches")
        ordering = ["-discovered_at"]
        indexes = [models.Index(fields=["closed_at", "notify_by"], name="breach_open_idx")]

    def __str__(self) -> str:
        """The reference and nothing else. This reaches logs, and what leaked is
        not a log line's business."""
        return self.reference

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.closed_at and not self.action_taken.strip():
            raise ValidationError(
                {"action_taken": _("Say what was done about it. A breach closed with nothing recorded is not closed.")}
            )
        if self.occurred_on and self.occurred_on > self.discovered_at.date():
            raise ValidationError({"occurred_on": _("It cannot have happened after it was discovered.")})

    @property
    def is_closed(self) -> bool:
        return self.closed_at is not None

    @property
    def regulator_is_settled(self) -> bool:
        """Told, or a reason written down for not telling them."""
        return self.regulator_notified_at is not None or bool(self.regulator_not_notified_reason.strip())

    def notification_is_late(self, now) -> bool:
        return not self.regulator_is_settled and now > self.notify_by


class BreachNote(ProjectBaseModel):
    """One thing learned or done, on the day it was.

    A breach record changes as the facts arrive - how many people, what exactly
    went, whether it was contained. Editing the description each time would
    rewrite the history of the investigation, which is precisely what a
    regulator is reading it for. So the description stays and the trail is
    added to.
    """

    breach = models.ForeignKey(Breach, on_delete=models.PROTECT, related_name="notes", verbose_name=_("breach"))
    noted_at = models.DateTimeField(verbose_name=_("when"))
    noted_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="breach_notes",
        verbose_name=_("by"),
    )
    note = models.TextField(verbose_name=_("what was learned or done"))

    immutable_fields = ("breach", "noted_at", "noted_by", "note")

    class Meta:
        verbose_name = _("breach note")
        verbose_name_plural = _("breach notes")
        ordering = ["noted_at"]

    def __str__(self) -> str:
        return f"note {self.noted_at:%Y-%m-%d}"

    def can_be_deleted(self) -> bool:
        return False

"""The person record.

The first of the three layers in ``docs/01-ARCHITECTURE.md`` section 2. A
``Person`` is one human being, for life - the row survives every change of job,
contract and entity. Employment and Assignment sit above it in Steps 2.2 and 2.3.

The sensitive parts are separate models rather than extra columns, and that is
the load-bearing decision here. "A team lead may see the person but not their
pay" is otherwise field-level permission logic scattered through every template;
as separate models it is one absent row in the permission table. The same
reasoning splits bank details from statutory identifiers: Finance needs an
account number to run payroll and has no business in anyone's personal file.
"""

from __future__ import annotations

import datetime as dt

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.core.choices import NigerianState
from peopleos.apps.core.validators import validate_legal_employer
from peopleos.apps.people.choices import ContactPreference, ContractType, Gender
from peopleos.apps.people.validators import validate_nin, validate_phone, validate_rsa_pin, validate_tin
from peopleos.lib.models import ProjectBaseModel, ProjectModelManager
from peopleos.lib.models.effective import EffectiveDatedModel


class PersonQuerySet(models.QuerySet):
    def active(self) -> "PersonQuerySet":
        return self.filter(is_active=True)

    def visible_to(self, user) -> "PersonQuerySet":
        """Which person records this user may see.

        Scope, not permission. Holding ``people.view_person`` says a user may
        look at person records in principle; this says whose.

        Three different rules, because the roles mean different things:

        * HR and the Executive Director see everyone currently assigned to an
          entity they have access to, plus anyone not yet assigned anywhere -
          somebody being added to the register must not be invisible to the
          person adding them.
        * A team lead sees themselves and their direct reports. Their scope
          follows the reporting line rather than the entity, because reporting
          lines cross entities: four do on the current roster.
        * Everyone else sees themselves.
        """
        from peopleos.apps.accounts.roles import EXECUTIVE_DIRECTOR, HR

        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()

        if user.role in {HR, EXECUTIVE_DIRECTOR}:
            entity_ids = user.accessible_entity_ids()
            return self.filter(
                models.Q(assignments__entity_id__in=entity_ids, assignments__effective_to__isnull=True)
                | models.Q(assignments__isnull=True)
            ).distinct()

        own = models.Q(user=user)
        if user.role == "TEAM_LEAD":
            # Direct reports, via the reporting line on their current assignment.
            return self.filter(
                own | models.Q(assignments__reports_to__user=user, assignments__effective_to__isnull=True)
            ).distinct()
        return self.filter(own)


class PersonManager(ProjectModelManager.from_queryset(PersonQuerySet)):  # type: ignore[misc]
    pass


class Person(ProjectBaseModel):
    """One human being, for life."""

    user = models.OneToOneField(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="person",
        verbose_name=_("login account"),
        help_text=_("Not everyone on the register needs a login - interns often do not."),
    )
    legal_name = models.CharField(
        max_length=200,
        verbose_name=_("legal name"),
        help_text=_("Exactly as it appears on official documents. Used on contracts and returns."),
    )
    preferred_name = models.CharField(
        max_length=200,
        blank=True,
        verbose_name=_("preferred name"),
        help_text=_("What this person is actually called. Shown throughout the system."),
    )
    date_of_birth = models.DateField(null=True, blank=True, verbose_name=_("date of birth"))
    gender = models.CharField(
        max_length=1,
        choices=Gender.choices,
        default=Gender.PREFER_NOT_TO_SAY,
        verbose_name=_("gender"),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("on the register"),
        help_text=_("Cleared when someone leaves. Records are never deleted."),
    )

    objects = PersonManager()

    class Meta:
        verbose_name = _("person")
        verbose_name_plural = _("people")
        ordering = ["legal_name"]

    def __str__(self) -> str:
        return self.display_name

    @property
    def display_name(self) -> str:
        """What to call this person on screen."""
        return self.preferred_name or self.legal_name

    def age_on(self, when: dt.date | None = None) -> int | None:
        """Age in whole years, or None if we do not hold a date of birth."""
        if self.date_of_birth is None:
            return None
        when = when or dt.date.today()
        had_birthday = (when.month, when.day) >= (self.date_of_birth.month, self.date_of_birth.day)
        return when.year - self.date_of_birth.year - (0 if had_birthday else 1)


class StatutoryIdentity(ProjectBaseModel):
    """The numbers the state needs, and the state that collects them.

    Separate from ``Person`` so that access to a colleague's name and job title
    does not carry access to their national identity number.
    """

    person = models.OneToOneField(
        Person,
        on_delete=models.CASCADE,
        related_name="statutory_identity",
        verbose_name=_("person"),
    )
    nin = models.CharField(
        max_length=11,
        blank=True,
        validators=[validate_nin],
        verbose_name=_("NIN"),
        help_text=_("National Identity Number - eleven digits."),
    )
    tin = models.CharField(
        max_length=20,
        blank=True,
        validators=[validate_tin],
        verbose_name=_("TIN"),
        help_text=_("Tax Identification Number. Required for PAYE under the Tax Administration Act."),
    )
    state_of_residence = models.CharField(
        max_length=2,
        blank=True,
        choices=NigerianState.choices,
        verbose_name=_("state of residence"),
        help_text=_(
            "Where this person lives. PAYE is remitted to the internal revenue service of "
            "this state, not the one the employer is registered in."
        ),
    )
    pfa_name = models.CharField(max_length=120, blank=True, verbose_name=_("pension fund administrator"))
    rsa_pin = models.CharField(
        max_length=15,
        blank=True,
        validators=[validate_rsa_pin],
        verbose_name=_("RSA PIN"),
        help_text=_("Retirement Savings Account PIN - PEN followed by twelve digits."),
    )
    nhf_number = models.CharField(max_length=30, blank=True, verbose_name=_("NHF number"))

    class Meta:
        verbose_name = _("statutory identity")
        verbose_name_plural = _("statutory identities")
        constraints = [
            models.UniqueConstraint(fields=["nin"], condition=~models.Q(nin=""), name="unique_nin_when_present"),
            models.UniqueConstraint(fields=["tin"], condition=~models.Q(tin=""), name="unique_tin_when_present"),
        ]

    def __str__(self) -> str:
        return f"Statutory identity for {self.person}"


class BankAccount(ProjectBaseModel):
    """Where salary is paid.

    Its own model, not a section of ``StatutoryIdentity``, because the people who
    need it are not the people who need that. Finance runs payroll and must see
    an account number; it is deliberately excluded from personal files.
    """

    person = models.OneToOneField(
        Person, on_delete=models.CASCADE, related_name="bank_account", verbose_name=_("person")
    )
    bank_name = models.CharField(max_length=120, blank=True, verbose_name=_("bank"))
    account_name = models.CharField(max_length=200, blank=True, verbose_name=_("account name"))
    account_number = models.CharField(max_length=10, blank=True, verbose_name=_("account number"))

    class Meta:
        verbose_name = _("bank account")

    def __str__(self) -> str:
        return f"Bank account for {self.person}"


class ContactDetail(ProjectBaseModel):
    """How to reach someone, and where they live."""

    person = models.OneToOneField(
        Person, on_delete=models.CASCADE, related_name="contact_detail", verbose_name=_("person")
    )
    personal_email = models.EmailField(blank=True, verbose_name=_("personal email"))
    phone = models.CharField(max_length=25, blank=True, validators=[validate_phone], verbose_name=_("phone"))
    alternative_phone = models.CharField(
        max_length=25, blank=True, validators=[validate_phone], verbose_name=_("alternative phone")
    )
    residential_address = models.TextField(blank=True, verbose_name=_("residential address"))
    preferred_contact = models.CharField(
        max_length=10,
        blank=True,
        choices=ContactPreference.choices,
        verbose_name=_("preferred way to be contacted"),
    )

    class Meta:
        verbose_name = _("contact detail")

    def __str__(self) -> str:
        return f"Contact details for {self.person}"


class NextOfKin(ProjectBaseModel):
    """Who to call. More than one may be recorded."""

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="next_of_kin", verbose_name=_("person"))
    full_name = models.CharField(max_length=200, verbose_name=_("full name"))
    relationship = models.CharField(max_length=60, verbose_name=_("relationship"))
    phone = models.CharField(max_length=25, validators=[validate_phone], verbose_name=_("phone"))
    alternative_phone = models.CharField(
        max_length=25, blank=True, validators=[validate_phone], verbose_name=_("alternative phone")
    )
    email = models.EmailField(blank=True, verbose_name=_("email"))
    address = models.TextField(blank=True, verbose_name=_("address"))
    is_primary = models.BooleanField(default=False, verbose_name=_("primary contact"))

    class Meta:
        verbose_name = _("next of kin")
        verbose_name_plural = _("next of kin")
        ordering = ["-is_primary", "full_name"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.relationship})"


class EmploymentQuerySet(models.QuerySet):
    def current(self) -> "EmploymentQuerySet":
        """Employments that have not ended."""
        return self.filter(end_date__isnull=True)

    def visible_to(self, user) -> "EmploymentQuerySet":
        """Follows the visibility of the person it belongs to."""
        return self.filter(person__in=Person.objects.visible_to(user))


class Employment(ProjectBaseModel):
    """The legal relationship between one person and one employer.

    A person may hold several over a lifetime - a rehire, or an intern becoming
    staff - but only one at a time. That is enforced in the database rather than
    only in the service, because two overlapping employments would quietly
    double someone in every headcount and every payroll run.

    ``employer`` may only be an entity that actually employs people. Greenswitch
    Group is not one.
    """

    immutable_fields = ("person", "employer", "start_date")

    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="employments", verbose_name=_("person"))
    employer = models.ForeignKey(
        "core.Entity",
        on_delete=models.PROTECT,
        related_name="employments",
        validators=[validate_legal_employer],
        verbose_name=_("employer"),
        help_text=_("Only entities that employ staff and file their own returns."),
    )
    contract_type = models.CharField(max_length=20, choices=ContractType.choices, verbose_name=_("contract type"))
    start_date = models.DateField(verbose_name=_("start date"))
    end_date = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("end date"),
        help_text=_("Blank while the employment is current. Set on leaving; nothing is deleted."),
    )
    end_reason = models.CharField(max_length=200, blank=True, verbose_name=_("reason for leaving"))
    probation_end_date = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("probation ends"),
        help_text=_(
            "What was agreed at the start, and it stays that. Where a contract provides "
            "for an extension the live date moves on Probation.ends_on instead, so this "
            "keeps saying what the person was originally told."
        ),
    )
    notice_period_days = models.PositiveIntegerField(default=0, verbose_name=_("notice period (days)"))

    objects = EmploymentQuerySet.as_manager()

    class Meta:
        verbose_name = _("employment")
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["person"],
                condition=models.Q(end_date__isnull=True),
                name="one_current_employment_per_person",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")),
                name="employment_ends_on_or_after_it_starts",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.person} at {self.employer}"

    @property
    def is_current(self) -> bool:
        return self.end_date is None

    @property
    def is_fixed_term(self) -> bool:
        from peopleos.apps.people.choices import FIXED_TERM_TYPES

        return self.contract_type in FIXED_TERM_TYPES

    def salary_on(self, when: dt.date | None = None):
        """The salary record in force on a date, or None."""
        return self.salary_records.as_of(when or dt.date.today()).first()


class SalaryRecord(EffectiveDatedModel):
    """What someone is paid, over a period.

    Effective-dated rather than a column on ``Employment``: "what did we pay this
    person in March" has to have an answer, and an overwritten field cannot give
    one. Changes go through ``services.change_salary``, which closes one record
    and opens the next inside a single transaction.
    """

    employment = models.ForeignKey(
        Employment,
        on_delete=models.PROTECT,
        related_name="salary_records",
        verbose_name=_("employment"),
    )
    annual_gross = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("annual gross"),
        help_text=_("Gross pay for a full year, in naira. Payroll derives the monthly figure."),
    )

    class Meta(EffectiveDatedModel.Meta):
        verbose_name = _("salary record")
        ordering = ["-effective_from"]

    def __str__(self) -> str:
        return f"{self.annual_gross} from {self.effective_from}"


class AssignmentQuerySet(models.QuerySet):
    def current(self) -> "AssignmentQuerySet":
        return self.filter(effective_to__isnull=True)

    def as_of(self, when: dt.date) -> "AssignmentQuerySet":
        return self.filter(effective_from__lte=when).filter(
            models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=when)
        )

    def visible_to(self, user) -> "AssignmentQuerySet":
        return self.filter(person__in=Person.objects.visible_to(user))


class Assignment(EffectiveDatedModel):
    """Where a person's work actually goes.

    Separate from ``Employment`` because the two answer different questions.
    Employment is who pays you and is legally responsible for you; assignment is
    whose work you do. A designer employed by one company may spend most of the
    week on another's projects, and four people on the current roster straddle
    entities that way. The prototype could only express that by duplicating the
    person into two lists.

    ``reports_to`` is a foreign key to a Person, not a name. The workbook holds a
    supervisor recorded as the free text "Team Lead", and a system that stores a
    name can never surface that, or a span of control of six, or a reporting line
    that crosses an entity boundary.
    """

    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="assignments", verbose_name=_("person"))
    entity = models.ForeignKey(
        "core.Entity",
        on_delete=models.PROTECT,
        related_name="assignments",
        verbose_name=_("entity"),
        help_text=_("Any entity, the Group included - this is where the work goes, not who employs."),
    )
    department = models.ForeignKey(
        "core.Department",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assignments",
        verbose_name=_("department"),
    )
    reports_to = models.ForeignKey(
        Person,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="direct_reports",
        verbose_name=_("reports to"),
    )
    allocation_percentage = models.PositiveSmallIntegerField(
        default=100,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        verbose_name=_("allocation"),
        help_text=_("Share of this person's time. Concurrent assignments must total 100."),
    )

    objects = AssignmentQuerySet.as_manager()

    class Meta(EffectiveDatedModel.Meta):
        verbose_name = _("assignment")
        ordering = ["-effective_from", "-allocation_percentage"]
        permissions = [
            # The data-quality report reads across everyone's reporting lines,
            # so it is its own permission rather than a side effect of being
            # able to see an assignment.
            ("view_dataquality", _("Can see the reporting-structure data quality report")),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(allocation_percentage__gte=1) & models.Q(allocation_percentage__lte=100),
                name="allocation_between_1_and_100",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.person} · {self.entity} ({self.allocation_percentage}%)"

    def clean(self) -> None:
        super().clean()
        if self.reports_to_id and self.reports_to_id == self.person_id:
            from django.core.exceptions import ValidationError

            raise ValidationError({"reports_to": _("Somebody cannot report to themselves.")})


class ChangeRequestStatus(models.TextChoices):
    PENDING = "PENDING", _("Waiting for HR")
    APPROVED = "APPROVED", _("Approved")
    REJECTED = "REJECTED", _("Not approved")


class ProfileChangeRequestQuerySet(models.QuerySet):
    def pending(self) -> "ProfileChangeRequestQuerySet":
        return self.filter(status=ChangeRequestStatus.PENDING)

    def visible_to(self, user) -> "ProfileChangeRequestQuerySet":
        """HR sees the queue; everyone else sees only their own requests."""
        from peopleos.apps.accounts.roles import HR

        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser or user.role == HR:
            return self.all()
        return self.filter(requested_by=user)


class ProfileChangeRequest(ProjectBaseModel):
    """An employee asking to change one field of their own record.

    HR confirmed that employees may update certain details "subject to HR
    approval". That is a queue with a state machine, not an editable form - the
    record is not touched until somebody accepts the change, and the request
    survives afterwards as the reason it changed.

    One request per field rather than per form, so HR can accept the new phone
    number and query the new bank account separately.
    """

    immutable_fields = ("person", "requested_by", "content_type", "object_id", "field_name")

    person = models.ForeignKey(
        Person,
        on_delete=models.CASCADE,
        related_name="change_requests",
        verbose_name=_("person"),
    )
    requested_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="profile_change_requests",
        verbose_name=_("requested by"),
    )
    content_type = models.ForeignKey(
        "contenttypes.ContentType",
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("record type"),
    )
    object_id = models.UUIDField(verbose_name=_("record"))
    field_name = models.CharField(max_length=60, verbose_name=_("field"))
    current_value = models.TextField(
        blank=True,
        verbose_name=_("current value"),
        help_text=_("What the record said when the change was asked for."),
    )
    requested_value = models.TextField(blank=True, verbose_name=_("requested value"))
    status = models.CharField(
        max_length=10,
        choices=ChangeRequestStatus.choices,
        default=ChangeRequestStatus.PENDING,
        verbose_name=_("status"),
    )
    reviewed_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_change_requests",
        verbose_name=_("reviewed by"),
    )
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name=_("reviewed on"))
    decision_note = models.TextField(
        blank=True,
        verbose_name=_("reason"),
        help_text=_("Required when a change is not approved. The employee is told."),
    )

    objects = ProfileChangeRequestQuerySet.as_manager()

    class Meta:
        verbose_name = _("profile change request")
        ordering = ["-created_date"]
        indexes = [models.Index(fields=["status", "-created_date"], name="changereq_status_idx")]

    def __str__(self) -> str:
        return f"{self.person}: {self.field_label} -> {self.requested_value}"

    @property
    def field_label(self) -> str:
        """The field's own verbose name, so the queue reads like the form did."""
        try:
            model = self.content_type.model_class()
            return str(model._meta.get_field(self.field_name).verbose_name)
        except Exception:  # pragma: no cover - a field removed after the request
            return self.field_name

    @property
    def is_pending(self) -> bool:
        return self.status == ChangeRequestStatus.PENDING

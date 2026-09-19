"""Task templates, and the checklists made from them.

Everything before this stage records what is true. This records what is supposed
to happen, which fails differently: **a checklist nobody finishes is worse than
no checklist, because it reads as assurance.** So a checklist here has to be able
to say what is outstanding, what is late, and what is stopping it finishing -
not merely hold ticks.

Two decisions run through the module.

A template is configuration. What happens when somebody joins is a fact about the
Group that changes, and it changes without a release - the same arrangement as
``LeaveType`` and ``DocumentType``.

**A checklist is a copy, not a pointer.** Editing a template must not reach into
somebody's half-finished joining and add three steps they were never told about,
or quietly remove one they still owe. The items are copied in when the checklist
is created and the template is free to move on.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.lifecycle.choices import Assignee, ItemAction, ItemStatus, LifecycleEvent, ProbationOutcome
from peopleos.lib.models import ProjectBaseModel


class TaskTemplateQuerySet(models.QuerySet):
    def active(self) -> "TaskTemplateQuerySet":
        return self.filter(is_active=True)

    def for_event(self, event: str) -> "TaskTemplateQuerySet":
        return self.active().filter(event=event)


class TaskTemplate(ProjectBaseModel):
    """A named list of steps for a kind of event."""

    name = models.CharField(max_length=120, unique=True, verbose_name=_("name"))
    event = models.CharField(max_length=20, choices=LifecycleEvent.choices, verbose_name=_("for"))
    description = models.CharField(max_length=255, blank=True, verbose_name=_("description"))
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire a template rather than removing it. Checklists already made keep their steps."),
    )

    objects = TaskTemplateQuerySet.as_manager()

    class Meta:
        verbose_name = _("task template")
        verbose_name_plural = _("task templates")
        ordering = ["event", "name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        return False


class TaskTemplateItem(ProjectBaseModel):
    """One step of a template."""

    template = models.ForeignKey(
        TaskTemplate, on_delete=models.CASCADE, related_name="items", verbose_name=_("template")
    )
    position = models.PositiveSmallIntegerField(default=0, verbose_name=_("order"))
    title = models.CharField(max_length=160, verbose_name=_("step"))
    detail = models.CharField(max_length=255, blank=True, verbose_name=_("detail"))
    assignee = models.CharField(max_length=20, choices=Assignee.choices, verbose_name=_("falls to"))
    due_after_days = models.SmallIntegerField(
        default=0,
        verbose_name=_("due this many days after the event"),
        help_text=_("Negative for steps that have to happen before the day itself."),
    )
    blocks_completion = models.BooleanField(
        default=False,
        verbose_name=_("must be done before this is finished"),
        help_text=_("An outstanding blocking step stops the whole checklist being called complete."),
    )
    action = models.CharField(
        max_length=20,
        choices=ItemAction.choices,
        default=ItemAction.NONE,
        verbose_name=_("answered by"),
        help_text=_(
            "Where the platform already holds the fact, the step reads it rather than "
            "trusting a tick. A step that issues a login closes when the account exists."
        ),
    )
    document_type = models.ForeignKey(
        "documents.DocumentType",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="template_items",
        verbose_name=_("satisfied by a document of this type"),
        help_text=_(
            "Where a step is answered by a document, the item reads the vault rather "
            "than trusting a tick. 'Signed contract received' ticked by somebody who "
            "meant to file it later is exactly the gap that matters in a dispute."
        ),
    )

    class Meta:
        verbose_name = _("template step")
        verbose_name_plural = _("template steps")
        ordering = ["position", "title"]
        constraints = [
            models.UniqueConstraint(fields=["template", "title"], name="one_step_per_title_per_template"),
        ]

    def __str__(self) -> str:
        return self.title

    def can_be_deleted(self) -> bool:
        """A template is edited, and its steps go with it. Checklists already
        made hold their own copies and are unaffected."""
        return True


class ChecklistQuerySet(models.QuerySet):
    def open(self) -> "ChecklistQuerySet":
        return self.filter(completed_at__isnull=True)

    def for_event(self, event: str) -> "ChecklistQuerySet":
        return self.filter(event=event)

    def visible_to(self, user) -> "ChecklistQuerySet":
        """A checklist is never more visible than the person it is about, plus
        whoever owns a step on it."""
        from peopleos.apps.people.models import Person

        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(
            models.Q(person__in=Person.objects.visible_to(user)) | models.Q(items__assigned_to__user=user)
        ).distinct()


class Checklist(ProjectBaseModel):
    """One template, applied to one person, at one moment."""

    person = models.ForeignKey(
        "people.Person", on_delete=models.PROTECT, related_name="checklists", verbose_name=_("person")
    )
    template = models.ForeignKey(
        TaskTemplate, on_delete=models.PROTECT, related_name="checklists", verbose_name=_("from template")
    )
    event = models.CharField(max_length=20, choices=LifecycleEvent.choices, verbose_name=_("for"))
    event_date = models.DateField(
        verbose_name=_("the day it hangs off"),
        help_text=_("A start date, a leaving date. Every due date is worked out from this."),
    )
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name=_("finished"))

    immutable_fields = ("person", "template", "event", "event_date")

    objects = ChecklistQuerySet.as_manager()

    class Meta:
        verbose_name = _("checklist")
        verbose_name_plural = _("checklists")
        ordering = ["-event_date"]
        indexes = [models.Index(fields=["person", "-event_date"], name="checklist_person_idx")]

    def __str__(self) -> str:
        """No name: this reaches logs, and "leaving checklist for Ada" says more
        than a log line should."""
        return f"{self.get_event_display()}, {self.event_date}"

    def can_be_deleted(self) -> bool:
        return False


class ChecklistItemQuerySet(models.QuerySet):
    def outstanding(self) -> "ChecklistItemQuerySet":
        return self.filter(status=ItemStatus.OPEN)

    def overdue(self, on: dt.date) -> "ChecklistItemQuerySet":
        return self.outstanding().filter(due_on__lt=on)

    def for_user(self, user) -> "ChecklistItemQuerySet":
        """Somebody's own steps and nobody else's.

        HR additionally sees the orphans: a step that resolved to nobody has to
        be visible to somebody, and the alternative is that it is visible to no
        one at all.
        """
        from peopleos.apps.accounts.roles import HR

        person = getattr(user, "person", None)
        mine = models.Q(assigned_to=person) if person else models.Q(pk__in=[])
        if getattr(user, "role", None) == HR:
            return self.filter(mine | models.Q(assigned_to__isnull=True))
        return self.filter(mine)


class ChecklistItem(ProjectBaseModel):
    """One step of one checklist, owned by one person.

    The title and the detail are copied from the template rather than read
    through it, so that editing the template leaves this alone.
    """

    checklist = models.ForeignKey(
        Checklist, on_delete=models.CASCADE, related_name="items", verbose_name=_("checklist")
    )
    position = models.PositiveSmallIntegerField(default=0, verbose_name=_("order"))
    title = models.CharField(max_length=160, verbose_name=_("step"))
    detail = models.CharField(max_length=255, blank=True, verbose_name=_("detail"))
    assignee_role = models.CharField(max_length=20, choices=Assignee.choices, verbose_name=_("falls to"))
    assigned_to = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="lifecycle_items",
        verbose_name=_("landed on"),
        help_text=_("Resolved when the checklist was made. Empty means nobody held that role."),
    )
    due_on = models.DateField(verbose_name=_("due"))
    blocks_completion = models.BooleanField(default=False, verbose_name=_("blocking"))
    action = models.CharField(
        max_length=20,
        choices=ItemAction.choices,
        default=ItemAction.NONE,
        verbose_name=_("answered by"),
    )
    document_type = models.ForeignKey(
        "documents.DocumentType",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="checklist_items",
        verbose_name=_("satisfied by a document"),
    )

    status = models.CharField(
        max_length=12,
        choices=ItemStatus.choices,
        default=ItemStatus.OPEN,
        verbose_name=_("status"),
    )
    done_at = models.DateTimeField(null=True, blank=True, verbose_name=_("done"))
    done_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="lifecycle_items_completed",
        verbose_name=_("done by"),
    )
    note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    objects = ChecklistItemQuerySet.as_manager()

    class Meta:
        verbose_name = _("checklist step")
        verbose_name_plural = _("checklist steps")
        ordering = ["position", "due_on"]
        indexes = [
            models.Index(fields=["assigned_to", "status"], name="checklistitem_owner_idx"),
            models.Index(fields=["status", "due_on"], name="checklistitem_due_idx"),
        ]

    def __str__(self) -> str:
        return self.title

    def can_be_deleted(self) -> bool:
        """A step somebody was asked to do and did not is part of the record."""
        return False

    def clean(self) -> None:
        super().clean()
        if self.status == ItemStatus.NOT_NEEDED and not self.note:
            raise ValidationError(
                {"note": _("Say why it was not needed. A step waved through without a reason is a gap.")}
            )


class ProbationQuerySet(models.QuerySet):
    def undecided(self) -> "ProbationQuerySet":
        """Still running, or finished and never decided. The same queryset,
        because from the record's point of view they are the same state."""
        return self.filter(closed_at__isnull=True)

    def overdue(self, on: dt.date) -> "ProbationQuerySet":
        """Past their end with nothing recorded.

        A failure, not a pending item - see ``lifecycle/probation.py``. These do
        not age out of the list. A probation nobody decided on in March is still
        undecided in September, and a page that stops showing it has made the
        problem invisible rather than solved.
        """
        return self.undecided().filter(ends_on__lt=on)

    def visible_to(self, user) -> "ProbationQuerySet":
        from peopleos.apps.people.models import Person

        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(employment__person__in=Person.objects.visible_to(user))


class Probation(ProjectBaseModel):
    """One probation period, and everything recorded against it.

    Separate from ``Employment`` rather than four more columns on it, because
    what matters here is not the dates but the paper: what somebody was told
    they would be assessed against, when they were told it, and what was decided.
    Those are records with their own authors and their own moments, and columns
    on a row that HR edits have neither.
    """

    employment = models.OneToOneField(
        "people.Employment",
        on_delete=models.PROTECT,
        related_name="probation",
        verbose_name=_("employment"),
    )
    started_on = models.DateField(verbose_name=_("from"))
    ends_on = models.DateField(
        verbose_name=_("ends"),
        help_text=_("Moves only by a recorded extension. ``Employment.probation_end_date`` keeps the original."),
    )
    contract_allows_extension = models.BooleanField(
        default=False,
        verbose_name=_("the contract provides for an extension"),
        help_text=_(
            "Extending a probation without a contractual basis has been held unlawful. "
            "Leave this off unless the contract actually says so, and the system will "
            "not offer extension as an option."
        ),
    )
    closed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("decided"),
        help_text=_("Set by a confirmation or a non-confirmation. An extension leaves it open."),
    )

    immutable_fields = ("employment", "started_on")

    objects = ProbationQuerySet.as_manager()

    class Meta:
        verbose_name = _("probation")
        verbose_name_plural = _("probations")
        ordering = ["ends_on"]
        indexes = [models.Index(fields=["closed_at", "ends_on"], name="probation_open_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_on__gt=models.F("started_on")), name="probation_ends_after_it_starts"
            ),
        ]

    def __str__(self) -> str:
        """No name: this reaches logs, and "probation for Ada" says more than a
        log line should."""
        return f"probation to {self.ends_on}"

    def can_be_deleted(self) -> bool:
        return False


class ProbationStandard(ProjectBaseModel):
    """One thing somebody is being assessed against.

    Added, never edited. A standard that can be rewritten in August is not
    evidence of what somebody was told in February, and a standard produced
    after somebody has failed it is not a standard at all - which is why
    ``recorded_on`` is kept and shown rather than assumed to be the start date.
    """

    probation = models.ForeignKey(
        Probation, on_delete=models.CASCADE, related_name="standards", verbose_name=_("probation")
    )
    description = models.CharField(max_length=255, verbose_name=_("assessed against"))
    recorded_on = models.DateField(verbose_name=_("recorded"))

    immutable_fields = ("probation", "description", "recorded_on")

    class Meta:
        verbose_name = _("probation standard")
        verbose_name_plural = _("probation standards")
        ordering = ["recorded_on", "created_date"]

    def __str__(self) -> str:
        return self.description

    def can_be_deleted(self) -> bool:
        return False

    def was_added_after(self, baseline: dt.date) -> bool:
        """Recorded later than the ones written down with it.

        The baseline is the day the first standards were recorded, not the day
        the person started. A probation written up a fortnight after somebody
        joined is ordinary and would otherwise flag every standard on it, which
        is how a badge stops meaning anything. What is worth seeing is a
        standard that appeared after the others - one turning up the week of the
        decision is a different thing from one written at the start.

        Shown rather than prevented. Whether it is fair is for whoever reads the
        record to weigh, and they cannot weigh what they cannot see.
        """
        return self.recorded_on > baseline


class ProbationDecision(ProjectBaseModel):
    """What was decided, by whom, and on what basis.

    Append-only. An extension is a decision in its own right and is followed by
    another, so a probation can carry several - in the order they were made.
    """

    probation = models.ForeignKey(
        Probation, on_delete=models.PROTECT, related_name="decisions", verbose_name=_("probation")
    )
    outcome = models.CharField(max_length=20, choices=ProbationOutcome.choices, verbose_name=_("outcome"))
    decided_on = models.DateField(verbose_name=_("decided on"))
    decided_by = models.ForeignKey(
        "people.Person",
        on_delete=models.PROTECT,
        related_name="probation_decisions",
        verbose_name=_("decided by"),
    )
    reason = models.TextField(
        verbose_name=_("reason"),
        help_text=_("What this is based on. A decision with no recorded reason cannot be defended."),
    )
    extended_to = models.DateField(null=True, blank=True, verbose_name=_("extended to"))
    letter = models.OneToOneField(
        "documents.Document",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="probation_decision",
        verbose_name=_("letter"),
        help_text=_("The letter the person was actually given. Until it is filed, the decision is not issued."),
    )

    immutable_fields = ("probation", "outcome", "decided_on", "decided_by", "extended_to")

    class Meta:
        verbose_name = _("probation decision")
        verbose_name_plural = _("probation decisions")
        ordering = ["decided_on", "created_date"]

    def __str__(self) -> str:
        return self.get_outcome_display()

    def can_be_deleted(self) -> bool:
        return False

    def is_issued(self) -> bool:
        """Whether the person has actually been given it.

        Deciding and telling somebody are two events. Treating them as one is
        how somebody finds out in March about a decision made in January.
        """
        return self.letter_id is not None


class ExitInterview(ProjectBaseModel):
    """What somebody said on the way out, or that they would not say it.

    Recorded either way. An employment with no exit interview against it is
    indistinguishable from one where nobody asked, and the two are different
    facts: the second is a gap in the process and the first is a choice the
    person made. Only one of them is anybody's fault.

    The notes are the point. A tick saying an interview happened, with nothing
    in it, is the same as no interview at all for every purpose it is kept for.
    """

    employment = models.OneToOneField(
        "people.Employment",
        on_delete=models.PROTECT,
        related_name="exit_interview",
        verbose_name=_("employment"),
    )
    held_on = models.DateField(null=True, blank=True, verbose_name=_("held on"))
    declined = models.BooleanField(
        default=False,
        verbose_name=_("they declined"),
        help_text=_("Recorded rather than left blank. Declining is a choice and the record should say so."),
    )
    conducted_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="exit_interviews_conducted",
        verbose_name=_("held by"),
    )
    notes = models.TextField(blank=True, verbose_name=_("notes"))

    immutable_fields = ("employment", "held_on", "declined", "conducted_by")

    class Meta:
        verbose_name = _("exit interview")
        verbose_name_plural = _("exit interviews")
        ordering = ["-held_on"]

    def __str__(self) -> str:
        """No name: this reaches logs.

        ``str()`` around the lazy translation, not the proxy itself. A
        ``__str__`` returning a lazy object raises ``TypeError`` the moment
        anything actually renders it, which is a long way from where it was
        written.
        """
        return str(_("declined")) if self.declined else f"exit interview {self.held_on}"

    def can_be_deleted(self) -> bool:
        return False

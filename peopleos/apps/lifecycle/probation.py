"""Probation: the standards, the decision, and the silence.

This is the step of the platform with a court ruling behind it. Unilateral
extension of a probation period has been held unlawful by the National
Industrial Court, and the fair-hearing doctrine means a decision the Group
cannot evidence is a decision the Group did not make. Three things follow, and
the rest of this module is them:

**A probation that reaches its end with nothing recorded is a failure, not a
pending item.** It does not age off any list, it keeps alerting, and nothing
here quietly converts it into an outcome.

**An extension needs a contractual basis.** Where the contract does not provide
for one, extension is not offered - not offered and refused, but absent, so that
nobody records one believing it was available.

**Standards are added, never edited**, and carry the day they were written down.
A standard produced after somebody has failed it is not a standard.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.lifecycle.choices import ProbationOutcome
from peopleos.apps.lifecycle.models import Probation, ProbationDecision, ProbationStandard

#: Outcomes that end a probation. An extension does not; it moves the date and
#: leaves the decision still to be made.
FINAL = (ProbationOutcome.CONFIRMED, ProbationOutcome.NOT_CONFIRMED)


def outcome_of_silence(probation: Probation, on: dt.date) -> str | None:
    """What a probation reaching its end with nothing recorded amounts to.

    **This is the one function that answers that, and today it answers
    "nothing".** Whether silence confirms somebody in post or leaves them on
    probation is a question about the Group's contracts and its exposure, not a
    default for this codebase to pick: confirming by silence gives somebody
    rights nobody decided to give them, and extending by silence is the exact
    thing the court has held unlawful. It is with the Executive Director, with
    legal advice - see ADR-0012.

    Until it comes back, silence means the decision has not been made. The
    probation stays open, stays on the HR page and keeps alerting, which is the
    only reading that is safe whichever way the answer goes.

    When the answer arrives it is a change to this function and to its tests.
    Nothing else in the module asks the question.
    """
    return None


def is_overdue(probation: Probation, on: dt.date) -> bool:
    """Past its end date with no decision recorded."""
    return probation.closed_at is None and probation.ends_on < on


def days_overdue(probation: Probation, on: dt.date) -> int:
    """How long it has been sitting there. Shown, because "overdue" reads the
    same at two days and at two hundred, and they are not the same problem."""
    return max((on - probation.ends_on).days, 0)


@transaction.atomic
def start_probation(
    *,
    employment,
    ends_on: dt.date,
    standards: list[str],
    contract_allows_extension: bool = False,
    on: dt.date | None = None,
) -> Probation:
    """Put somebody on probation, with what they are being assessed against.

    Standards are required at the start. The alternative - starting a probation
    now and writing the standards later - is the arrangement the court takes
    apart, because whatever is written afterwards was not what the person was
    told.
    """
    on = on or timezone.localdate()
    written = [text.strip() for text in standards if text and text.strip()]
    if not written:
        raise ValidationError(
            _("Write down what they are being assessed against. A probation with no standards cannot be decided."),
            code="no_standards",
        )
    if ends_on <= employment.start_date:
        raise ValidationError(_("Probation has to end after the employment starts."), code="ends_too_early")
    if Probation.objects.filter(employment=employment).exists():
        raise ValidationError(_("That employment already has a probation recorded."), code="already_started")

    probation = Probation.objects.create(
        employment=employment,
        started_on=employment.start_date,
        ends_on=ends_on,
        contract_allows_extension=contract_allows_extension,
    )
    ProbationStandard.objects.bulk_create(
        [ProbationStandard(probation=probation, description=text, recorded_on=on) for text in written]
    )
    return probation


def record_standard(*, probation: Probation, description: str, on: dt.date | None = None) -> ProbationStandard:
    """Add one afterwards.

    Allowed, and dated. Something genuinely new can come up in month two and
    pretending otherwise would push it into a conversation with no record at
    all. What it cannot do is arrive quietly: the day it was written down is
    kept and shown next to it.
    """
    on = on or timezone.localdate()
    text = (description or "").strip()
    if not text:
        raise ValidationError(_("Say what they are being assessed against."), code="no_standard")
    if probation.closed_at is not None:
        raise ValidationError(
            _("This probation has been decided. A standard added now was not one they were assessed against."),
            code="already_decided",
        )
    return ProbationStandard.objects.create(probation=probation, description=text, recorded_on=on)


def may_be_extended(probation: Probation) -> bool:
    """Whether extension is available at all for this probation.

    Read by the form, so that where the contract is silent the option does not
    appear. A disabled third button still teaches somebody that extending is a
    thing the Group does.
    """
    return probation.contract_allows_extension


@transaction.atomic
def decide(
    *,
    probation: Probation,
    outcome: str,
    by,
    reason: str,
    on: dt.date | None = None,
    extended_to: dt.date | None = None,
    letter=None,
) -> ProbationDecision:
    """Record a decision. Refuses more than it accepts, deliberately."""
    on = on or timezone.localdate()
    written = (reason or "").strip()

    if probation.closed_at is not None:
        raise ValidationError(_("This probation has already been decided."), code="already_decided")
    if by is None:
        raise ValidationError(_("A decision needs somebody's name against it."), code="no_author")
    if not written:
        raise ValidationError(
            _("Say what the decision is based on. A decision with no recorded reason cannot be defended."),
            code="no_reason",
        )
    if outcome == ProbationOutcome.EXTENDED:
        _check_the_extension(probation, extended_to)
    elif extended_to is not None:
        raise ValidationError(_("Only an extension carries a new date."), code="not_an_extension")

    decision = ProbationDecision.objects.create(
        probation=probation,
        outcome=outcome,
        decided_on=on,
        decided_by=by,
        reason=written,
        extended_to=extended_to,
        letter=letter,
    )
    if outcome == ProbationOutcome.EXTENDED:
        probation.ends_on = extended_to
        probation.save(update_fields=["ends_on", "modified_date", "modified_user"])
    else:
        probation.closed_at = timezone.now()
        probation.save(update_fields=["closed_at", "modified_date", "modified_user"])
    return decision


def _check_the_extension(probation: Probation, extended_to: dt.date | None) -> None:
    """The court ruling, in three refusals."""
    if not may_be_extended(probation):
        raise ValidationError(
            _(
                "This contract does not provide for an extension, and extending a probation "
                "without a contractual basis has been held unlawful. Confirm or do not confirm."
            ),
            code="no_contractual_basis",
        )
    if extended_to is None:
        raise ValidationError(_("Say what date the probation now runs to."), code="no_new_date")
    if extended_to <= probation.ends_on:
        raise ValidationError(
            _("An extension has to run past %(current)s.") % {"current": probation.ends_on},
            code="not_an_extension_at_all",
        )


def attach_letter(*, decision: ProbationDecision, document) -> ProbationDecision:
    """File the letter the person was actually given.

    Kept separate from ``decide`` on purpose. The decision has to be recordable
    on the day it is made, or the deadline that matters gets missed while
    somebody looks for a scanner; and the letter has to be required, or the
    decision is a status field. So both are recorded, and a decision without a
    letter stays visible as one.
    """
    if decision.letter_id is not None:
        raise ValidationError(_("A letter is already filed against this decision."), code="already_filed")
    if document.person_id != decision.probation.employment.person_id:
        raise ValidationError(_("That letter belongs to somebody else."), code="wrong_person")
    decision.letter = document
    decision.save(update_fields=["letter", "modified_date", "modified_user"])
    return decision


def final_decision(probation: Probation) -> ProbationDecision | None:
    """The one that closed it, if any."""
    return next((d for d in probation.decisions.all() if d.outcome in FINAL), None)


def awaiting_a_letter(*, visible_to=None):
    """Decisions made and never issued.

    Its own list because it is its own failure. A confirmation nobody was told
    about is not a confirmation, and it does not appear on the overdue list -
    the probation is closed, so by every other measure it looks finished.
    """
    decisions = ProbationDecision.objects.filter(outcome__in=FINAL, letter__isnull=True)
    if visible_to is not None:
        decisions = decisions.filter(probation__in=Probation.objects.visible_to(visible_to))
    return decisions.select_related("probation__employment__person", "decided_by")

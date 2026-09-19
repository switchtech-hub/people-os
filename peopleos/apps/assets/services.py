"""Issuing, returning and writing off.

The rule worth reading is the entity one. An asset belongs to the company that
bought it, and a shared-service person carrying a CISD laptop while doing Switch
work is ordinary here - the whole register is built around people split across
entities. So issuing across an entity boundary is **recorded rather than
refused**: the acceptance criterion is that it does not happen *silently*, and
a flat refusal would either be wrong half the time or be worked around by
registering the laptop to the wrong company.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.assets.models import Asset, AssetIssue
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


def entities_for(person, on: dt.date) -> set:
    """Entities this person worked for on a given day.

    Both their employer and the entities their time was assigned to. A person
    employed by CISD but assigned to Switch works for both by any test that
    matters to an equipment cupboard.

    **As at a date rather than as at today.** Whether a laptop crossed an entity
    boundary is a fact about the day it was handed over, not about whether the
    person is still here now. Asking it of today makes every asset a leaver
    still holds look as though it was issued across a boundary, which would put
    a spurious explanation on the record of exactly the people the register
    exists to chase.
    """
    from django.db.models import Q

    employers = set(
        person.employments.filter(start_date__lte=on)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=on))
        .values_list("employer_id", flat=True)
    )
    assigned = set(person.assignments.as_of(on).values_list("entity_id", flat=True))
    return employers | assigned


def crosses_an_entity(asset: Asset, person, on: dt.date) -> bool:
    return asset.entity_id not in entities_for(person, on)


@transaction.atomic
def issue(
    *,
    asset: Asset,
    person,
    condition: str,
    issued_by=None,
    on: dt.date | None = None,
    cross_entity_reason: str = "",
    note: str = "",
) -> AssetIssue:
    """Hand it over."""
    on = on or timezone.localdate()

    if asset.is_written_off:
        raise ValidationError(
            _("%(asset)s was written off on %(date)s.") % {"asset": asset, "date": asset.written_off_on},
            code="written_off",
        )
    held = asset.current_issue()
    if held is not None:
        raise ValidationError(
            _("%(asset)s is already out. It has to come back before it goes out again.") % {"asset": asset},
            code="already_issued",
        )
    if crosses_an_entity(asset, person, on) and not cross_entity_reason.strip():
        raise ValidationError(
            _(
                "This belongs to %(entity)s and they do not work for %(entity)s. That is ordinary "
                "for shared-service people, but say why so it is on the record."
            )
            % {"entity": asset.entity.name},
            code="crosses_an_entity",
        )

    return AssetIssue.objects.create(
        asset=asset,
        person=person,
        issued_on=on,
        issued_by=issued_by,
        condition_at_issue=condition,
        cross_entity_reason=cross_entity_reason.strip(),
        note=note,
    )


@transaction.atomic
def take_back(
    *,
    issue: AssetIssue,
    condition: str,
    received_by=None,
    on: dt.date | None = None,
    note: str = "",
) -> AssetIssue:
    """Take it back, and write down what state it is in.

    The condition is not optional. A return with no condition recorded cannot
    answer the only question anybody asks afterwards, which is whether it came
    back broken.
    """
    on = on or timezone.localdate()
    if not issue.is_outstanding:
        raise ValidationError(_("That was already returned."), code="already_returned")
    if not condition:
        raise ValidationError(_("Record what condition it came back in."), code="no_condition")
    if on < issue.issued_on:
        raise ValidationError(_("It cannot come back before it went out."), code="returned_too_early")

    issue.returned_on = on
    issue.received_by = received_by
    issue.condition_at_return = condition
    issue.note = note or issue.note
    issue.save(
        update_fields=["returned_on", "received_by", "condition_at_return", "note", "modified_date", "modified_user"]
    )
    return issue


@transaction.atomic
def write_off(*, asset: Asset, reason: str, note: str = "", on: dt.date | None = None) -> Asset:
    """Mark it gone, rather than removing it.

    A laptop that was stolen is not an absence in the register. It is a laptop
    that was stolen, with a date and a reason, because that is the question
    asked afterwards.

    Where somebody still has it, the issue is closed at the same moment. An
    asset written off while still showing as issued would leave somebody owing a
    laptop that no longer exists.
    """
    on = on or timezone.localdate()
    if asset.is_written_off:
        raise ValidationError(_("That was already written off."), code="already_written_off")
    if not reason:
        raise ValidationError(_("Say what happened to it."), code="no_reason")

    held = asset.current_issue()
    if held is not None:
        held.returned_on = on
        held.condition_at_return = held.condition_at_issue
        held.note = (held.note + " " if held.note else "") + _("Closed when the asset was written off.")
        held.save(
            update_fields=[
                "returned_on",
                "condition_at_return",
                "note",
                "modified_date",
                "modified_user",
            ]
        )

    asset.written_off_on = on
    asset.write_off_reason = reason
    asset.write_off_note = note
    asset.save(update_fields=["written_off_on", "write_off_reason", "write_off_note", "modified_date", "modified_user"])
    logger.info("asset written off", extra={"asset_id": str(asset.pk), "reason": reason})
    return asset


def outstanding_for(person) -> list:
    """What this person is still holding.

    The list a leaving checklist blocks on, and the reason this module exists.
    """
    return list(
        AssetIssue.objects.outstanding()
        .for_person(person)
        .select_related("asset", "asset__entity")
        .order_by("asset__description")
    )

"""The statutory obligation register.

Generating the periods, recording a filing, and handing the deadlines to the
alert engine that already exists.

**Three of everything.** Every instance belongs to exactly one legal employer,
because CISD, GX Media House and Switch each file separately - and a register
that reported at group level would say "done" the moment one of them had filed.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.compliance import deadlines
from peopleos.apps.compliance.choices import FilingStatus
from peopleos.apps.compliance.models import ObligationInstance, StatutoryObligation
from peopleos.apps.documents.models import checksum_of
from peopleos.apps.documents.validators import validate_upload
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


def filers():
    """The entities that actually file. Greenswitch Group itself employs nobody."""
    from peopleos.apps.core.models import Entity

    return Entity.objects.legal_employers()


@transaction.atomic
def generate(*, on: dt.date | None = None, ahead: int = 1) -> list:
    """Create the instances for the period containing ``on`` and the next few.

    Idempotent. Running it twice makes nothing twice, because a period for an
    entity is identified by its start date and the constraint says so - which
    matters because this is the kind of thing that ends up on a scheduler and
    then gets run by hand as well when somebody is not sure it ran.
    """
    on = on or timezone.localdate()
    entities = list(filers())
    made = []
    for obligation in StatutoryObligation.objects.filter(is_active=True):
        period = deadlines.period_for(obligation.cadence, on)
        for _step in range(max(ahead, 1)):
            for entity in entities:
                instance, created = ObligationInstance.objects.get_or_create(
                    obligation=obligation,
                    entity=entity,
                    period_start=period[0],
                    defaults={
                        "period_end": period[1],
                        "due_on": deadlines.due_date(
                            rule=obligation.rule,
                            value=obligation.rule_value,
                            month=obligation.rule_month,
                            period_end=period[1],
                            entity=entity,
                        ),
                    },
                )
                if created:
                    made.append(instance)
            period = deadlines.next_period_after(obligation.cadence, period[0])
    # "created" is a reserved LogRecord attribute and passing it raises.
    logger.info("statutory register generated", extra={"filings_created": len(made)})
    return made


@transaction.atomic
def record_filing(
    *,
    instance: ObligationInstance,
    filed_on: dt.date,
    reference: str = "",
    receipt=None,
    note: str = "",
) -> ObligationInstance:
    """Write down that a filing was made.

    The receipt is optional **here** and required to call it evidenced. The
    deadline that matters is the filing one, and making somebody find a scanner
    before they can record that they filed on the 10th is how the 10th gets
    missed. The register shows it as unevidenced until the receipt arrives,
    which is the same arrangement a probation decision and its letter have.
    """
    if instance.status == FilingStatus.FILED:
        raise ValidationError(_("That filing is already recorded."), code="already_filed")
    if filed_on < instance.period_end:
        raise ValidationError(
            _("A filing cannot be made before the period it covers has ended."), code="before_the_period_ended"
        )

    instance.status = FilingStatus.FILED
    instance.filed_on = filed_on
    instance.reference = (reference or "").strip()
    instance.note = (note or "").strip()
    fields = ["status", "filed_on", "reference", "note", "modified_date", "modified_user"]

    if receipt is not None:
        content_type = validate_upload(receipt)
        instance.receipt = receipt
        instance.receipt_filename = (receipt.name or "")[:255]
        instance.receipt_content_type = content_type
        instance.receipt_size_bytes = receipt.size
        instance.receipt_checksum = checksum_of(receipt)
        fields += ["receipt", "receipt_filename", "receipt_content_type", "receipt_size_bytes", "receipt_checksum"]

    instance.save(update_fields=fields)
    return instance


@transaction.atomic
def attach_receipt(*, instance: ObligationInstance, receipt) -> ObligationInstance:
    """File the receipt against a filing already recorded."""
    if instance.status != FilingStatus.FILED:
        raise ValidationError(_("Record the filing first."), code="not_filed")
    if instance.is_evidenced:
        raise ValidationError(_("A receipt is already filed against that."), code="already_evidenced")

    content_type = validate_upload(receipt)
    instance.receipt = receipt
    instance.receipt_filename = (receipt.name or "")[:255]
    instance.receipt_content_type = content_type
    instance.receipt_size_bytes = receipt.size
    instance.receipt_checksum = checksum_of(receipt)
    instance.save(
        update_fields=[
            "receipt",
            "receipt_filename",
            "receipt_content_type",
            "receipt_size_bytes",
            "receipt_checksum",
            "modified_date",
            "modified_user",
        ]
    )
    return instance


def register_rows(*, visible_to=None, on: dt.date | None = None) -> dict:
    """The register, grouped the way somebody reads it.

    Overdue first and never aged off, then what is coming, then what has been
    filed but has no receipt behind it - which is its own failure and looks
    finished by every other measure.
    """
    on = on or timezone.localdate()
    instances = ObligationInstance.objects.select_related("obligation", "entity", "owner")
    if visible_to is not None:
        instances = instances.visible_to(visible_to)
    return {
        # Dicts rather than model instances: how late a filing is depends on the
        # day being asked about, so it is worked out once here rather than being
        # a method a template cannot call.
        "overdue": [
            {"filing": filing, "days": filing.days_overdue(on)}
            for filing in instances.overdue(on).order_by("due_on", "entity__name")
        ],
        "coming": list(instances.outstanding().filter(due_on__gte=on).order_by("due_on", "entity__name")),
        "unevidenced": list(
            instances.filter(status=FilingStatus.FILED, receipt="").order_by("-filed_on", "entity__name")
        ),
        "on": on,
    }

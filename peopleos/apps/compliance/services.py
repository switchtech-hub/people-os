"""Publishing a policy version.

One operation, and the whole step is in it: the outgoing version closes the day
before the incoming one opens, both halves or neither, so that "what was in force
on this date" has exactly one answer for every date.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.compliance.models import Policy, PolicyVersion
from peopleos.apps.documents.models import checksum_of
from peopleos.apps.documents.validators import validate_upload
from peopleos.lib.log import getLogger

logger = getLogger(__name__)


@transaction.atomic
def publish_version(
    *,
    policy: Policy,
    version: str,
    upload,
    effective_from: dt.date,
    published_by=None,
    summary_of_changes: str = "",
) -> PolicyVersion:
    """Put a new version in force, and close the one it replaces.

    The file is checked the same way the vault checks one - by reading its first
    bytes rather than believing its name - and its checksum is taken here, so
    that a version can be shown to be the file that was published rather than a
    file that is in the right place.
    """
    label = (version or "").strip()
    if not label:
        raise ValidationError(_("Give the version a label. Whatever HR calls it."), code="no_version")
    if effective_from > timezone.localdate() + dt.timedelta(days=365):
        raise ValidationError(_("That is more than a year away. Check the date."), code="implausibly_future")

    if policy.versions.filter(label=label).exists():
        # The unique constraint would catch this, but as a 500 rather than as a
        # sentence. The database is the backstop; this is the answer.
        raise ValidationError(
            _("There is already a version %(version)s of this policy.") % {"version": label},
            code="label_already_used",
        )

    outgoing = policy.versions.current().first()
    if outgoing is not None:
        _check_it_follows(outgoing, effective_from)

    content_type = validate_upload(upload)
    incoming = PolicyVersion.objects.create(
        policy=policy,
        label=label,
        file=upload,
        original_filename=(upload.name or "")[:255],
        content_type=content_type,
        size_bytes=upload.size,
        checksum=checksum_of(upload),
        effective_from=effective_from,
        summary_of_changes=summary_of_changes.strip(),
        created_user=published_by,
    )

    if outgoing is not None:
        # Inclusive, so the old one ends the day before the new one starts and
        # no date falls in both or in neither.
        outgoing.effective_to = effective_from - dt.timedelta(days=1)
        outgoing.superseded_by = incoming
        outgoing.save(update_fields=["effective_to", "superseded_by", "modified_date", "modified_user"])

    logger.info(
        "policy version published",
        extra={"policy_id": str(policy.pk), "version": label, "effective_from": str(effective_from)},
    )
    return incoming


def _check_it_follows(outgoing: PolicyVersion, effective_from: dt.date) -> None:
    """A new version has to start after the one it replaces.

    Not "on or after". Two versions sharing a start date leaves the question the
    model exists to answer - what was in force that day - with two answers.
    """
    if effective_from <= outgoing.effective_from:
        raise ValidationError(
            _("Version %(version)s has been in force since %(since)s. A new one has to start after that.")
            % {"version": outgoing.label, "since": outgoing.effective_from},
            code="not_after_the_current_one",
        )


def in_force_on(policy: Policy, on: dt.date) -> PolicyVersion | None:
    """What this policy said on a given day.

    The question a dispute actually asks, and the reason there are two models
    rather than one.
    """
    return policy.versions.as_of(on).first()


def library(*, on: dt.date | None = None) -> list:
    """Every policy in use, with the version currently in force.

    One query for the policies and one for the versions. The obvious
    implementation asks for the current version per policy, which is fine for
    three policies and is twenty queries for twenty.
    """
    on = on or timezone.localdate()
    policies = list(Policy.objects.active().order_by("name"))
    versions = PolicyVersion.objects.as_of(on).filter(policy__in=policies).select_related("policy")
    current = {v.policy_id: v for v in versions}
    return [{"policy": policy, "version": current.get(policy.pk)} for policy in policies]

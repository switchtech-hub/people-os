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

from peopleos.apps.compliance.choices import AcknowledgementSource
from peopleos.apps.compliance.models import Acknowledgement, Policy, PolicyVersion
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


# --- Acknowledgements -------------------------------------------------------


def who_must_acknowledge(policy: Policy):
    """Who owes an acknowledgement of this policy.

    **The one function that answers that, and today it answers "everybody
    currently employed, unless the policy names contract types".**

    Whether the real rule is by contract type, by department, by seniority, or
    different per policy is Phibi's to say - and `Policy.applies_to` is where
    her answer goes, without a release, the same shape `DocumentType.applies_to`
    already takes. Until she answers, an empty list means everybody, which is
    the reading that leaves nobody quietly exempt.

    Whatever comes back is a change to this function and to its tests. Nothing
    else in the module asks the question.
    """
    from peopleos.apps.people.models import Employment, Person

    employed = Employment.objects.filter(end_date__isnull=True)
    if policy.applies_to:
        employed = employed.filter(contract_type__in=policy.applies_to)
    return Person.objects.filter(pk__in=employed.values("person_id"))


def applies_to(person, policy: Policy) -> bool:
    return who_must_acknowledge(policy).filter(pk=person.pk).exists()


@transaction.atomic
def acknowledge(*, person, policy_version: PolicyVersion, on=None) -> Acknowledgement:
    """Somebody says they have read it.

    Refuses a second one for the same version rather than quietly making one, so
    that a double-click is not two records of the same act.
    """
    if Acknowledgement.objects.filter(person=person, policy_version=policy_version).exists():
        raise ValidationError(_("You have already acknowledged that version."), code="already_acknowledged")
    return Acknowledgement.objects.create(
        person=person,
        policy_version=policy_version,
        acknowledged_at=on or timezone.now(),
        source=AcknowledgementSource.SELF,
    )


@transaction.atomic
def record_on_behalf(*, person, policy_version: PolicyVersion, recorded_by, evidence: str, on=None) -> Acknowledgement:
    """Write down that somebody acknowledged it somewhere this system was not.

    A paper copy signed at an induction is real, and refusing to record it would
    only mean the evidence lives in a drawer. But it is **not the same fact** as
    somebody ticking a box themselves, so it is stored as a different one: the
    source says so, the person who entered it is named, and it cannot be entered
    at all without saying what it rests on.
    """
    written = (evidence or "").strip()
    if not written:
        raise ValidationError(
            _(
                "Say what the record rests on. An entry on somebody's behalf with no evidence behind it "
                "is somebody's memory written down as a fact."
            ),
            code="no_evidence",
        )
    if Acknowledgement.objects.filter(person=person, policy_version=policy_version).exists():
        raise ValidationError(_("That version is already acknowledged for them."), code="already_acknowledged")
    return Acknowledgement.objects.create(
        person=person,
        policy_version=policy_version,
        acknowledged_at=on or timezone.now(),
        source=AcknowledgementSource.ON_BEHALF,
        recorded_by=recorded_by,
        evidence=written,
    )


def outstanding_for(person, on: dt.date | None = None) -> list:
    """Current versions this person owes an acknowledgement of.

    Only the version in force. **A new version makes the old acknowledgement
    outstanding again**, which falls out of asking about the current one rather
    than being a rule anybody has to remember: somebody who agreed to the March
    wording has not agreed to September's.
    """
    on = on or timezone.localdate()
    current = _current_versions(on)
    if not current:
        return []
    theirs = set(
        Acknowledgement.objects.filter(person=person, policy_version__in=current).values_list(
            "policy_version_id", flat=True
        )
    )
    return [version for version in current if version.pk not in theirs and applies_to(person, version.policy)]


def _current_versions(on: dt.date) -> list:
    """The version in force of every policy still in use, in one query."""
    return list(
        PolicyVersion.objects.as_of(on).filter(policy__is_active=True).select_related("policy").order_by("policy__name")
    )


def acknowledgement_rows(*, visible_to=None, on: dt.date | None = None) -> list:
    """Who has not acknowledged what, in a fixed number of queries.

    The obvious implementation asks per person per policy, which is fine for one
    and is two hundred queries for sixteen people and twelve policies.
    """
    from peopleos.apps.compliance.models import Acknowledgement
    from peopleos.apps.people.models import Employment, Person

    on = on or timezone.localdate()
    current = _current_versions(on)
    people = Person.objects.all() if visible_to is None else Person.objects.visible_to(visible_to)
    people = list(people.filter(pk__in=Employment.objects.filter(end_date__isnull=True).values("person_id")))
    if not current or not people:
        return []

    contract_types = dict(
        Employment.objects.filter(end_date__isnull=True, person__in=people).values_list("person_id", "contract_type")
    )
    done = set(
        Acknowledgement.objects.filter(person__in=people, policy_version__in=current).values_list(
            "person_id", "policy_version_id"
        )
    )

    rows = []
    for version in current:
        owed = [
            person
            for person in people
            if not version.policy.applies_to or contract_types.get(person.pk) in version.policy.applies_to
        ]
        outstanding = [person for person in owed if (person.pk, version.pk) not in done]
        rows.append(
            {
                "version": version,
                "policy": version.policy,
                "owed": len(owed),
                "acknowledged": len(owed) - len(outstanding),
                "outstanding": outstanding,
            }
        )
    return rows

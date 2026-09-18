"""Leave types as configuration.

Nothing here decides anybody's balance - that is Step 4.3. What is being pinned
down is the shape: that the list can be corrected without a release, that a type
cannot be configured below the law, and that retiring one does not disturb leave
already taken under it.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.leave.choices import STATUTORY_ANNUAL_LEAVE_DAYS
from peopleos.apps.leave.factories import AnnualLeaveFactory, LeaveTypeFactory
from peopleos.apps.leave.models import LeaveType
from peopleos.apps.people.choices import ContractType

pytestmark = pytest.mark.django_db


class TestItIsConfigurationNotCode:
    def test_adding_a_type_needs_no_code_change_and_no_migration(self):
        """The acceptance criterion, stated as a test.

        If this ever needs a deployment the list stops being accurate, because
        HR will stop asking for changes that take one.
        """
        LeaveType.objects.create(name="Study leave", entitlement_days=Decimal("5.0"))

        assert LeaveType.objects.filter(name="Study leave").exists()

    def test_two_types_cannot_share_a_name(self):
        LeaveTypeFactory(name="Annual leave")

        with pytest.raises(IntegrityError), transaction.atomic():
            LeaveType.objects.create(name="Annual leave")

    def test_a_type_reads_as_its_name(self):
        assert str(LeaveTypeFactory(name="Compassionate leave")) == "Compassionate leave"


class TestWhoATypeAppliesTo:
    def test_an_empty_list_means_everybody(self):
        """The common case, and it saves whoever configures this from listing
        all six contract types every time."""
        everyone = LeaveTypeFactory(name="Annual leave", applies_to=[])

        assert everyone.applies_to_everybody() is True
        for contract_type in ContractType.values:
            assert everyone in LeaveType.objects.for_contract_type(contract_type)

    def test_a_type_limited_to_some_contract_types_is_offered_to_nobody_else(self):
        limited = LeaveTypeFactory(name="Corps member allowance leave", applies_to=[ContractType.NYSC])

        assert limited in LeaveType.objects.for_contract_type(ContractType.NYSC)
        assert limited not in LeaveType.objects.for_contract_type(ContractType.FULL_TIME)

    def test_a_type_can_apply_to_several_but_not_all(self):
        limited = LeaveTypeFactory(applies_to=[ContractType.FULL_TIME, ContractType.PART_TIME])

        assert limited in LeaveType.objects.for_contract_type(ContractType.PART_TIME)
        assert limited not in LeaveType.objects.for_contract_type(ContractType.CONSULTANT)

    def test_a_retired_type_is_offered_to_nobody(self):
        retired = LeaveTypeFactory(is_active=False, applies_to=[])

        assert retired not in LeaveType.objects.for_contract_type(ContractType.FULL_TIME)


class TestTheStatutoryFloor:
    def test_annual_leave_below_the_floor_is_refused_with_a_reason(self):
        """Nobody would set this deliberately. The person it shortchanges will
        notice a year later, by which time they have already not taken the days.
        """
        leave_type = AnnualLeaveFactory.build(entitlement_days=Decimal("5.0"))

        with pytest.raises(ValidationError) as caught:
            leave_type.full_clean()

        message = str(caught.value)
        assert "Labour Act" in message
        assert "6" in message

    def test_the_database_refuses_it_too(self):
        """Not only the form. A data migration, a shell or a fixture all go
        round `clean()`, and this is the kind of mistake that is invisible
        afterwards."""
        with pytest.raises(IntegrityError), transaction.atomic():
            LeaveType.objects.create(name="Annual leave", is_annual_entitlement=True, entitlement_days=Decimal("5.0"))

    def test_exactly_the_floor_is_allowed(self):
        """It is a floor, not a target. The Group grants more, but the law is
        the line this refuses to go under."""
        leave_type = AnnualLeaveFactory(entitlement_days=STATUTORY_ANNUAL_LEAVE_DAYS)

        assert leave_type.pk

    def test_the_floor_does_not_apply_to_other_kinds_of_leave(self):
        """Compassionate leave of three days is not a breach of anything. Only
        the type marked as the statutory annual leave carries the floor."""
        leave_type = LeaveTypeFactory(
            name="Compassionate leave", is_annual_entitlement=False, entitlement_days=Decimal("3.0")
        )

        leave_type.full_clean()
        assert leave_type.pk

    def test_a_type_that_grants_nothing_is_allowed_when_it_is_not_the_annual_one(self):
        """Unpaid leave grants no days and is still a type somebody takes."""
        unpaid = LeaveTypeFactory(name="Unpaid leave", is_paid=False, accrues=False, entitlement_days=Decimal("0.0"))

        unpaid.full_clean()
        assert unpaid.pk

    def test_a_negative_entitlement_is_refused_by_the_database(self):
        with pytest.raises(IntegrityError), transaction.atomic():
            LeaveType.objects.create(name="Nonsense", entitlement_days=Decimal("-1.0"))


class TestCertificates:
    def test_a_type_that_needs_one_always_needs_one(self):
        leave_type = LeaveTypeFactory(requires_certificate=True, certificate_required_after_days=None)

        assert leave_type.certificate_needed_for(Decimal("0.5")) is True
        assert leave_type.certificate_needed_for(Decimal("10.0")) is True

    def test_a_threshold_means_longer_than_that(self):
        """Two days of sick leave needs nothing; three days needs a note. The
        boundary is the part people argue about, so it is pinned."""
        leave_type = LeaveTypeFactory(requires_certificate=True, certificate_required_after_days=Decimal("2.0"))

        assert leave_type.certificate_needed_for(Decimal("2.0")) is False
        assert leave_type.certificate_needed_for(Decimal("2.5")) is True

    def test_a_type_that_needs_no_certificate_never_does(self):
        leave_type = LeaveTypeFactory(requires_certificate=False)

        assert leave_type.certificate_needed_for(Decimal("30.0")) is False

    def test_a_threshold_without_the_requirement_is_refused(self):
        """It would silently do nothing, which is worse than being refused."""
        leave_type = LeaveTypeFactory.build(requires_certificate=False, certificate_required_after_days=Decimal("3.0"))

        with pytest.raises(ValidationError, match="no effect"):
            leave_type.full_clean()


class TestRetirement:
    def test_a_type_cannot_be_deleted(self):
        assert LeaveTypeFactory().can_be_deleted() is False

    def test_retiring_one_takes_it_off_the_list_and_leaves_it_on_the_record(self):
        """Removing it would orphan leave somebody has already taken."""
        leave_type = LeaveTypeFactory(name="Old scheme")

        leave_type.is_active = False
        leave_type.save()

        assert LeaveType.objects.active().filter(name="Old scheme").count() == 0
        assert LeaveType.objects.filter(name="Old scheme").count() == 1


class TestHalfDays:
    def test_days_are_stored_to_one_decimal_place(self):
        """Not an integer: a colleague taking a morning for a clinic appointment
        should not spend a whole day. Not a float either - a quantity people
        argue about does not belong in a binary fraction."""
        leave_type = LeaveTypeFactory(entitlement_days=Decimal("20.5"))
        leave_type.refresh_from_db()

        assert leave_type.entitlement_days == Decimal("20.5")

    def test_a_type_can_forbid_half_days(self):
        assert LeaveTypeFactory(allows_half_days=False).allows_half_days is False


class TestATypeThatAccruesHasToSayHow:
    def test_it_is_refused_without_an_accrual_method(self):
        """No default, on purpose. A twelfth a month and the whole year in
        January are both common here, and picking one would be picking
        somebody's policy for them - it would look right for ever."""
        leave_type = LeaveTypeFactory.build(accrues=True, accrual_method="")

        with pytest.raises(ValidationError, match="has to say how"):
            leave_type.full_clean()

    def test_it_is_refused_without_a_rounding_rule(self):
        """Nine and a bit days becomes nine, nine and a half or ten, and the
        difference is a day of somebody's holiday."""
        leave_type = LeaveTypeFactory.build(accrues=True, proration_rounding="")

        with pytest.raises(ValidationError, match="joins mid-year"):
            leave_type.full_clean()

    def test_a_type_that_does_not_accrue_needs_neither(self):
        """Compassionate leave is granted, not built up."""
        leave_type = LeaveTypeFactory.build(
            accrues=False, accrual_method="", proration_rounding="", entitlement_days=Decimal("3.0")
        )

        leave_type.full_clean()

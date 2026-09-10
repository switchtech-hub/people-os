"""The person record."""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import IntegrityError

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import SuperUserFactory, UserFactory
from peopleos.apps.core.choices import NigerianState
from peopleos.apps.people.factories import (
    ContactDetailFactory,
    NextOfKinFactory,
    PersonFactory,
    StatutoryIdentityFactory,
)
from peopleos.apps.people.models import Person

pytestmark = pytest.mark.django_db


class TestNaming:
    def test_a_person_is_called_their_preferred_name(self):
        person = PersonFactory(legal_name="Adaeze Nwosu", preferred_name="Ada")
        assert person.display_name == "Ada"
        assert str(person) == "Ada"

    def test_the_legal_name_is_used_when_there_is_no_preferred_one(self):
        assert PersonFactory(legal_name="Adaeze Nwosu", preferred_name="").display_name == "Adaeze Nwosu"

    def test_the_legal_name_is_kept_even_when_a_preferred_one_exists(self):
        """Contracts and statutory returns need the name on the documents."""
        person = PersonFactory(legal_name="Adaeze Nwosu", preferred_name="Ada")
        assert person.legal_name == "Adaeze Nwosu"


class TestAge:
    def test_age_is_none_when_no_date_of_birth_is_held(self):
        assert PersonFactory(date_of_birth=None).age_on() is None

    def test_age_before_the_birthday_in_the_year(self):
        person = PersonFactory(date_of_birth=dt.date(1990, 12, 31))
        assert person.age_on(dt.date(2026, 6, 1)) == 35

    def test_age_on_the_birthday_itself(self):
        person = PersonFactory(date_of_birth=dt.date(1990, 6, 1))
        assert person.age_on(dt.date(2026, 6, 1)) == 36

    def test_age_after_the_birthday(self):
        person = PersonFactory(date_of_birth=dt.date(1990, 1, 1))
        assert person.age_on(dt.date(2026, 6, 1)) == 36


class TestStatutoryIdentity:
    def test_a_nin_is_unique_across_people(self):
        StatutoryIdentityFactory(nin="12345678901")
        with pytest.raises(IntegrityError):
            StatutoryIdentityFactory(nin="12345678901")

    def test_a_tin_is_unique_across_people(self):
        StatutoryIdentityFactory(tin="1234567890")
        with pytest.raises(IntegrityError):
            StatutoryIdentityFactory(tin="1234567890")

    def test_blank_numbers_do_not_collide(self):
        """Most of the register has no NIN recorded yet; that must not block it."""
        StatutoryIdentityFactory(nin="", tin="")
        StatutoryIdentityFactory(nin="", tin="")
        assert Person.objects.count() == 2

    def test_a_malformed_nin_is_refused_on_validation(self):
        identity = StatutoryIdentityFactory.build(person=PersonFactory(), nin="123")
        with pytest.raises(ValidationError) as exc:
            identity.full_clean()
        assert "nin" in exc.value.error_dict

    def test_state_of_residence_is_a_controlled_list(self):
        identity = StatutoryIdentityFactory.build(person=PersonFactory(), state_of_residence="Lagos State")
        with pytest.raises(ValidationError) as exc:
            identity.full_clean()
        assert "state_of_residence" in exc.value.error_dict

    def test_a_valid_state_passes(self):
        identity = StatutoryIdentityFactory(state_of_residence=NigerianState.OYO)
        identity.full_clean()
        assert identity.get_state_of_residence_display() == "Oyo"

    def test_str_names_the_person(self):
        identity = StatutoryIdentityFactory(person=PersonFactory(legal_name="Ada Example"))
        assert "Ada Example" in str(identity)


class TestRelatedRecords:
    def test_contact_details_hang_off_the_person(self):
        contact = ContactDetailFactory()
        assert contact.person.contact_detail == contact
        assert "Contact details" in str(contact)

    def test_a_person_may_have_more_than_one_next_of_kin(self):
        person = PersonFactory()
        NextOfKinFactory(person=person, is_primary=True, full_name="First Contact")
        NextOfKinFactory(person=person, is_primary=False, full_name="Second Contact")

        assert person.next_of_kin.count() == 2
        assert person.next_of_kin.first().full_name == "First Contact"  # primary sorts first

    def test_next_of_kin_reads_as_name_and_relationship(self):
        kin = NextOfKinFactory(full_name="Chidi Example", relationship="Brother")
        assert str(kin) == "Chidi Example (Brother)"

    def test_a_bank_account_is_separate_from_statutory_identity(self):
        """Different people need each, so they are permissioned separately."""
        from peopleos.apps.people.factories import BankAccountFactory

        account = BankAccountFactory()
        assert account.person.bank_account == account
        assert "Bank account" in str(account)


class TestVisibleTo:
    def test_hr_sees_everyone(self):
        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(UserFactory(role=roles.HR)).count() == 3

    def test_the_executive_director_sees_everyone(self):
        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(UserFactory(role=roles.EXECUTIVE_DIRECTOR)).count() == 3

    def test_an_employee_sees_only_their_own_record(self):
        user = UserFactory(role=roles.EMPLOYEE)
        mine = PersonFactory(user=user)
        PersonFactory.create_batch(3)

        assert list(Person.objects.visible_to(user)) == [mine]

    def test_a_team_lead_sees_only_themselves_until_reporting_lines_exist(self):
        """Assignment arrives in Step 2.3 and widens this to their direct reports."""
        user = UserFactory(role=roles.TEAM_LEAD)
        mine = PersonFactory(user=user)
        PersonFactory.create_batch(2)

        assert list(Person.objects.visible_to(user)) == [mine]

    def test_finance_sees_nobody(self):
        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(UserFactory(role=roles.FINANCE)).count() == 0

    def test_a_user_with_no_role_sees_nobody(self):
        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(UserFactory()).count() == 0

    def test_an_inactive_user_sees_nobody_whatever_their_role(self):
        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(UserFactory(role=roles.HR, is_active=False)).count() == 0

    def test_an_anonymous_visitor_sees_nobody(self):
        from django.contrib.auth.models import AnonymousUser

        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(AnonymousUser()).count() == 0

    def test_none_is_treated_as_anonymous(self):
        PersonFactory()
        assert Person.objects.visible_to(None).count() == 0

    def test_a_superuser_sees_everyone(self):
        PersonFactory.create_batch(3)
        assert Person.objects.visible_to(SuperUserFactory()).count() == 3


class TestRegisterLifecycle:
    def test_people_are_deactivated_rather_than_deleted(self):
        person = PersonFactory()
        person.is_active = False
        person.save()

        assert Person.objects.count() == 1
        assert Person.objects.active().count() == 0

    def test_a_person_record_declines_deletion(self):
        assert PersonFactory().can_be_deleted() is False

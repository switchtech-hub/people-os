"""Test factories for person records.

Never use real staff data here - ``scripts/guardrails.py`` scans for it.
"""

import factory
import factory.django

from peopleos.apps.core.choices import NigerianState
from peopleos.apps.people.choices import Gender
from peopleos.apps.people.models import BankAccount, ContactDetail, NextOfKin, Person, StatutoryIdentity


class PersonFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Person

    legal_name = factory.Faker("name")
    preferred_name = ""
    gender = Gender.PREFER_NOT_TO_SAY
    is_active = True


class StatutoryIdentityFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = StatutoryIdentity

    person = factory.SubFactory(PersonFactory)
    nin = factory.Sequence(lambda n: f"{10000000000 + n}")
    tin = factory.Sequence(lambda n: f"{1000000000 + n}")
    state_of_residence = NigerianState.FCT
    pfa_name = "Example Pensions"
    rsa_pin = factory.Sequence(lambda n: f"PEN{n:012d}")


class BankAccountFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = BankAccount

    person = factory.SubFactory(PersonFactory)
    bank_name = "Example Bank"
    account_name = factory.Faker("name")
    account_number = factory.Sequence(lambda n: f"{1000000000 + n}")


class ContactDetailFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ContactDetail

    person = factory.SubFactory(PersonFactory)
    personal_email = factory.Sequence(lambda n: f"person{n}@example.test")
    phone = "0803 000 0000"
    residential_address = "1 Example Close, Abuja"


class NextOfKinFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = NextOfKin

    person = factory.SubFactory(PersonFactory)
    full_name = factory.Faker("name")
    relationship = "Sibling"
    phone = "0803 000 0001"
    is_primary = True

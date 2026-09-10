"""Test factories for accounts.

Never use real staff data here. ``scripts/guardrails.py`` scans for it, because
anything committed to a factory travels with every clone of this repository.
"""

from django.contrib.auth.models import Permission

import factory
import factory.django

from peopleos.apps.accounts.models import EntityMembership, User


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@example.test")
    full_name = factory.Faker("name")
    is_active = True

    @factory.post_generation
    def password(self, create, extracted, **kwargs):
        if not create:
            return
        self.set_password(extracted or "a-long-enough-test-password")
        self.save()

    @factory.post_generation
    def can_access(self, create, extracted, **kwargs):
        """Grant ``access_application`` unless the test asks for it withheld.

        Granted directly rather than through a role, so that tests about other
        behaviour do not have to care which role they picked. Pass
        ``can_access=False`` for a user whose access is suspended.
        """
        if not create or extracted is False:
            return
        self.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="accounts",
                codename="access_application",
            )
        )

    @factory.post_generation
    def role(self, create, extracted, **kwargs):
        """Assign a role group, e.g. ``UserFactory(role=roles.HR)``."""
        if not create or not extracted:
            return
        self.assign_role(extracted)


class SuperUserFactory(UserFactory):
    is_staff = True
    is_superuser = True


class EntityMembershipFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = EntityMembership

    user = factory.SubFactory(UserFactory)
    entity = factory.SubFactory("peopleos.apps.core.factories.EntityFactory")

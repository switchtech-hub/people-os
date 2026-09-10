"""Test factories for accounts.

Never use real staff data here. ``scripts/guardrails.py`` scans for it, because
anything committed to a factory travels with every clone of this repository.
"""

from django.contrib.auth.models import Permission

import factory
import factory.django

from peopleos.apps.accounts.models import User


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

        Every real role holds this permission, so granting it by default keeps
        tests about *other* behaviour from tripping over it. Pass
        ``can_access=False`` to build a user whose access is suspended.
        """
        if not create or extracted is False:
            return
        self.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="accounts",
                codename="access_application",
            )
        )


class SuperUserFactory(UserFactory):
    is_staff = True
    is_superuser = True

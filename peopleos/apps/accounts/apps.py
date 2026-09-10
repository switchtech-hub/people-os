from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_roles_after_migrate(sender, **kwargs) -> None:
    """Keep the role groups in step with roles.ROLE_PERMISSIONS.

    Runs on every migrate, so a deploy, a fresh database and a test database all
    end up with exactly the roles the table describes - no separate step for
    anyone to forget.

    Ordering note: Django creates a model's permissions in its own post_migrate
    receiver, connected before this one, and fires post_migrate per app in
    INSTALLED_APPS order. ``peopleos.apps.core`` is listed before
    ``peopleos.apps.accounts``, so every permission the table names already
    exists by the time this runs. ``test_roles.py`` asserts the outcome rather
    than trusting the reasoning.
    """
    from peopleos.apps.accounts.roles import sync_roles

    sync_roles()


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "peopleos.apps.accounts"
    label = "accounts"
    verbose_name = "Accounts"

    def ready(self) -> None:
        post_migrate.connect(_sync_roles_after_migrate, sender=self)

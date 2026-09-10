from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_roles_after_migrate(sender, **kwargs) -> None:
    """Keep the role groups in step with roles.ROLE_PERMISSIONS.

    Runs on every migrate, so a deploy, a fresh database and a test database all
    end up with exactly the roles the table describes.

    Connected for every project app rather than only for this one, and tolerant
    of permissions that do not exist yet. Django creates a model's permissions in
    its own post_migrate receiver and fires post_migrate per app in
    INSTALLED_APPS order, so a role naming ``people.view_person`` cannot be
    synced until the people app's turn has come round. Rather than depend on the
    order of that list - which broke the first time an app was added after this
    one - each pass syncs what it can and the final pass completes the set.

    Tolerance here would hide a typo, so it does not: ``test_roles.py`` asserts
    that every role ends up holding exactly what the table names, and a
    permission that never resolves fails there loudly.
    """
    if not getattr(sender, "name", "").startswith("peopleos."):
        return

    from peopleos.apps.accounts.roles import sync_roles

    sync_roles(allow_missing=True)


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "peopleos.apps.accounts"
    label = "accounts"
    verbose_name = "Accounts"

    def ready(self) -> None:
        post_migrate.connect(_sync_roles_after_migrate, dispatch_uid="peopleos.sync_roles")

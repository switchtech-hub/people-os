from django.apps import AppConfig


class LibSupportConfig(AppConfig):
    """Installed only by peopleos.settings.test."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "peopleos.lib.tests.support"
    label = "libsupport"

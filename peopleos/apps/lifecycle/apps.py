from django.apps import AppConfig


class LifecycleConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "peopleos.apps.lifecycle"
    label = "lifecycle"
    verbose_name = "Lifecycle"

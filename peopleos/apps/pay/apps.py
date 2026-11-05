from django.apps import AppConfig


class PayConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "peopleos.apps.pay"
    label = "pay"
    verbose_name = "Pay"

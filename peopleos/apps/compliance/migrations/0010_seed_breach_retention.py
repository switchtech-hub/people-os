"""A retention row for the breach register.

Blank, like the rest. How long a breach record is kept is a legal question and
one with an obvious tension in it: the register is evidence the Group handled
something properly, and keeping it forever is itself holding personal data about
whoever closed it.
"""

from django.db import migrations


def seed(apps, schema_editor):
    Rule = apps.get_model("compliance", "RetentionRule")
    Rule.objects.get_or_create(record_type="BREACH")


def unseed(apps, schema_editor):
    Rule = apps.get_model("compliance", "RetentionRule")
    Rule.objects.filter(record_type="BREACH", years__isnull=True, basis="").delete()


class Migration(migrations.Migration):
    dependencies = [("compliance", "0009_alter_retentionrule_record_type_breach_breachnote_and_more")]
    operations = [migrations.RunPython(seed, unseed)]

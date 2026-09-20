"""A retention row for the request itself.

The request is personal data, so it belongs on the schedule it produces. Blank,
like every other row: how long a subject access request is kept afterwards is a
legal question nobody has answered.
"""

from django.db import migrations


def seed(apps, schema_editor):
    Rule = apps.get_model("compliance", "RetentionRule")
    Rule.objects.get_or_create(record_type="SUBJECT_ACCESS")


def unseed(apps, schema_editor):
    Rule = apps.get_model("compliance", "RetentionRule")
    Rule.objects.filter(record_type="SUBJECT_ACCESS", years__isnull=True, basis="").delete()


class Migration(migrations.Migration):
    dependencies = [("compliance", "0007_alter_retentionrule_record_type_subjectaccessrequest")]
    operations = [migrations.RunPython(seed, unseed)]

"""One row per kind of personal data the Group holds, all of them blank.

**Deliberately blank.** How long an employment record is kept after somebody
leaves is a legal question, six years and seven years are both ordinary, and a
number invented here would be read as the answer. So this creates the list of
questions rather than the answers.

The list itself is not a judgement - it is what the codebase demonstrably holds,
and a test walks every model with a link to a person and fails if one of them is
not covered by a record type.
"""

from django.db import migrations

RECORD_TYPES = [
    "STAFF_RECORD",
    "EMPLOYMENT",
    "CHANGE_REQUEST",
    "ACCOUNT",
    "ACCESS_LOG",
    "DOCUMENT",
    "LEAVE",
    "CHECKLIST",
    "PROBATION",
    "EXIT_INTERVIEW",
    "ASSET_ISSUE",
    "ACKNOWLEDGEMENT",
    "STATUTORY_FILING",
]


def seed(apps, schema_editor):
    Rule = apps.get_model("compliance", "RetentionRule")
    for record_type in RECORD_TYPES:
        Rule.objects.get_or_create(record_type=record_type)


def unseed(apps, schema_editor):
    """Only the ones still unanswered.

    A row somebody has filled in is their work, and reversing a migration should
    not throw it away.
    """
    Rule = apps.get_model("compliance", "RetentionRule")
    Rule.objects.filter(record_type__in=RECORD_TYPES, years__isnull=True, basis="").delete()


class Migration(migrations.Migration):
    dependencies = [("compliance", "0005_retentionrule")]
    operations = [migrations.RunPython(seed, unseed)]

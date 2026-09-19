"""The six filings the Group makes, seeded.

These are **facts of Nigerian law**, not Group policy, which is the whole reason
they can be written down in a migration at all. A probation length could not be:
that is Phibi's to state and a default would be read as an answer.

What is deliberately *not* here is who files each one for each entity. That is a
fact about the Group, nobody has stated it, and `ObligationInstance.owner` is
left empty rather than guessed at.

Seeded rather than hard-coded because an obligation can change or be added - the
2023 Data Protection Act added the last one in this list - and HR should not need
a release to say so.
"""

from django.db import migrations

# name, authority, cadence, rule, value, month
OBLIGATIONS = [
    ("PAYE remittance", "FCT-IRS", "MONTHLY", "DAY_OF_NEXT_MONTH", 10, None),
    ("Pension contribution", "PenCom / the PFAs", "MONTHLY", "WORKING_DAYS_AFTER", 7, None),
    ("NHF contribution", "Federal Mortgage Bank of Nigeria", "MONTHLY", "MONTHS_AFTER", 1, None),
    ("NSITF contribution", "NSITF", "MONTHLY", "DAY_OF_NEXT_MONTH", 15, None),
    ("ITF contribution", "Industrial Training Fund", "ANNUAL", "FIXED_DATE_NEXT_YEAR", 1, 4),
    ("NDPC compliance audit return", "Nigeria Data Protection Commission", "ANNUAL", "FIXED_DATE_NEXT_YEAR", 31, 3),
]


def seed(apps, schema_editor):
    Obligation = apps.get_model("compliance", "StatutoryObligation")
    for name, authority, cadence, rule, value, month in OBLIGATIONS:
        Obligation.objects.update_or_create(
            name=name,
            defaults={
                "authority": authority,
                "cadence": cadence,
                "rule": rule,
                "rule_value": value,
                "rule_month": month,
                "is_active": True,
            },
        )


def unseed(apps, schema_editor):
    """Only the ones nothing has been filed against.

    A filing points at its obligation with PROTECT, so anything with history
    stays - which is the right outcome: reversing a migration should not be able
    to remove the thing a receipt refers to.
    """
    Obligation = apps.get_model("compliance", "StatutoryObligation")
    Obligation.objects.filter(name__in=[row[0] for row in OBLIGATIONS], instances__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("compliance", "0003_statutoryobligation_obligationinstance_and_more")]
    operations = [migrations.RunPython(seed, unseed)]

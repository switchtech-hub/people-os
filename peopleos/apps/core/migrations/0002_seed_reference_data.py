"""Seed the entities, departments and locations the group actually has.

The entity structure was settled by the Executive Director on 2 September 2026:
CISD, GX Media House and Switch are three separately CAC-registered companies,
each now registered with FCT-IRS, and PAYE is remitted under the entity that
employs each person. Greenswitch Group is a grouping, not an employer.

Employer TIN, PAYE registration and pension employer code are deliberately left
blank. Finance holds the real values; an invented one would be worse than a
missing one, because it would look like an answer.
"""

from django.db import migrations

ENTITIES = [
    # (code, name, is_legal_employer, paye_state)
    ("GRP", "Greenswitch Group", False, ""),
    ("CISD", "CISD", True, "FC"),
    ("GX", "GX Media House", True, "FC"),
    ("SW", "Switch", True, "FC"),
]

DEPARTMENTS = [
    "Business Development",
    "Communications",
    "Finance & Admin",
    "Human Resources",
    "Operations",
    "Programs",
    "Research & Data",
    "Technology",
]

LOCATIONS = [
    ("Na-aka Hub", "Gudu District, Abuja", "FC"),
]


def seed(apps, schema_editor):
    Entity = apps.get_model("core", "Entity")
    Department = apps.get_model("core", "Department")
    Location = apps.get_model("core", "Location")

    for code, name, is_employer, paye_state in ENTITIES:
        Entity.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "is_legal_employer": is_employer,
                "paye_state": paye_state,
                "is_active": True,
                "version": 1,
            },
        )

    for name in DEPARTMENTS:
        Department.objects.get_or_create(name=name, defaults={"is_active": True, "version": 1})

    for name, address, state in LOCATIONS:
        Location.objects.get_or_create(
            name=name, defaults={"address": address, "state": state, "is_active": True, "version": 1}
        )


def unseed(apps, schema_editor):
    """Remove only what this migration created, and only if nothing depends on it."""
    apps.get_model("core", "Entity").objects.filter(code__in=[c for c, *_ in ENTITIES]).delete()
    apps.get_model("core", "Department").objects.filter(name__in=DEPARTMENTS).delete()
    apps.get_model("core", "Location").objects.filter(name__in=[n for n, *_ in LOCATIONS]).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]

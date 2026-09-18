"""The Nigerian public holidays for 2026 and 2027, as far as they are knowable.

Two kinds of date are in here and the difference matters.

**Fixed and computable.** New Year, Workers' Day, Democracy Day, Independence
Day, Christmas, Boxing Day and the two Easter dates are certain years ahead.
They go in confirmed.

**Moon-dependent.** Eid al-Fitr, Eid al-Adha and Maulud move with the lunar
calendar and are declared by the Federal Government only days in advance, often
with the second day added or not. The dates below are estimates and are marked
unconfirmed, so that nothing in the system and nobody reading a calendar mistakes
them for gazetted fact. Correct them in the admin when the announcement comes.

Seeding them as though they were certain would be the same mistake as hard-coding
the calendar, arriving by a longer route: it would look right, and nobody would
check it until somebody's leave had already been counted wrongly.
"""

import datetime as dt

from django.db import migrations

CONFIRMED = [
    # 2026
    (dt.date(2026, 1, 1), "New Year's Day"),
    (dt.date(2026, 4, 3), "Good Friday"),
    (dt.date(2026, 4, 6), "Easter Monday"),
    (dt.date(2026, 5, 1), "Workers' Day"),
    (dt.date(2026, 6, 12), "Democracy Day"),
    (dt.date(2026, 10, 1), "Independence Day"),
    (dt.date(2026, 12, 25), "Christmas Day"),
    (dt.date(2026, 12, 26), "Boxing Day"),
    # 2027
    (dt.date(2027, 1, 1), "New Year's Day"),
    (dt.date(2027, 3, 26), "Good Friday"),
    (dt.date(2027, 3, 29), "Easter Monday"),
    (dt.date(2027, 5, 1), "Workers' Day"),
    (dt.date(2027, 6, 12), "Democracy Day"),
    (dt.date(2027, 10, 1), "Independence Day"),
    (dt.date(2027, 12, 25), "Christmas Day"),
    (dt.date(2027, 12, 26), "Boxing Day"),
]

ESTIMATED = [
    (dt.date(2026, 3, 20), "Eid al-Fitr"),
    (dt.date(2026, 3, 21), "Eid al-Fitr (second day)"),
    (dt.date(2026, 5, 27), "Eid al-Adha"),
    (dt.date(2026, 5, 28), "Eid al-Adha (second day)"),
    (dt.date(2026, 8, 26), "Maulud an-Nabi"),
    (dt.date(2027, 3, 10), "Eid al-Fitr"),
    (dt.date(2027, 3, 11), "Eid al-Fitr (second day)"),
    (dt.date(2027, 5, 17), "Eid al-Adha"),
    (dt.date(2027, 5, 18), "Eid al-Adha (second day)"),
    (dt.date(2027, 8, 15), "Maulud an-Nabi"),
]

ESTIMATE_NOTE = "Estimated. Moves with the moon and is gazetted days ahead - confirm and correct."


def seed(apps, schema_editor):
    PublicHoliday = apps.get_model("leave", "PublicHoliday")
    for date, name in CONFIRMED:
        PublicHoliday.objects.get_or_create(
            date=date, name=name, defaults={"is_confirmed": True}
        )
    for date, name in ESTIMATED:
        PublicHoliday.objects.get_or_create(
            date=date, name=name, defaults={"is_confirmed": False, "note": ESTIMATE_NOTE}
        )


def unseed(apps, schema_editor):
    PublicHoliday = apps.get_model("leave", "PublicHoliday")
    names = {name for _d, name in CONFIRMED + ESTIMATED}
    PublicHoliday.objects.filter(name__in=names, date__year__in=[2026, 2027]).delete()


class Migration(migrations.Migration):
    dependencies = [("leave", "0002_publicholiday")]
    operations = [migrations.RunPython(seed, unseed)]

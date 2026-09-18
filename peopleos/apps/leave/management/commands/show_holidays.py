"""Print the working calendar for a year, so it can be checked by eye.

Somebody should be able to see what the system believes without reading the
database, and should be able to see at a glance which dates are still estimates.
The moon-dependent ones are the whole reason this command exists.
"""

import datetime as dt
from typing import Any

from django.core.management.base import BaseCommand

from peopleos.apps.leave import calendar as cal


class Command(BaseCommand):
    help = "List the public holidays in a year, marking any that are not yet gazetted."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument("year", type=int, nargs="?", help="Defaults to next year.")

    def handle(self, *args: Any, **options: Any) -> None:
        year = options["year"] or dt.date.today().year
        holidays = list(cal.holidays_in(year))

        write = self.stdout.write
        write("")
        write(self.style.MIGRATE_HEADING(f"Public holidays in {year}"))
        if not holidays:
            write(self.style.WARNING("  None recorded. Leave will be counted as though none exist."))
            return

        for holiday in holidays:
            weekend = " (a weekend anyway)" if holiday.date.weekday() in cal.WEEKEND else ""
            mark = "" if holiday.is_confirmed else "  ← NOT YET GAZETTED"
            line = f"  {holiday.date:%a %d %b}  {holiday.name}{weekend}{mark}"
            write(line if holiday.is_confirmed else self.style.WARNING(line))

        unconfirmed = [h for h in holidays if not h.is_confirmed]
        write("")
        write(f"{len(holidays)} recorded, {len(unconfirmed)} still estimates.")
        if unconfirmed:
            write(
                self.style.WARNING(
                    "The estimates move with the moon and are gazetted days ahead. "
                    "Correct them in the admin as the announcements come."
                )
            )

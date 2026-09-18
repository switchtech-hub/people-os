"""Post the leave accrual that is owed.

Written so it does not care how often it is called. Run it hourly, monthly, or
twice by accident: each month is posted exactly once, and a month that went by
while nothing was running is posted late rather than never.

Same shape as send_expiry_alerts, and the same caveat: a run that finds nothing
to do and a scheduler that is not running look identical from outside. ADR-0010.
"""

from typing import Any

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Accrue leave for everybody employed. Idempotent; safe to run every hour."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument("--dry-run", action="store_true", help="Say what would be posted, post nothing.")
        parser.add_argument("--today", help="Pretend it is this date (YYYY-MM-DD).")

    def handle(self, *args: Any, **options: Any) -> None:
        from peopleos.apps.leave import ledger
        from peopleos.apps.leave.models import LeaveType

        today = timezone.localdate()
        if options["today"]:
            today = timezone.datetime.strptime(options["today"], "%Y-%m-%d").date()

        write = self.stdout.write
        write("")
        write(self.style.MIGRATE_HEADING(f"Leave accrual to {today:%d %B %Y}"))

        if not LeaveType.objects.active().filter(accrues=True).exists():
            write(self.style.WARNING("  No leave type accrues yet, so there is nothing to post."))
            write("  Configure the types at /admin/leave/leavetype/ once HR has confirmed them.")
            return

        run = ledger.accrue(today=today, dry_run=options["dry_run"])
        write(f"  {run.considered} person-and-type combinations in scope")
        write("")

        for person, leave_type, period, days in run.postings[:20]:
            verb = "would post" if options["dry_run"] else "posted"
            write(f"  {verb}: {days:+} days of {leave_type.name} for {person.display_name} ({period:%B %Y})")
        if len(run.postings) > 20:
            write(f"  ... and {len(run.postings) - 20} more")
        write("")

        if options["dry_run"]:
            write(self.style.NOTICE(f"{run.posted} entries would be posted. Nothing was written."))
            return

        write(f"{run.posted} entries posted, {run.days_posted:+} days. {run.already_posted} were already there.")

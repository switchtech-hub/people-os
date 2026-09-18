"""Send the expiry warnings that are owed.

Written so it does not care how often it is called. Run it hourly, daily, or
twice by accident: it sends what has not been sent and nothing else. That is the
whole design - see `documents/alerts.py`.

Nothing in this stack runs anything on a schedule yet. Whichever scheduler ends
up calling this, it needs no arguments and no coordination.
"""

from typing import Any

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Warn about documents coming up for expiry. Idempotent; safe to run every hour."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Say what would be sent and send nothing. Records nothing either.",
        )
        parser.add_argument(
            "--today",
            help="Pretend it is this date (YYYY-MM-DD). For checking a threshold without waiting for it.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        from peopleos.apps.documents import alerts

        today = timezone.localdate()
        if options["today"]:
            today = timezone.datetime.strptime(options["today"], "%Y-%m-%d").date()

        run = alerts.send_expiry_alerts(today=today, dry_run=options["dry_run"])

        write = self.stdout.write
        write("")
        write(self.style.MIGRATE_HEADING(f"Expiry alerts for {today:%d %B %Y}"))
        write(f"  thresholds: {', '.join(str(days) for days in alerts.thresholds())} days")
        write(f"  {run.considered} deadlines in scope: documents, contract ends, probation ends")
        write("")

        if run.sent:
            for deadline, threshold in run.sent:
                verb = "would warn" if options["dry_run"] else "warned"
                write(
                    f"  {verb}: {deadline.label} for {deadline.person.display_name}"
                    f" — {deadline.expires_on:%d %b %Y} ({threshold}-day threshold)"
                )
            write("")

        if options["dry_run"]:
            write(self.style.NOTICE(f"{run.emailed} would be sent. Nothing was sent and nothing recorded."))
            return

        write(f"{run.emailed} sent, {run.recorded} thresholds recorded.")
        if run.failed:
            write(self.style.ERROR(f"{run.failed} could not be sent. Nothing was recorded for those; run again."))
        if run.skipped_no_recipient:
            write(self.style.ERROR(f"{run.skipped_no_recipient} had nobody to send to. Is anybody in the HR role?"))

    # A run that finds nothing and a scheduler that is not running look identical
    # from outside. ADR-0010 raises what to do about that.

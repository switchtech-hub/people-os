"""Import the staff roster, reporting rather than repairing."""

import csv
from collections import Counter
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from peopleos.apps.people import importer
from peopleos.apps.people.importer import BLOCKER as BLOCKER_LABEL


class Command(BaseCommand):
    help = (
        "Import the staff roster from a CSV. Dry run by default - pass --apply to write. "
        "The source file is never committed; it holds real personal data."
    )

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument("path", help="CSV to read.")
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Actually write. Without this nothing is changed and you get the report only.",
        )
        parser.add_argument("--report", help="Write the exception report to this CSV as well.")

    def handle(self, *args: Any, **options: Any) -> None:
        path = Path(options["path"])
        if not path.exists():
            raise CommandError(f"No such file: {path}")

        rows = importer.read_rows(path)
        result = importer.run_import(rows, apply=options["apply"])

        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(f"Read {len(rows)} rows from {path.name}"))

        self._write_summary(result)
        self._write_blockers(result)
        self._write_reviews(result, verbosity=options["verbosity"])
        self._write_totals(result, apply=options["apply"])

        if options["report"]:
            self._write_report(Path(options["report"]), result)
            self.stdout.write(self.style.SUCCESS(f"Report written to {options['report']}"))

        if not options["apply"]:
            self.stdout.write("")
            self.stdout.write(
                self.style.NOTICE("Nothing was changed. Resolve the blockers with HR, then re-run with --apply.")
            )

    def _write_summary(self, result: importer.ImportResult) -> None:
        """Summary first. Eighty lines of "no start date" is honest and unusable;
        the shape of the problem is what somebody needs in order to act."""
        if not result.issues:
            return
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_LABEL("What needs deciding"))
        counts = Counter((i.severity, i.code) for i in result.issues)
        for (severity, code), count in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
            style = self.style.ERROR if severity == BLOCKER_LABEL else self.style.WARNING
            self.stdout.write(f"  {style(severity):<18} {code:<28} {count}")

    def _write_blockers(self, result: importer.ImportResult) -> None:
        if not result.blockers:
            return
        self.stdout.write("")
        self.stdout.write(self.style.ERROR(f"{len(result.blockers)} rows not imported:"))
        for issue in result.blockers:
            self.stdout.write(f"  {issue}")

    def _write_reviews(self, result: importer.ImportResult, *, verbosity: int) -> None:
        if not result.reviews:
            return
        self.stdout.write("")
        if verbosity >= 2:
            self.stdout.write(self.style.WARNING(f"{len(result.reviews)} imported but worth a look:"))
            for issue in result.reviews:
                self.stdout.write(f"  {issue}")
            return
        self.stdout.write(
            self.style.WARNING(
                f"{len(result.reviews)} imported but worth a look. "
                f"Re-run with -v 2 for the detail, or --report for a spreadsheet."
            )
        )

    def _write_totals(self, result: importer.ImportResult, *, apply: bool) -> None:
        self.stdout.write("")
        verb = "Wrote" if apply else "Would write"
        self.stdout.write(
            f"{verb}: {result.people_created} people, {result.employments_created} employments, "
            f"{result.assignments_created} assignments. "
            f"{result.people_matched} already on the register, {result.rows_skipped} rows skipped."
        )

    def _write_report(self, path: Path, result: importer.ImportResult) -> None:
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["row", "severity", "code", "person", "detail"])
            for issue in result.issues:
                writer.writerow([issue.row, issue.severity, issue.code, issue.person, issue.detail])

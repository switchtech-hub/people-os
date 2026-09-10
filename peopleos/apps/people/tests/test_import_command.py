"""The import command: what it prints, and what it refuses to do by accident."""

import csv
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError

import pytest

from peopleos.apps.people.models import Person
from peopleos.apps.people.tests.test_importer import HEADER, _row

pytestmark = pytest.mark.django_db


def _file(tmp_path, rows, name="roster.csv"):
    path = tmp_path / name
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: v for k, v in row.items() if k in HEADER})
    return path


def _run(path, *args):
    out = StringIO()
    call_command("import_roster", str(path), *args, stdout=out)
    return out.getvalue()


class TestSafetyByDefault:
    def test_it_is_a_dry_run_unless_told_otherwise(self, tmp_path):
        """An import that writes on the first careless invocation is a trap."""
        output = _run(_file(tmp_path, [_row(reports_to_email="")]))

        assert Person.objects.count() == 0
        assert "Nothing was changed" in output
        assert "Would write" in output

    def test_apply_actually_writes(self, tmp_path):
        output = _run(_file(tmp_path, [_row(reports_to_email="")]), "--apply")

        assert Person.objects.count() == 1
        assert "Wrote" in output

    def test_a_missing_file_is_a_clear_error(self, tmp_path):
        with pytest.raises(CommandError, match="No such file"):
            _run(tmp_path / "nowhere.csv")


class TestWhatItReports:
    def test_it_leads_with_a_summary_rather_than_eighty_lines(self, tmp_path):
        """Detail is honest and unusable; the shape of the problem is actionable."""
        rows = [_row(reports_to_email="", state_of_residence="") for _ in range(5)]
        output = _run(_file(tmp_path, rows))

        assert "What needs deciding" in output
        assert "no_state_of_residence" in output
        assert "Re-run with -v 2 for the detail" in output

    def test_detail_is_available_when_asked_for(self, tmp_path):
        rows = [_row(reports_to_email="", state_of_residence="")]
        output = _run(_file(tmp_path, rows), "-v", "2")
        assert "imported but worth a look:" in output

    def test_blockers_are_always_listed_in_full(self, tmp_path):
        """These stop a row being imported, so they are never summarised away."""
        rows = [_row(reports_to_email="", employer_code="NOPE")]
        output = _run(_file(tmp_path, rows))

        assert "1 rows not imported" in output
        assert "unknown_employer" in output

    def test_it_can_write_the_report_as_a_spreadsheet(self, tmp_path):
        report = tmp_path / "exceptions.csv"
        _run(_file(tmp_path, [_row(reports_to_email="")]), "--report", str(report))

        with report.open() as handle:
            rows = list(csv.DictReader(handle))
        assert rows and set(rows[0]) == {"row", "severity", "code", "person", "detail"}

    def test_a_file_with_no_rows_asks_no_questions_and_does_not_crash(self, tmp_path):
        """The header-only case, which is what a bad export looks like.

        It is also the only genuinely clean file: any real roster raises at
        least one review, because whoever sits at the top of the org chart has
        no supervisor to record.
        """
        output = _run(_file(tmp_path, []))

        assert "Read 0 rows" in output
        assert "What needs deciding" not in output
        assert "worth a look" not in output
        assert Person.objects.count() == 0

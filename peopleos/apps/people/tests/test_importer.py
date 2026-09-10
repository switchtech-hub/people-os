"""The roster import.

Its whole job is to report rather than repair. The source data has conflicts
that are decisions for HR, and a migration that quietly picked an answer would
bury exactly the questions the register exists to settle.

No real staff data appears here - `scripts/guardrails.py` would refuse it, and
the source file is never committed for the same reason.
"""

import csv
import datetime as dt
import itertools

import pytest

from peopleos.apps.core.models import Entity
from peopleos.apps.people import importer
from peopleos.apps.people.models import Assignment, Employment, Person

pytestmark = pytest.mark.django_db

HEADER = [
    "legal_name",
    "preferred_name",
    "email",
    "employer_code",
    "assignment_entity_code",
    "department",
    "reports_to_email",
    "contract_type",
    "start_date",
    "state_of_residence",
    "allocation_percentage",
]


_ROW_NUMBER = itertools.count(2)


def _row(**overrides) -> dict:
    """One row as `read_rows` would hand it over, row number included."""
    row = {
        "_row": next(_ROW_NUMBER),
        "legal_name": "Ada Sample",
        "preferred_name": "",
        "email": "ada@example.test",
        "employer_code": "CISD",
        "assignment_entity_code": "CISD",
        "department": "Research & Data",
        "reports_to_email": "",
        "contract_type": "FULL_TIME",
        "start_date": "2026-01-01",
        "state_of_residence": "FC",
        "allocation_percentage": "100",
    }
    row.update(overrides)
    return row


def _write(tmp_path, rows):
    path = tmp_path / "roster.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: v for k, v in row.items() if k in HEADER})
    return path


def _codes(rows, severity=None):
    issues = importer.check_rows(rows)
    return {i.code for i in issues if severity is None or i.severity == severity}


class TestReadingTheFile:
    def test_it_reads_rows_and_keeps_the_spreadsheet_row_numbers(self, tmp_path):
        rows = importer.read_rows(_write(tmp_path, [_row(), _row(email="b@example.test")]))
        assert [r["_row"] for r in rows] == [2, 3]  # row 1 is the header

    def test_it_trims_whitespace(self, tmp_path):
        rows = importer.read_rows(_write(tmp_path, [_row(legal_name="  Ada Sample  ")]))
        assert rows[0]["legal_name"] == "Ada Sample"

    def test_a_file_missing_required_columns_is_refused(self, tmp_path):
        path = tmp_path / "bad.csv"
        path.write_text("legal_name\nAda Sample\n")
        with pytest.raises(ValueError, match="missing required columns"):
            importer.read_rows(path)


class TestWhatItRefusesToImport:
    def test_a_row_with_no_name(self, tmp_path):
        assert "no_name" in _codes([_row(legal_name="")])

    def test_one_address_used_by_two_people(self):
        assert "one_address_two_names" in _codes([_row(), _row(legal_name="Someone Else")])

    def test_a_person_with_no_email_and_a_name_of_their_own_is_fine(self):
        """Three people on the roster have no address yet. That is not an error."""
        codes = _codes([_row(email="", reports_to_email="", state_of_residence="FC")])
        assert codes == {"no_reporting_line"}

    def test_the_same_row_twice_is_a_copy(self):
        """Same address, same entity. One of them is a paste, not a second job."""
        assert "duplicate_row" in _codes([_row(), _row()])

    def test_one_person_across_two_entities_is_not_a_duplicate(self):
        """The central case the allocation workbook exists to express.

        A shared services person is on two rows, one per entity, with the
        split in the allocation column. Refusing the second row as a duplicate
        would drop exactly the arrangement the register is meant to record.
        """
        rows = [
            _row(assignment_entity_code="CISD", allocation_percentage="60", reports_to_email=""),
            _row(assignment_entity_code="SW", allocation_percentage="40", reports_to_email=""),
        ]
        assert _codes(rows, importer.BLOCKER) == set()

    def test_one_person_under_two_employers(self):
        rows = [_row(), _row(employer_code="GX", assignment_entity_code="GX")]
        assert "two_employers" in _codes(rows)

    def test_one_name_under_two_employers_with_different_addresses(self):
        """The case the email check misses: a group account on one domain and a
        work account on another. Left undetected, the same human is imported
        twice, under two employers, silently."""
        rows = [
            _row(email="ada@example.test", employer_code="GX", assignment_entity_code="GX"),
            _row(email="ada@other.test", employer_code="SW", assignment_entity_code="SW"),
        ]
        codes = _codes(rows, importer.BLOCKER)
        assert "same_name_two_employers" in codes

    def test_an_entity_that_does_not_employ_anyone(self):
        assert "not_a_legal_employer" in _codes([_row(employer_code="GRP")])

    def test_an_unknown_entity_code(self):
        assert "unknown_employer" in _codes([_row(employer_code="NOPE")])

    def test_a_supervisor_who_is_not_in_the_file(self):
        assert "supervisor_not_in_file" in _codes([_row(reports_to_email="ghost@example.test")])

    def test_somebody_reporting_to_themselves(self):
        assert "reports_to_self" in _codes([_row(reports_to_email="ada@example.test")])

    def test_a_date_it_cannot_read(self):
        assert "unreadable_start_date" in _codes([_row(start_date="last Michaelmas")])

    def test_a_state_that_is_not_one_of_the_37(self):
        assert "unknown_state" in _codes([_row(state_of_residence="ZZ")])

    def test_a_contract_type_we_do_not_hold(self):
        assert "unknown_contract_type" in _codes([_row(contract_type="FREELANCE")])


class TestWhatItImportsButFlags:
    def test_a_start_date_that_is_almost_certainly_a_typo(self):
        """The workbook holds one reading August 2004."""
        codes = _codes([_row(start_date="2004-08-01")], importer.REVIEW)
        assert "implausible_start_date" in codes

    def test_a_start_date_in_the_future(self):
        future = (dt.date.today() + dt.timedelta(days=365)).isoformat()
        assert "future_start_date" in _codes([_row(start_date=future)], importer.REVIEW)

    def test_no_state_of_residence(self):
        assert "no_state_of_residence" in _codes([_row(state_of_residence="")], importer.REVIEW)

    def test_no_reporting_line(self):
        assert "no_reporting_line" in _codes([_row(reports_to_email="")], importer.REVIEW)

    def test_a_department_we_do_not_hold(self):
        assert "unknown_department" in _codes([_row(department="Skunkworks")], importer.REVIEW)

    def test_employed_by_one_entity_and_assigned_to_another(self):
        """Legitimate - four people on the roster are like this - but decided."""
        codes = _codes([_row(employer_code="CISD", assignment_entity_code="SW")], importer.REVIEW)
        assert "employed_by_one_assigned_to_another" in codes

    def test_shares_that_do_not_total_100(self):
        rows = [_row(allocation_percentage="60"), _row(email="ada@example.test", allocation_percentage="30")]
        assert "allocation_not_100" in _codes(rows, importer.REVIEW)

    def test_a_clean_row_raises_nothing(self):
        assert _codes([_row(reports_to_email="", state_of_residence="FC")]) == {"no_reporting_line"}


class TestRunningIt:
    def _rows(self):
        return [
            _row(legal_name="Lead Person", email="lead@example.test", reports_to_email=""),
            _row(legal_name="Report Person", email="report@example.test", reports_to_email="lead@example.test"),
        ]

    def test_a_dry_run_changes_nothing(self):
        result = importer.run_import(self._rows(), apply=False)

        assert result.people_created == 2
        assert Person.objects.count() == 0
        assert Employment.objects.count() == 0

    def test_applying_creates_the_register(self):
        result = importer.run_import(self._rows(), apply=True)

        assert Person.objects.count() == 2
        assert Employment.objects.count() == 2
        assert Assignment.objects.count() == 2
        assert result.employments_created == 2

    def test_it_resolves_reporting_lines_after_everyone_exists(self):
        importer.run_import(self._rows(), apply=True)

        report = Person.objects.get(legal_name="Report Person")
        lead = Person.objects.get(legal_name="Lead Person")
        assert report.assignments.current().get().reports_to == lead

    def test_running_it_twice_changes_nothing_the_second_time(self):
        importer.run_import(self._rows(), apply=True)
        before = (Person.objects.count(), Employment.objects.count(), Assignment.objects.count())

        second = importer.run_import(self._rows(), apply=True)

        assert (Person.objects.count(), Employment.objects.count(), Assignment.objects.count()) == before
        assert second.people_matched == 2
        assert second.people_created == 0

    def test_a_blocked_row_is_skipped_and_the_rest_still_import(self):
        rows = self._rows() + [_row(legal_name="Broken Person", email="broken@example.test", employer_code="NOPE")]
        result = importer.run_import(rows, apply=True)

        assert result.rows_skipped == 1
        assert Person.objects.count() == 2
        assert not Person.objects.filter(legal_name="Broken Person").exists()

    def test_the_employer_comes_from_the_file_not_the_email_domain(self):
        """Three people on the real roster work for Switch on a CISD address.
        Inferring the employer from the domain would put them in the wrong
        company, on the wrong PAYE return."""
        rows = [
            _row(
                legal_name="Cross Domain",
                email="someone@cisdnigeria-example.test",
                employer_code="SW",
                assignment_entity_code="SW",
                reports_to_email="",
            )
        ]
        importer.run_import(rows, apply=True)

        assert Person.objects.get(legal_name="Cross Domain").employments.get().employer == Entity.objects.get(code="SW")


class TestTheRemainingRules:
    def test_the_same_name_twice_with_no_email_to_tell_them_apart(self):
        rows = [_row(email=""), _row(email="")]
        assert "duplicate_name" in _codes(rows, importer.BLOCKER)

    def test_no_employing_entity(self):
        """Finance's list is authoritative here, and there is no guessing it."""
        assert "no_employer" in _codes([_row(employer_code="")], importer.BLOCKER)

    def test_no_entity_for_the_work(self):
        assert "no_assignment_entity" in _codes([_row(assignment_entity_code="")], importer.BLOCKER)

    def test_an_unknown_entity_for_the_work(self):
        codes = _codes([_row(assignment_entity_code="NOPE")], importer.BLOCKER)
        assert "unknown_assignment_entity" in codes

    def test_no_start_date(self):
        assert "no_start_date" in _codes([_row(start_date="")], importer.REVIEW)

    def test_no_contract_type(self):
        assert "no_contract_type" in _codes([_row(contract_type="")], importer.REVIEW)

    def test_an_unreadable_allocation_does_not_crash_the_check(self):
        """A stray value in one column must not stop the whole file being read."""
        importer.check_rows([_row(allocation_percentage="most of it")])

    def test_dates_are_read_in_the_shapes_spreadsheets_produce(self):
        for value, expected in (
            ("2026-01-31", dt.date(2026, 1, 31)),
            ("31/01/2026", dt.date(2026, 1, 31)),
            ("Jan 2026", dt.date(2026, 1, 1)),
            ("January 2026", dt.date(2026, 1, 1)),
        ):
            assert importer._parse_date(value) == expected

    def test_a_person_already_on_the_register_is_matched_not_duplicated(self):
        from peopleos.apps.people.factories import PersonFactory

        PersonFactory(legal_name="Already Here")
        result = importer.run_import(
            [_row(legal_name="Already Here", email="here@example.test", reports_to_email="")],
            apply=True,
        )

        assert result.people_matched == 1
        assert result.people_created == 0
        assert Person.objects.filter(legal_name="Already Here").count() == 1

    def test_an_issue_prints_as_a_readable_line(self):
        issue = importer.Issue(7, importer.BLOCKER, "no_name", "Somebody", "It has no name.")
        text = str(issue)
        assert "row   7" in text and "blocker" in text and "no_name" in text

    def test_a_supervisor_who_was_blocked_leaves_the_reporting_line_empty(self):
        """Rather than crash, or point at somebody who was never imported."""
        rows = [
            _row(legal_name="Blocked Lead", email="lead@example.test", employer_code="NOPE", reports_to_email=""),
            _row(legal_name="Their Report", email="report@example.test", reports_to_email="lead@example.test"),
        ]
        importer.run_import(rows, apply=True)

        report = Person.objects.get(legal_name="Their Report")
        assert report.assignments.current().get().reports_to is None

    def test_two_rows_for_one_human_never_make_them_their_own_supervisor(self):
        """Same name, two addresses, one pointing at the other.

        Both rows match the same Person - that is the point of matching on
        legal name - so the reporting line would close into a loop. An
        assignment reporting to itself is refused by the model, and would be
        nonsense on the org chart even if it were not.
        """
        from peopleos.apps.people.factories import PersonFactory

        PersonFactory(legal_name="Twice Listed")
        rows = [
            _row(legal_name="Twice Listed", email="group@example.test", reports_to_email=""),
            _row(legal_name="Twice Listed", email="work@example.test", reports_to_email="group@example.test"),
        ]
        importer.run_import(rows, apply=True)

        person = Person.objects.get(legal_name="Twice Listed")
        assert person.assignments.current().get().reports_to is None

    def test_a_person_split_across_entities_gets_one_employment_and_two_assignments(self):
        """One human, one payslip, two places the work lands.

        The employment is what Finance pays; the assignments are what the org
        chart shows. Creating two employments here would put the same person
        on two payrolls.
        """
        rows = [
            _row(
                legal_name="Shared Services",
                email="shared@example.test",
                employer_code="CISD",
                assignment_entity_code="CISD",
                allocation_percentage="60",
                reports_to_email="",
            ),
            _row(
                legal_name="Shared Services",
                email="shared@example.test",
                employer_code="CISD",
                assignment_entity_code="SW",
                allocation_percentage="40",
                reports_to_email="",
            ),
        ]
        result = importer.run_import(rows, apply=True)

        person = Person.objects.get(legal_name="Shared Services")
        assert result.people_created == 1
        assert person.employments.count() == 1
        assert sorted(a.allocation_percentage for a in person.assignments.current()) == [40, 60]
        assert {a.entity.code for a in person.assignments.current()} == {"CISD", "SW"}

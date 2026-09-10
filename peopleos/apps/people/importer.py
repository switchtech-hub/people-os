"""Reading the staff roster in from a spreadsheet.

The rule this module exists to enforce is that **it reports rather than
repairs**. The source data has a hire date reading 2004, a person appearing
under two entities, and several rows the two source lists disagree about. Every
one of those is a decision for HR, and a migration that quietly picked an answer
would bury exactly the questions the register is meant to settle.

So: two severities. A `blocker` means the row is not imported and somebody must
say what it should be. A `review` means the row is imported and somebody should
look at it. Nothing is silently corrected, and nothing is silently dropped.

The source file is never committed. It is a list of real people's names,
addresses and identifiers, and it belongs wherever HR keeps it - not in a
repository that every future developer clones.
"""

from __future__ import annotations

import csv
import datetime as dt
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction

from peopleos.apps.core.choices import NigerianState
from peopleos.apps.core.models import Department, Entity
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.models import Assignment, Employment, Person

BLOCKER = "blocker"
REVIEW = "review"

#: A start date before this is almost certainly a typing error rather than a
#: forty-year service record. The workbook holds one reading August 2004.
EARLIEST_PLAUSIBLE_START = dt.date(2015, 1, 1)

REQUIRED_COLUMNS = {"legal_name", "employer_code", "assignment_entity_code"}


@dataclass(frozen=True)
class Issue:
    """One thing a person needs to decide about one row."""

    row: int
    severity: str
    code: str
    person: str
    detail: str

    def __str__(self) -> str:
        return f"row {self.row:>3}  {self.severity:<7} {self.code:<24} {self.person:<28} {self.detail}"


@dataclass
class ImportResult:
    people_created: int = 0
    people_matched: int = 0
    employments_created: int = 0
    assignments_created: int = 0
    rows_skipped: int = 0
    issues: list[Issue] = field(default_factory=list)

    @property
    def blockers(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == BLOCKER]

    @property
    def reviews(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == REVIEW]


def read_rows(path: Path) -> list[dict]:
    """Read the file, trimming whitespace and keeping the original row numbers."""
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"The file is missing required columns: {', '.join(sorted(missing))}")
        rows = []
        for number, raw in enumerate(reader, start=2):  # row 1 is the header
            row = {k: (v or "").strip() for k, v in raw.items() if k}
            row["_row"] = number
            rows.append(row)
    return rows


def _parse_date(value: str) -> dt.date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%b %Y", "%B %Y"):
        try:
            parsed = dt.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
        return parsed.replace(day=1) if fmt in ("%b %Y", "%B %Y") else parsed
    return None


@dataclass
class _Context:
    """Everything the per-row checks need, worked out once over the whole file."""

    entities: dict
    departments: dict
    states: dict
    contract_types: set
    duplicate_emails: set
    duplicate_names: set
    names_by_email: dict
    assignments_by_email: dict
    known_emails: set
    employers_by_person: dict
    employers_by_name: dict
    emails_by_name: dict
    allocation_by_person: dict
    seen_conflict: set = field(default_factory=set)


def _build_context(rows: list[dict]) -> _Context:
    emails = [r.get("email", "").lower() for r in rows if r.get("email")]
    names = [r["legal_name"].lower() for r in rows if r.get("legal_name")]

    employers_by_person: dict[str, set[str]] = defaultdict(set)
    allocation_by_person: dict[str, int] = defaultdict(int)
    # Grouped by name as well as by email: one person can appear under two
    # addresses - a group account on one domain and a work account on another -
    # and keying only on email would let the same human be imported twice, under
    # two employers, without a word.
    employers_by_name: dict[str, set[str]] = defaultdict(set)
    emails_by_name: dict[str, set[str]] = defaultdict(set)
    # One address can legitimately appear on several rows - that is how the
    # workbook expresses a person split across entities - so what matters is
    # not how often it appears but whether those rows agree about who they are
    # and which entity the work is for.
    names_by_email: dict[str, set[str]] = defaultdict(set)
    assignments_by_email: Counter = Counter()

    for row in rows:
        key = row.get("email", "").lower() or row.get("legal_name", "").lower()
        name = row.get("legal_name", "").strip().lower()
        employer = row.get("employer_code", "").upper()
        if employer:
            employers_by_person[key].add(employer)
            if name:
                employers_by_name[name].add(employer)
        if name and row.get("email"):
            emails_by_name[name].add(row["email"].lower())
        email = row.get("email", "").lower()
        if email:
            if name:
                names_by_email[email].add(name)
            assignments_by_email[(email, row.get("assignment_entity_code", "").upper())] += 1
        try:
            allocation_by_person[key] += int(row.get("allocation_percentage") or 100)
        except ValueError:
            pass

    return _Context(
        entities={e.code: e for e in Entity.objects.all()},
        departments={d.name.lower(): d for d in Department.objects.all()},
        states=dict(NigerianState.choices),
        contract_types={c.value for c in ContractType},
        duplicate_emails={e for e, n in Counter(emails).items() if n > 1},
        names_by_email=names_by_email,
        assignments_by_email=assignments_by_email,
        duplicate_names={n for n, c in Counter(names).items() if c > 1},
        known_emails=set(emails),
        employers_by_person=employers_by_person,
        employers_by_name=employers_by_name,
        emails_by_name=emails_by_name,
        allocation_by_person=allocation_by_person,
    )


def _check_identity(row: dict, ctx: _Context, add) -> None:
    """Who this row is about, and whether the file agrees with itself.

    An address on more than one row is not by itself a duplicate. Somebody
    working across two entities gets a row per entity - that is what the
    allocation column is for - and treating the second row as a duplicate
    would refuse to import the split working arrangement the register exists
    to record. Two rows conflict only if they disagree about the person's
    name, or if they claim the same entity twice.
    """
    if not row.get("legal_name"):
        add(BLOCKER, "no_name", "The row has no legal name.")

    email = row.get("email", "").lower()
    if not email:
        if row.get("legal_name", "").lower() in ctx.duplicate_names:
            add(BLOCKER, "duplicate_name", "The same name appears twice with no email to tell them apart.")
        return

    if email not in ctx.duplicate_emails:
        return

    if len(ctx.names_by_email.get(email, set())) > 1:
        add(
            BLOCKER,
            "one_address_two_names",
            f"{row['email']} is used by "
            + " and ".join(sorted(n.title() for n in ctx.names_by_email[email]))
            + ". One address cannot stand for two people.",
        )
    elif ctx.assignments_by_email[(email, row.get("assignment_entity_code", "").upper())] > 1:
        add(
            BLOCKER,
            "duplicate_row",
            f"{row['email']} is recorded twice against the same entity. One of these rows is a copy.",
        )


def _check_employer(row: dict, ctx: _Context, add) -> None:
    employer = row.get("employer_code", "").upper()
    if not employer:
        add(BLOCKER, "no_employer", "No employing entity given. Finance's list is authoritative here.")
        return
    if employer not in ctx.entities:
        add(BLOCKER, "unknown_employer", f"There is no entity with code {employer!r}.")
        return
    if not ctx.entities[employer].is_legal_employer:
        add(BLOCKER, "not_a_legal_employer", f"{ctx.entities[employer].name} does not employ anyone.")


def _check_one_employer_per_person(row: dict, ctx: _Context, add) -> None:
    key = row.get("email", "").lower() or row.get("legal_name", "").lower()
    name_key = row.get("legal_name", "").strip().lower()

    if len(ctx.employers_by_person[key]) > 1 and key not in ctx.seen_conflict:
        ctx.seen_conflict.add(key)
        add(
            BLOCKER,
            "two_employers",
            "Listed under more than one employer: "
            + ", ".join(sorted(ctx.employers_by_person[key]))
            + ". One person has one employer at a time.",
        )
    elif len(ctx.employers_by_name.get(name_key, set())) > 1 and name_key not in ctx.seen_conflict:
        ctx.seen_conflict.add(name_key)
        add(
            BLOCKER,
            "same_name_two_employers",
            "This name appears under "
            + " and ".join(sorted(ctx.employers_by_name[name_key]))
            + " with different email addresses ("
            + ", ".join(sorted(ctx.emails_by_name.get(name_key, {"none"})))
            + "). Either one person is on two lists, or two people share a name.",
        )


def _check_assignment(row: dict, ctx: _Context, add) -> None:
    assignment = row.get("assignment_entity_code", "").upper()
    employer = row.get("employer_code", "").upper()

    if not assignment:
        add(BLOCKER, "no_assignment_entity", "No entity for the work itself.")
        return
    if assignment not in ctx.entities:
        add(BLOCKER, "unknown_assignment_entity", f"There is no entity with code {assignment!r}.")
        return
    if employer and employer in ctx.entities and assignment != employer:
        add(
            REVIEW,
            "employed_by_one_assigned_to_another",
            f"Employed by {employer}, assigned to {assignment}. Legitimate, but somebody decided it.",
        )

    department = row.get("department", "")
    if department and department.lower() not in ctx.departments:
        add(REVIEW, "unknown_department", f"{department!r} is not a department we hold.")


def _check_supervisor(row: dict, ctx: _Context, add) -> None:
    supervisor = row.get("reports_to_email", "").lower()
    if not supervisor:
        add(REVIEW, "no_reporting_line", "Nobody recorded as their supervisor.")
    elif supervisor not in ctx.known_emails:
        add(BLOCKER, "supervisor_not_in_file", f"Reports to {supervisor}, who is not in this file.")
    elif supervisor == row.get("email", "").lower():
        add(BLOCKER, "reports_to_self", "Recorded as reporting to themselves.")


def _check_start_date(row: dict, add) -> None:
    start = row.get("start_date", "")
    if not start:
        add(REVIEW, "no_start_date", "No start date.")
        return
    parsed = _parse_date(start)
    if parsed is None:
        add(BLOCKER, "unreadable_start_date", f"Cannot read {start!r} as a date.")
    elif parsed < EARLIEST_PLAUSIBLE_START:
        add(REVIEW, "implausible_start_date", f"{parsed} - almost certainly a typing error.")
    elif parsed > dt.date.today():
        add(REVIEW, "future_start_date", f"{parsed} is in the future.")


def _check_contract_and_state(row: dict, ctx: _Context, add) -> None:
    contract = row.get("contract_type", "").upper()
    if not contract:
        add(REVIEW, "no_contract_type", "No contract type; will be recorded as full-time.")
    elif contract not in ctx.contract_types:
        add(BLOCKER, "unknown_contract_type", f"{contract!r} is not a contract type we hold.")

    state = row.get("state_of_residence", "").upper()
    if not state:
        add(
            REVIEW,
            "no_state_of_residence",
            "PAYE is remitted to the state this person lives in, so this is needed.",
        )
    elif state not in ctx.states:
        add(BLOCKER, "unknown_state", f"{state!r} is not one of the 36 states or the FCT.")


def _check_allocation(row: dict, ctx: _Context, add) -> None:
    key = row.get("email", "").lower() or row.get("legal_name", "").lower()
    if ctx.allocation_by_person[key] != 100 and key not in ctx.seen_conflict:
        add(REVIEW, "allocation_not_100", f"Their shares total {ctx.allocation_by_person[key]}%, not 100%.")


def check_rows(rows: list[dict]) -> list[Issue]:
    """Everything wrong with the file, before anything is written."""
    ctx = _build_context(rows)
    issues: list[Issue] = []

    for row in rows:
        number = row["_row"]
        who = row.get("legal_name") or row.get("email") or "(unnamed)"

        def add(severity: str, code: str, detail: str, _n=number, _w=who) -> None:
            issues.append(Issue(_n, severity, code, _w, detail))

        _check_identity(row, ctx, add)
        _check_employer(row, ctx, add)
        _check_one_employer_per_person(row, ctx, add)
        _check_assignment(row, ctx, add)
        _check_supervisor(row, ctx, add)
        _check_start_date(row, add)
        _check_contract_and_state(row, ctx, add)
        _check_allocation(row, ctx, add)

    return issues


def _person_key(row: dict) -> str:
    return row.get("email", "").lower() or row["legal_name"].lower()


def _upsert_people(rows, blocked, result, *, apply: bool) -> dict:
    people: dict[str, Person] = {}
    for row in rows:
        if row["_row"] in blocked:
            result.rows_skipped += 1
            continue
        key = _person_key(row)
        person = people.get(key) or Person.objects.filter(legal_name=row["legal_name"]).first()
        if person is None:
            result.people_created += 1
            if apply:
                person = Person.objects.create(
                    legal_name=row["legal_name"], preferred_name=row.get("preferred_name", "")
                )
        else:
            result.people_matched += 1
        if person is not None:
            people[key] = person
    return people


def _create_employment_and_assignment(rows, blocked, people, result) -> None:
    entities = {e.code: e for e in Entity.objects.all()}
    departments = {d.name.lower(): d for d in Department.objects.all()}

    for row in rows:
        if row["_row"] in blocked:
            continue
        person = people[_person_key(row)]
        start = _parse_date(row.get("start_date", "")) or dt.date.today()

        if not person.employments.exists():
            Employment.objects.create(
                person=person,
                employer=entities[row["employer_code"].upper()],
                contract_type=row.get("contract_type", "").upper() or ContractType.FULL_TIME,
                start_date=start,
            )
            result.employments_created += 1

        entity = entities[row["assignment_entity_code"].upper()]
        if not person.assignments.current().filter(entity=entity).exists():
            Assignment.objects.create(
                person=person,
                entity=entity,
                department=departments.get(row.get("department", "").lower()),
                allocation_percentage=int(row.get("allocation_percentage") or 100),
                effective_from=start,
            )
            result.assignments_created += 1


def _resolve_reporting_lines(rows, blocked, people) -> None:
    """Last, because everyone has to exist before anyone can point at them.

    A supervisor whose own row was blocked simply leaves the line empty - the
    data-quality report picks that up rather than the import crashing.
    """
    for row in rows:
        if row["_row"] in blocked:
            continue
        supervisor_key = row.get("reports_to_email", "").lower()
        if not supervisor_key or supervisor_key not in people:
            continue
        person, supervisor = people[_person_key(row)], people[supervisor_key]
        if person.pk == supervisor.pk:
            continue
        person.assignments.current().filter(reports_to__isnull=True).update(reports_to=supervisor)


@transaction.atomic
def run_import(rows: list[dict], *, apply: bool = False) -> ImportResult:
    """Import what is safe to import. Skip what is not. Report everything.

    Idempotent: a person already on the register is matched, not duplicated, and
    an employment or assignment that already exists is left alone.
    """
    result = ImportResult(issues=check_rows(rows))
    blocked = {issue.row for issue in result.blockers}

    people = _upsert_people(rows, blocked, result, apply=apply)
    if not apply:
        return result

    _create_employment_and_assignment(rows, blocked, people, result)
    _resolve_reporting_lines(rows, blocked, people)
    return result

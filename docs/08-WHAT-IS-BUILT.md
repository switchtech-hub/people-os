# What is built — as at 10 September 2026

A plain statement of what exists, what it does, and what it deliberately does
not do yet. Written at the end of Stage 2, before Stage 3 begins.

For how to try it yourself, see `docs/09-TESTING-WALKTHROUGH.md`.

---

## The short version

Stages 0, 1 and 2 are complete and merged. Sixteen pull requests, 732 tests,
100% coverage, twelve automated guardrails.

The system can hold the staff register: who someone is, who employs them, whose
work they do, what they are paid, who they report to, and what they may change
about themselves. It knows who is allowed to see each of those things, and it
records who looked.

It cannot yet hold a document, book a day's leave, run a disciplinary case or
produce a payslip. Those are Stages 3 to 9.

---

## Stage 0 — Foundations

Django 5.2 LTS, Python 3.12, PostgreSQL 16. The house layout from
`DEVELOPMENT_GUIDELINES.md` §2.

- **`ProjectBaseModel`** — UUID primary keys, created/modified audit fields,
  optimistic locking, field immutability, and `can_be_deleted()` returning
  `False`. Business records are superseded, never removed.
- **`EffectiveDatedModel`** — anything that changes over time carries dates
  rather than being overwritten. `effective_to` is **inclusive**.
- **`EntityScopedMixin`** — scopes `get_object` as well as the list, fails
  closed, and returns 404 rather than 403 for a row outside your scope.
- **Twelve guardrails** in `scripts/guardrails.py`, each verified by
  deliberately breaking it. They run in pre-commit and in CI.
- **Staging** builds from an explicit `Dockerfile` — Python 3.12, collectstatic
  at build time, non-root, `/health/` reporting database connectivity.

Outstanding on Stage 0: Sentry, and a backup restore performed once and written
up in a runbook.

## Stage 1 — Identity, roles and scope

Access control was built before the data it protects, which is much cheaper
than retrofitting it.

- **Sign in, sign out, password change, password reset**, custom pages for 400,
  403, 404, 500 and CSRF failure.
- **Lockout after five failed attempts**, on the combination of username and IP
  address, via django-axes. Returns 429. The correct password is still refused
  while the lock holds.
- **Five roles** — Employee, Team Lead, HR, Finance, Executive Director —
  defined as a data table in `accounts/roles.py` and synced by a `post_migrate`
  receiver. Adding a permission to a role is a one-line change with no
  deployment step.
- **Role and scope are separate ideas**, and both are always required:
  - *Role* is a Django permission: may this **kind** of user do this **kind** of
    thing.
  - *Scope* is `visible_to()`: **whose rows**.
  - Holding `view_person` does not mean seeing everyone. It means seeing the
    people your scope allows.
- **403 versus 404 is a deliberate rule.** 403 means the wrong kind of access.
  404 means the row is outside your scope — because a 403 would confirm the
  record exists, and for a personal file that is itself a disclosure.
- **Access logging.** Reading a sensitive record writes exactly one row. The log
  is append-only, and writing it never breaks the request it is logging.

## Stage 2 — People

The three-layer model, which is the single most important design decision in
the system:

| Layer | Question it answers | Lasts |
|---|---|---|
| `Person` | Who is this human? | For life, across employers |
| `Employment` | Who legally pays them? | One at a time |
| `Assignment` | Whose work do they do? | Several at once, totalling 100% |

The prototype duplicated a person into two entity arrays when they worked
across both. Here they are one person with two assignments, which is why the
org chart, the allocation percentages and eventually the cost split all agree
with each other.

Also built:

- **Sensitive data lives in separate models**, not columns on `Person`:
  `StatutoryIdentity`, `BankAccount`, `ContactDetail`, `NextOfKin`. This is what
  makes "a team lead sees the person but not their pay" a single absent
  permission row instead of logic in a template. `BankAccount` is split from
  `StatutoryIdentity` because Finance needs account numbers for payroll but is
  excluded from personal files.
- **Effective-dated salary.** Changing pay supersedes the previous record; the
  history stays and is evidence in a promotion or a tribunal.
- **Org chart** rendered from the reporting-line foreign key, not from a name
  typed in a cell.
- **A reporting-structure report** listing what somebody should have decided:
  missing reporting lines, lines that cross an entity boundary, more than five
  direct reports, people assigned nowhere, allocations that do not total 100.
  None of these is an error. A system that stored the supervisor as a name
  could never show them.
- **Self-service with an approval queue.** An employee edits their contact
  details, next of kin or bank account; the record does not change. A
  `ProfileChangeRequest` goes to HR, who approve or reject with a reason, and
  the employee is emailed either way. Posting a field outside the allowed set is
  rejected server-side.
- **The roster importer.** Reads a CSV and reports rather than repairs. Every
  conflict is a blocker (row not imported) or a review (imported, flagged), and
  an exception report goes to HR to sign off entity by entity. Idempotent.

---

## Known gaps, stated plainly

**Finance reaches pay in Stage 9, not before.** Finance holds
`view_employment` and `view_salaryrecord`, but its scope is a single row — its
own — so it sees one employment out of sixteen. That is deliberate: the only
route to a salary today runs through the personal record, and Finance has no
business in personal files. Stage 9 gives it a payroll view instead: a name and
a figure, not the record.

A Finance user can now open **their own** record, which they could not before.
Being the Finance Officer does not stop you being an employee with a phone
number and a next of kin.

One consequence worth knowing. Finance holds the salary permission, so the only
thing standing between Finance and a stranger's pay is scope, and scope alone —
the single place in the system where the most sensitive field is protected by
one control rather than two. `test_finance_scope_is_itself_and_must_stay_that_way`
fails loudly if anyone widens it, and says why.

**The dashboard is still the Step 1.1 placeholder.** The sidebar navigation
works and reaches everything, but the landing page says the register "follows"
when it has arrived.

**Same-grade supervision** is not in the reporting-structure report: grades
arrive with the cadre framework in Stage 8.

**Still needed from outside the code:** Victory's definitive list of which
entity legally employs whom, employer TINs and pension codes, and every
employee's state of residence. PAYE is remitted to the state the employee lives
in, and eight people are known to live outside Abuja.

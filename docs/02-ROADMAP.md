# 02 — Roadmap

This is your work queue. Work top to bottom. One step, one branch, one pull request.

---

## How to use this document

Each step has the same shape:

- **Branch** — the exact branch name to create
- **Build** — what to make
- **Do not build yet** — the things you will be tempted by. Resist them
- **Files you will touch** — anything outside this list needs Funso's agreement first
- **Acceptance criteria** — the checklist you paste into the PR, ticked
- **Tests you must write** — the minimum. Write more if the code needs it
- **Verify locally yourself** — do this by hand, in a browser, before opening the PR
- **Evidence for the PR** — what to attach so a reviewer does not have to run it

### A note on specification depth

Stages 0 to 4 are written in full. Stages 5 to 11 are written at stage level with
their steps named but not yet detailed.

That is deliberate, not laziness. Specifying step-by-step work six months ahead of
doing it produces detail that is wrong by the time you arrive. **Each stage is written
out in full at the milestone review immediately before it starts**, using what we
learned in the stage before. Ask for it when you get there.

### Estimates

Estimates are in working days for one developer, and they assume the AI assistance
described in `CLAUDE.md`. They are a planning aid, not a commitment, and they exclude
review turnaround. If a step is taking more than double its estimate, stop and say so
that day — do not absorb it quietly.

---

## Milestones and reporting

| Cadence | With whom | What happens |
|---|---|---|
| Daily, by 09:30 WAT | Written, in the team channel | Three lines: yesterday, today, blocked |
| End of every step | Funso, in the PR | Review and merge |
| End of every stage | Funso, live, 30 min | Demo against the stage goal. Next stage gets specified |
| End of stages 2, 4, 5, 6, 7, 8, 9 | Phibi + Funso, 45 min | HR walks the actual screens. Confirms it matches how HR really works. Changes are captured as roadmap edits, not verbal agreements |

**The HR review is not a demo.** Phibi drives, you watch. Anything she cannot do
without asking you how, is a defect.

---

# Stage 0 — Foundation

**Goal:** an empty but fully governed application. Nothing works yet, and everything
that will stop us doing this badly is already in place and proven.

**Funso pairs with you on this entire stage.** Do not do it alone.

**Estimate:** 5 days. **HR review:** no.

---

### Step 0.1 — Repository and skeleton

**Branch:** `feature/POS-0.1-project-skeleton`

**Build**
- `django-admin startproject peopleos`, restructured to the house layout:
  `peopleos/{apps,api,lib,templates,static,settings,tests}/`
- Settings package split: `settings/{__init__,common,local,test,production}.py`,
  environment-driven per `DEVELOPMENT_GUIDELINES.md` §13
- `manage.py`, `conftest.py`, `Makefile`, `.gitignore`, `.dockerignore`
- `requirements/{common,dev,test}.pip` — every version pinned exactly
- `docker-compose.yml` running PostgreSQL 16 and nothing else yet

**Do not build yet**
- Any app. Any model. Any view. Celery. Redis. Docker for the app itself.

**Files you will touch:** everything under `peopleos/`, plus the root config files.

**Acceptance criteria**
- [ ] `make install` succeeds from a clean virtualenv
- [ ] `make up && make migrate` succeeds against local PostgreSQL
- [ ] `make run` serves the Django welcome page at `http://localhost:8000`
- [ ] `DEBUG` and `SECRET_KEY` have **no defaults** — the app refuses to start without them
- [ ] `python -c "import peopleos"` works; the package is not named `src` or `app`

**Tests you must write**
- `peopleos/tests/test_settings.py` — asserts the app raises on a missing `SECRET_KEY`,
  and that `DEBUG is False` under the production settings module

**Verify locally yourself**
1. Delete your virtualenv. `make install`. It must work from nothing.
2. Unset `SECRET_KEY` and run `make run`. It must fail loudly, not start with a default.
3. `make run` with the env set. Welcome page loads.

**Evidence for the PR:** terminal output of a clean `make install && make migrate`.

---

### Step 0.2 — The guardrails

**Branch:** `feature/POS-0.2-guardrails`

**Build**
- `.pre-commit-config.yaml` — black, isort, flake8, bandit, detect-secrets,
  end-of-file-fixer, trailing-whitespace. Line length 120
- `setup.cfg` (flake8, isort), `pyproject.toml` (black), `.coveragerc` (`fail_under = 80`)
- `scripts/guardrails.py` — the project-specific checks, already written in this repo.
  Wire it into pre-commit and CI
- `.github/workflows/ci.yml` — lint, guardrails, migrations check, tests, coverage
- `.github/PULL_REQUEST_TEMPLATE.md`
- `make check` — runs everything CI runs, locally

**Do not build yet**
- Deployment. Docker images for production. Anything Railway.

**Acceptance criteria**
- [ ] `make check` passes on the current tree
- [ ] CI runs on pull request and blocks merge on failure
- [ ] `main` is a protected branch requiring a passing CI run and one approval
- [ ] Deliberately break each guardrail one at a time and confirm it fails.
      **This is the most important acceptance criterion in Stage 0** — an untested
      guardrail is not a guardrail

**Verify locally yourself**
Prove each check works by breaking it, running `make check`, and reverting:
1. Add a model inheriting `models.Model` → `check_models_inherit_base` must fail
2. Add a `ListView` without `PermissionRequiredMixin` → `check_view_mixins` must fail
3. Add a view with no security test → `check_security_tests_exist` must fail
4. Add `cursor.execute("SELECT 1")` → `check_no_raw_sql` must fail
5. Add `<script src="https://cdn...">` to a template → `check_no_cdn_references` must fail
6. Drop coverage below 80% → CI must fail

**Evidence for the PR:** a table of the six checks, each with the failure message it
produced. Not a claim that you tested them — the actual output.

---

### Step 0.3 — `lib/`: base models and mixins

**Branch:** `feature/POS-0.3-lib-foundations`

**Build**
- `peopleos/lib/models/__init__.py` — `ProjectBaseModel` composing `SecurityBaseModel`,
  `FieldImmutabilityControlMixin`, `ConcurrentEditsCheckingBaseModel`, per
  `DEVELOPMENT_GUIDELINES.md` §4
- `peopleos/lib/models/effective.py` — `EffectiveDatedModel` and `EffectiveDatedManager`
  with `.current()` and `.as_of(date)`, per `docs/01-ARCHITECTURE.md` §3
- `peopleos/lib/views.py` — `EntityScopedMixin`, `SensitiveReadLogMixin`
- `peopleos/lib/log.py` — `getLogger`
- `peopleos/lib/middleware.py` — thread-local current user

**Acceptance criteria**
- [ ] `peopleos/lib/` is at **100% test coverage**. This is a hard floor, not a target
- [ ] `EffectiveDatedManager.as_of()` returns exactly one row for a date inside a
      closed period, and zero for a date before the first period
- [ ] `EntityScopedMixin` filters `get_object()` as well as `get_queryset()`
- [ ] Audit fields populate automatically on create and on update

**Tests you must write**
- `peopleos/lib/tests/test_effective.py` — including the boundary cases: the day a
  period opens, the day it closes, and a gap between periods
- `peopleos/lib/tests/test_views.py` — `EntityScopedMixin` denies cross-entity access
  by primary key, returning 404 not 403 (do not leak existence)

**Verify locally yourself**
1. In `shell_plus`, create two entities and one dated record. Query `.as_of()` on
   three dates: before, during, after. Confirm counts of 0, 1, 0.

---

### Step 0.4 — Staging deployment

**Branch:** `feature/POS-0.4-staging-deploy`

**Build**
- Railway staging environment, PostgreSQL attached, environment variables set
- `/health/` endpoint returning 200 with a database check
- Deploy on merge to `main`, automatically
- Sentry wired in, staging DSN

**Acceptance criteria**
- [ ] `https://{staging}/health/` returns 200 and confirms database connectivity
- [ ] A merge to `main` deploys without manual steps
- [ ] A deliberate exception appears in Sentry
- [ ] A database restore from backup has been performed **once, successfully**, and
      the steps are written in `docs/RUNBOOK.md`

**Verify locally yourself**
Do the restore. Do not skip it because it is tedious. The first time you need a restore
must not be the first time you have tried one.

---

# Stage 1 — Identity, roles and entity scoping

**Goal:** people can log in, they have a role and an entity, and the permission system
is real and tested before any personal data exists to protect.

**Estimate:** 8 days. **HR review:** no. **Demo to Funso:** yes.

We build access control *before* the data it protects. It is much harder to retrofit.

---

### Step 1.1 — Custom user model

**Branch:** `feature/POS-1.1-user-model`

**Build**
- `apps/accounts` with a custom `User` (email as username, no username field)
- Login, logout, password change, password reset
- Google Workspace OAuth is **not** in this step — local auth first

**Acceptance criteria**
- [ ] `AUTH_USER_MODEL` is set before the first migration is ever applied. Getting this
      wrong later means rebuilding the database — check it twice
- [ ] Email is unique, case-insensitive
- [ ] Login, logout and password reset all work end to end

**Tests:** `apps/accounts/tests/test_models.py`, `test_views.py`, `view_security_tests.py`

---

### Step 1.2 — Entities and reference data

**Branch:** `feature/POS-1.2-entities`

**Build**
- `apps/core`: `Entity` with `is_legal_employer` and the employer registration fields
  (`docs/01-ARCHITECTURE.md` §4), `Department`, `Location`
- A data migration seeding: Greenswitch Group, CISD, GX Media House, Switch
- **Seed with `is_legal_employer=True` on the Group only, and a comment in the migration
  saying this is provisional pending the ED's decision.** A follow-up data migration
  flips it if the answer is three employers

**Acceptance criteria**
- [ ] Four entities exist after `migrate` on an empty database
- [ ] `Entity.objects.legal_employers()` returns only flagged entities
- [ ] Changing the flag requires no code change anywhere else

---

### Step 1.3 — Roles and the permission matrix

**Branch:** `feature/POS-1.3-roles`

**Build**
- `apps/accounts/roles.py` — the five roles as a **data table**: role name → list of
  `app.codename` permissions. `EMPLOYEE`, `TEAM_LEAD`, `HR`, `FINANCE`,
  `EXECUTIVE_DIRECTOR`
- `create_or_modify_group_by_name()` per `DEVELOPMENT_GUIDELINES.md` §19
- `EntityMembership` — which entities a user may see, and in which role
- A management command `sync_roles` that is idempotent, run on deploy

**Do not build yet**
- Any per-object permission. Role plus entity scope is sufficient at this size.

**Acceptance criteria**
- [ ] The matrix is data. Adding a role is an entry in a table, not a code change
- [ ] `sync_roles` run twice produces no change the second time
- [ ] A user with no membership sees nothing at all — not an empty list, a 403

**Tests you must write**
- `apps/accounts/tests/test_roles.py` — a test that walks **every cell** of the role ×
  permission matrix and asserts allow/deny. This test is the specification; when HR
  changes the matrix, this test changes first

---

### Step 1.4 — Access logging

**Branch:** `feature/POS-1.4-access-log`

**Build**
- `AccessLog` model: user, timestamp, object type, object id, view name, IP
- `SensitiveReadLogMixin` writes to it
- An HR-only view listing access to a given person's record

**Acceptance criteria**
- [ ] Reading a sensitive record writes exactly one `AccessLog` row
- [ ] The log is append-only — no update or delete path exists, including in admin
- [ ] Writing the log never blocks or breaks the request it is logging

---

# Stage 2 — People: the core record

**Goal:** the single register. Everything the allocation workbook holds, correctly
modelled, with history.

**Estimate:** 12 days. **HR review: YES — this is the first one.**

---

### Step 2.1 — Person

**Branch:** `feature/POS-2.1-person`

**Build**
- `Person`: legal name, preferred name, date of birth, gender, photo
- `StatutoryIdentity`: NIN, TIN, state of residence, PFA name + RSA PIN, NHF number
- `ContactDetail` and `NextOfKin`
- HR list view, detail view, create and edit forms

**Note on `state of residence`:** this is not decoration. Nigerian PAYE is remitted to
the State Internal Revenue Service of the employee's state of residence, not the
employer's location. It is a required field. Ask Phibi for the collected values.

**Acceptance criteria**
- [ ] All fields in `docs/01-ARCHITECTURE.md` §2 exist with `verbose_name`
- [ ] TIN and NIN are validated for format, and are unique where present
- [ ] State of residence is a controlled list of the 36 states plus FCT, not free text
- [ ] The list view runs a constant number of queries regardless of row count

**Tests you must write**
- `test_models.py` — validators, uniqueness, `__str__`
- `test_views.py` — including `assertNumQueries` on the list view with 20 people
- `view_security_tests.py` — `EMPLOYEE` may read own record only; `TEAM_LEAD` sees
  basic fields for own team and 403 elsewhere; `FINANCE` gets 403 on personal files

**Verify locally yourself**
1. Create 20 people via factory. Load the list. Django Debug Toolbar must show a flat
   query count, not 20-plus
2. Log in as an employee. Try to open another person's record by editing the URL.
   You must get a 404
3. Log in as Finance. Try the people list. You must get a 403

---

### Step 2.2 — Employment

**Branch:** `feature/POS-2.2-employment`
**Depends on:** 2.1

**Build**
- `Employment`: employer (legal-employer entities only), contract type
  (full-time, part-time, intern, NYSC, consultant), start date, end date, probation end,
  notice period
- `SalaryRecord` as an `EffectiveDatedModel` linked to Employment
- Service functions: `start_employment()`, `end_employment()`, `change_salary()`

**Acceptance criteria**
- [ ] A Person may hold several Employments over time, at most one current
- [ ] `change_salary()` closes the current record and opens the next in one transaction
- [ ] Salary is visible to `HR`, `FINANCE` and `EXECUTIVE_DIRECTOR` only —
      never `TEAM_LEAD`
- [ ] Ending an employment does not delete anything

**Tests you must write**
- The full effective-dating boundary set on `SalaryRecord`
- A security test asserting `TEAM_LEAD` receives 403 on any salary view or field

---

### Step 2.3 — Assignment and the org chart

**Branch:** `feature/POS-2.3-assignment`
**Depends on:** 2.2

**Build**
- `Assignment`: entity, department, reporting line (FK to Person, **not free text**),
  percentage of effort, effective from/to
- Validation: concurrent assignment percentages sum to 100
- An org chart view rendered from the reporting-line foreign key
- A data-quality report: unresolved reporting lines, same-cadre supervision,
  cross-entity lines, span of control over five

**Why the data-quality report:** the source workbook contains a supervisor recorded as
the free text "Team Lead", a person supervised by someone of the same grade, and four
reporting lines that cross entity boundaries. None are errors — they are the shape of a
group that grew fast. But a system that stores the supervisor as a name can never
surface them.

**Acceptance criteria**
- [ ] A person may hold concurrent assignments in two entities
- [ ] Percentages that do not sum to 100 are rejected with a clear message
- [ ] The org chart renders in a constant number of queries, whatever the depth
- [ ] The data-quality report lists every exception with a link to the record

---

### Step 2.4 — Self-service profile and change requests

**Branch:** `feature/POS-2.4-self-service`

**Build**
- Employee view of their own record
- Employees may edit a defined subset — contact details, next of kin, bank account
- Edits become a `ProfileChangeRequest` in `pending`, approved by HR, then applied

HR confirmed employees may update certain fields "subject to HR approval". That is a
queue with a state machine, not an editable form.

**Acceptance criteria**
- [ ] An employee editing a field creates a pending request; the record is unchanged
- [ ] HR approval applies the change and records who approved it and when
- [ ] Rejection records a reason and notifies the employee
- [ ] An employee cannot request a change to a field outside the allowed subset,
      including by posting the field directly

**Verify locally yourself**
Post a disallowed field directly with `curl` or the browser dev tools. It must be
rejected server-side. Client-side field hiding is not access control.

---

### Step 2.5 — Migration from the allocation workbook

**Branch:** `feature/POS-2.5-workbook-import`

**Build**
- A management command `import_workbook` reading the source spreadsheet
- Validation rules producing an **exception report**, not silent fixes
- Idempotent: running twice does not duplicate

The workbook contains a hire date reading Aug 2004, a duplicated record for one analyst,
four mixed-department labels and one unresolved supervisor. **Do not clean these
silently.** Report them and let HR decide each one.

**Acceptance criteria**
- [ ] Import into an empty staging database produces the full register
- [ ] The exception report lists every record that failed validation and why
- [ ] Phibi has signed off the exception report, entity by entity, in writing
- [ ] Running the import twice changes nothing the second time

**→ HR REVIEW MILESTONE.** Phibi drives the register on staging. Anything she cannot
do without asking you is a defect. Capture every change as a roadmap edit.

---

# Stage 3 — Documents and the vault

**Goal:** every contract, certificate and letter filed against the right person, with
expiry alerts that actually fire.

**Estimate:** 6 days. **HR review:** no (folded into Stage 5).

- **3.1** `Document`, `DocumentType`, upload with server-side validation, virus-safe
  handling, private storage. Never serve a document from a public URL
- **3.2** Expiry tracking and the alert schedule — 60 / 30 / 7 days
- **3.3** Employment end dates and probation end dates feeding the same alert engine.
  The prototype tracked organisational certificates expiring but not a single
  *employment* end date, with six people on fixed terms
- **3.4** The document vault views, entity-scoped, with access logging

---

# Stage 4 — Leave

**Goal:** leave with real balances. The first module employees use every month.

**Estimate:** 12 days. **HR review: YES.**

- **4.1** `LeaveType` as configuration — name, paid/unpaid, accrual rule, carry-over
  rule, whether it needs a certificate, which contract types it applies to
- **4.2** The entitlement and accrual engine. Statutory floor is 6 working days after
  12 months' continuous service; we grant more. **Get the actual policy from Phibi
  per contract type — do not invent it**
- **4.3** `PublicHoliday` as editable data. Nigerian holidays are gazetted, sometimes
  at a few days' notice. A hard-coded calendar is wrong by design
- **4.4** Request and approval workflow, routed to the line manager, HR visible.
  **Delegated approver for when the approver is the one on leave**
- **4.5** Balance views for employee, team lead and HR. Team leave calendar
- **4.6** Half-days, and leave spanning a holiday or weekend

**The single most likely bug in this stage** is the working-day calculation across
weekends, public holidays and half-days. Write those tests first, and write them
against real 2026 dates.

**→ HR REVIEW MILESTONE.**

---

# Stage 5 — Lifecycle: onboarding, probation, offboarding

**Estimate:** 10 days. **HR review: YES.**

- **5.1** Task templates and checklist instances, assignable across HR, IT and the
  line manager — HR flagged this as an open question; the answer is yes, with each
  assignee seeing only their own tasks
- **5.2** Onboarding: offer acceptance, document collection, account creation,
  equipment issue, induction
- **5.3** Probation: standards recorded at start, scheduled check-ins, a decision
  recorded before the end date. The court has held that unilateral extension of
  probation is unlawful, so the end date is not a soft target
- **5.4** Offboarding: notice, exit interview, asset return, **access revocation**,
  final settlement, certificate of service
- **5.5** Asset issue and return against the gadget policy

**→ HR REVIEW MILESTONE.**

---

# Stage 6 — Compliance

**Estimate:** 8 days. **HR review: YES.**

- **6.1** `Policy` and `PolicyVersion` with version history
- **6.2** Acknowledgement tracking — who read what, when. This is the evidence a fair-
  hearing defence rests on
- **6.3** The statutory obligation register: PAYE by the 10th, pension within 7 days,
  NHF within a month, NSITF before the 16th, ITF annually by 1 April, NDPC compliance
  audit return by 31 March. Each with an owner, a due date, a status and a filed receipt
- **6.4** NDPA tooling: retention schedule per record type, data subject access export,
  breach register

**→ HR REVIEW MILESTONE.**

---

# Stage 7 — Cases

**Estimate:** 8 days. **HR review: YES.**

The National Industrial Court expects a written query, a panel, contemporaneous notes,
a documented decision and a route of appeal, and treats failure to follow our own
handbook as denial of fair hearing.

- **7.1** `Case` with type (query, grievance, disciplinary), state machine, immutable
  timeline
- **7.2** `CaseEvent` — every step append-only, timestamped, attributed
- **7.3** Panel composition, notes, decision, appeal
- **7.4** Access: HR and the Executive Director only. **Not Finance. Not team leads**

**Model what we actually do**, from Phibi's answer on the current process — not from a
template found online.

**→ HR REVIEW MILESTONE.**

---

# Stage 8 — Cadre and performance

**Estimate:** 12 days. **HR review: YES.**

- **8.1** `CadreLevel` C1–C8 seeded exactly as the prototype defines them — band,
  meaning, decision rights, promotion evidence
- **8.2** `SalaryBand` per cadre level, effective-dated
- **8.3** `CadreAssignment` as an `EffectiveDatedModel` — grade history
- **8.4** `PromotionCase`: nomination → evidence pack → Real-World Assessment →
  HR Analytical Assessment → decision → effective-dated cadre change
- **8.5** Goals and quarterly check-ins
- **8.6** Review cycle: self-assessment, manager assessment, calibration step,
  **banded outcome not a score out of 100**
- **8.7** The cadre pyramid view, showing the empty C4 rung

**Note on the review model:** the prototype weighted peer input at 25% and an Asana
task-completion score at 20%. Neither survives here. Peer input is qualitative and goes
to the manager; the delivery record is evidence in front of the manager, not an
automatic weight. Outcomes are four or five bands, not integers. This was agreed.

**→ HR REVIEW MILESTONE.**

---

# Stage 9 — Pay

**Estimate:** 14 days. **HR review: YES.**

- **9.1** `SalaryStructure`: base, allowances, variable components
- **9.2** Statutory and voluntary deductions, and benefits, as effective-dated
  configuration. **No tax rate is ever hard-coded outside a provider**
- **9.3** The `PayrollProvider` port and `ScheduleExportProvider` (ADR-0003)
- **9.4** Payroll run workflow: calculate, review, approve, disburse
- **9.5** Payslip rendering as PDF, employee-visible
- **9.6** The audit export — full run to Excel, individual payslips to PDF, and the
  export itself logged with who generated it and when
- **9.7** The second provider adapter, **only after the ED's decision**

**→ HR REVIEW MILESTONE.**

---

# Stage 10 — Recruitment

**Estimate:** 8 days. **HR review: YES.**

- **10.1** Requisition and approval chain with headcount and budget confirmation
- **10.2** Vacancy and candidate pipeline
- **10.3** Interview scheduling and structured scorecards
- **10.4** Offer generation, acceptance, and the handoff into Stage 5 onboarding

We hire perhaps six to ten people a year. Build the requisition and the offer-to-
onboarding handoff properly; keep the pipeline deliberately thin.

---

# Stage 11 — Insight

**Estimate:** 6 days.

Headcount, turnover and regretted attrition, tenure distribution, absence rate, span of
control, the cadre pyramid, **gender disaggregation** — which for an organisation
reporting to donors is not optional — and cost per entity.

Read-only. No new models. Every figure traceable to a record.

---

## Deferred, pending a decision

**Effort allocation** — allocating each person's month across entity, project and grant,
with manager approval and an audit-defensible export. Not currently scheduled. The
`Assignment` model already carries the percentage field it would build on, so adding it
later is additive rather than structural.

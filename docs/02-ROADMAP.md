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

Stages 0 to 3 are written in full: every step has a branch, a build list and
acceptance criteria. Stage 4 has its steps named and described but not yet given
acceptance criteria. Stages 5 to 11 are written at stage level only.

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

# Stage 0 — Foundation  ·  PROVIDED

**Stage 0 is already built and merged.** You do not implement it. Your job is to run
it, understand it, and prove the guardrails work — then build Stage 1 on top.

It is provided for two reasons. First, `AUTH_USER_MODEL` and the base model classes
cannot be changed after the first migration without rebuilding the database, so they
are not a good first exercise. Second, you now have a worked reference implementation:
when a later step says "write the tests", `peopleos/lib/tests/` shows what that means
here.

**Estimate:** 3 days to work through. **HR review:** no.

### What is in it

| Area | Where | Notes |
|---|---|---|
| Project skeleton | `peopleos/{apps,api,lib,templates,static,settings,tests}` | House layout, per `DEVELOPMENT_GUIDELINES.md` §2 |
| Settings | `peopleos/settings/{common,local,test,production}.py` | Environment-driven. `SECRET_KEY` has no default |
| Base models | `peopleos/lib/models/__init__.py` | `ProjectBaseModel`: UUID key, audit trail, write-once fields, optimistic locking |
| Effective dating | `peopleos/lib/models/effective.py` | `.current()` and `.as_of(date)`. **`effective_to` is inclusive** |
| View infrastructure | `peopleos/lib/views.py` | `EntityScopedMixin`, `SensitiveReadLogMixin`, `HealthCheckView` |
| Current user | `peopleos/lib/middleware.py` | Thread-local, feeding the audit fields |
| User model | `peopleos/apps/accounts/models.py` | Email as identity. Roles and membership come in Stage 1 |
| Guardrails | `scripts/guardrails.py` | 12 checks. See `CLAUDE.md` §3 |
| CI and hooks | `.github/workflows/ci.yml`, `.pre-commit-config.yaml` | Coverage floors: 80% overall, 100% for `lib/` |

Baseline at handover: **68 tests, 100% coverage, all guardrails and linters clean.**

### Step 0.A — Get it running

```bash
python3.12 -m venv .venv && source .venv/bin/activate
make install
cp .env.example .env        # then edit it
make up && make migrate
make run                    # http://localhost:8000/health/
make check                  # must be green before you change anything
```

**Acceptance**
- [ ] `/health/` returns `{"status": "ok", "database": true}`
- [ ] `make check` passes on a clean checkout
- [ ] `pre-commit install` has been run

If `make check` is not green on a clean checkout, stop and tell Funso. Never start work
on a red baseline.

### Step 0.B — Prove the guardrails actually stop you

**This is the most important thing you do this week.** An untested guardrail is not a
guardrail — you have no idea whether it protects you until you have watched it refuse
something.

Break each one, run `make check`, record the message, revert:

1. Add a model inheriting `models.Model` → `check_models_inherit_base`
2. Add a `ListView` without `PermissionRequiredMixin` → `check_view_mixins`
3. Add a view with no security test → `check_security_tests_exist`
4. Add `cursor.execute("SELECT 1")` in a service → `check_no_raw_sql`
5. Add `<script src="https://cdn...">` to a template → `check_no_cdn_references`
6. Put a real surname in a test file → `check_no_real_person_data`
7. Use an f-string in a `logger.info()` call → `check_no_personal_data_in_logs`
8. Delete a test until coverage drops below 80% → the coverage gate
9. Delete a test in `lib/` → the 100% `lib/` gate

**Deliverable:** a table of nine checks and the exact failure message each produced,
posted in the channel. Not a claim that you tried — the output.

### Step 0.C — Read the reference implementation

Read these four files properly and bring your questions to Funso:

- `peopleos/lib/models/__init__.py` — why optimistic locking exists, and what
  `ConcurrentEditError` protects against
- `peopleos/lib/models/effective.py` — the inclusive `effective_to` convention
- `peopleos/lib/views.py` — why `get_object()` is scoped separately from
  `get_queryset()`, and why denial is 404 rather than 403
- `peopleos/lib/tests/test_effective.py` — the five boundary cases every dated model
  must pass

**Questions worth being able to answer** before you start Stage 1:

- Why does `accessible_entity_ids()` return an empty set, and why is that safe?
- Two people open the same salary record and both save. What happens to the second?
- A record runs 1 January to 31 March. Does `as_of(31 March)` return it? What about
  1 April?
- Why is the primary key a UUID rather than an integer?

### Step 0.D — Staging deployment  ·  YOUR FIRST STEP

**Branch:** `feature/POS-0.4-staging-deploy`

**Build**
- Railway staging environment with PostgreSQL attached and environment variables set
- Deploy automatically on merge to `main`
- Sentry wired in with the staging DSN, personal fields scrubbed before send

**Acceptance criteria**
- [ ] `https://{staging}/health/` returns 200 and confirms database connectivity
- [ ] A merge to `main` deploys with no manual step
- [ ] A deliberate exception appears in Sentry, with no personal data in it
- [ ] A database restore from backup has been performed **once, successfully**, and
      written up in `docs/RUNBOOK.md`

Do the restore. Do not skip it because it is tedious. The first time you need a restore
must not be the first time you have tried one.

---

# Stage 1 — Identity, roles and entity scoping

**Goal:** people can log in, they have a role and an entity, and the permission system
is real and tested before any personal data exists to protect.

**Estimate:** 8 days. **HR review:** no. **Demo to Funso:** yes.

We build access control *before* the data it protects. It is much harder to retrofit.

---

### Step 1.1 — Authentication flows

**Branch:** `feature/POS-1.1-auth-flows`

The `User` model already exists — it shipped in Stage 0 because `AUTH_USER_MODEL` must
be set before the first migration. This step adds the screens.

**Build**
- Login, logout, password change, password reset
- A base template and the application shell — sidebar, top bar, messages
- Session timeout and a "signed out" message

**Do not build yet**
- Google Workspace OAuth. Local auth first; SSO is a later step with its own ADR
- Any role logic. That is 1.3

**Acceptance criteria**
- [ ] Login, logout and password reset work end to end against a real inbox in staging
- [ ] Password reset does not reveal whether an email address exists
- [ ] Sessions expire, and the expiry is a setting rather than a constant in code
- [ ] Login is rate-limited

**Tests:** `apps/accounts/tests/test_views.py`, `view_security_tests.py`

---

### Step 1.2 — Entities and reference data

**Branch:** `feature/POS-1.2-entities`

**Build**
- `apps/core`: `Entity` with `is_legal_employer` and the employer registration fields
  (`docs/01-ARCHITECTURE.md` §4), `Department`, `Location`
- A data migration seeding four entities: Greenswitch Group, CISD, GX Media House, Switch
- **`is_legal_employer=True` on CISD, GX and Switch. `False` on Greenswitch Group** —
  settled by the ED on 2 September 2026; all three are separately CAC-registered and
  separately registered with FCT-IRS
- Employer registration fields on the three: employer TIN, PAYE registration, pension
  employer code. Get the actual values from Victory in Finance — do not invent them, and
  leave them null rather than guessing

**Acceptance criteria**
- [ ] Four entities exist after `migrate` on an empty database
- [ ] `Entity.objects.legal_employers()` returns exactly CISD, GX and Switch
- [ ] Greenswitch Group exists and is not a legal employer
- [ ] `Employment.employer` will not accept an entity where the flag is false
- [ ] Changing the flag requires no code change anywhere else

---

### Step 1.3 — Roles and the permission matrix

**Branch:** `feature/POS-1.3-roles`

**Build**
- `apps/accounts/roles.py` — the five roles as a **data table**: role name → list of
  `app.codename` permissions. `EMPLOYEE`, `TEAM_LEAD`, `HR`, `FINANCE`,
  `EXECUTIVE_DIRECTOR`
- `create_or_modify_group_by_name()` per `DEVELOPMENT_GUIDELINES.md` §19
- `EntityMembership` — which entities a user may see. **Role is global, one per
  user**, not per membership: at 26 people nobody is HR in one entity and an employee
  in another, and a team lead's scope comes from reporting lines rather than entity
  membership. Moving role onto the membership row later is a small migration.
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
  allocation percentage, effective from/to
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

**Reconcile two lists, not one.** The allocation workbook assigns people to entities by
department; Finance has assigned people to employers for PAYE. The first drives
`Assignment`, the second drives `Employment.employer`, and they may disagree — which is
legitimate, but every disagreement must be surfaced. Ask Victory in Finance for the
definitive list of which staff are employed by which entity; that list, not the workbook,
is authoritative for `Employment`.

**Acceptance criteria**
- [ ] Import into an empty staging database produces the full register
- [ ] The exception report lists every record that failed validation and why
- [ ] Phibi has signed off the exception report, entity by entity, in writing
- [ ] Running the import twice changes nothing the second time

### Step 2.6 — Recording a joiner's details

**Branch:** `feature/POS-2.6-joiner-details`
**Depends on:** 2.1

**Build**
- HR records contact details, next of kin and bank account for anyone in scope
- Next of kin is a list rather than a field: people name a spouse and a sibling
- The bank account appears on the record, which it never did

**Why this was missing.** Stage 2.4 gave employees a way to *change* their
contact details, and nothing gave HR a way to write the first version. The
self-service view already says "there is nothing recorded here yet, HR can add
it for you" — which was not true. A register you cannot put a phone number into
is not a register.

**Acceptance criteria**
- [ ] HR can record all three sections for somebody who has none
- [ ] Opening a form writes nothing; only saving does
- [ ] Editing again updates rather than duplicating
- [ ] A person may hold more than one next of kin
- [ ] A next-of-kin id belonging to another person cannot be edited through this
      person's URL
- [ ] Reading and writing are separate: Finance and the ED may read a contact
      detail and may not write one
- [ ] An employee cannot reach these views even for their own record — that
      would be a way round the approval queue

---

### Step 2.7 — Giving a joiner a way in

**Branch:** `feature/POS-2.7-invitations`
**Depends on:** 2.6, 1.1

**Build**
- HR issues a login for a person: choose the role, link it to the record
- The employee receives an invitation email carrying a set-password link, built
  on the password-reset token machinery already in place
- Resend an invitation; see whether somebody has been invited and whether they
  have ever signed in

**HR never sets the password.** Nobody should be able to type a colleague's
password, and an account with a password somebody else has seen is not that
person's account. It also means no temporary password is ever spoken aloud, put
in a message, or reused.

**Acceptance criteria**
- [ ] HR issues a login and the employee receives an invitation
- [ ] The password is set by the employee through the link, never by HR
- [ ] The link expires, and HR can send another
- [ ] A person who already has a login cannot be issued a second
- [ ] HR cannot invite somebody outside their scope
- [ ] The record shows invited / signed in / neither

---

**→ HR REVIEW MILESTONE.** Phibi drives the register on staging. Anything she cannot
do without asking you is a defect. Capture every change as a roadmap edit.

---

# Stage 3 — Documents and the vault

**Goal:** every contract, certificate and letter filed against the right person, with
expiry alerts that actually fire.

**Estimate:** 6 days. **HR review:** no (folded into Stage 5). **Demo to Funso:** yes.

This is the stage where the system stops describing people and starts holding evidence.
A document here is not an attachment; it is what the Group produces when the National
Industrial Court asks whether due process was followed. The fair-hearing doctrine turns
on being able to show the query letter, the response and the decision. A vault that
loses one of the three is worse than no vault, because it looks authoritative.

It is also the stage with the most direct security exposure so far. Until now the worst
outcome of a scoping bug was seeing a salary. From here it is downloading somebody's
passport.

### Before you start — inputs you do not have

Ask for these on the day you start. Do not begin 3.1 with placeholders and intend to
come back.

| Input | From | Blocks |
|---|---|---|
| The list of document types actually filed, and which are mandatory per contract type | Phibi | 3.1 |
| How long each type is kept after an employee leaves | Phibi | 3.1 (the field), 6.4 (the deletion) |
| Who is notified when each type expires — HR, the line manager, the employee, or several | Phibi | 3.2 |
| Probation length per contract type | Phibi | 3.3 |

**Do not choose defaults for any of these.** Three months' probation and seven years'
retention are both plausible and both might be wrong, and a wrong retention period is a
data protection breach rather than a bug.

### Two decisions to write up, not to settle alone

Both are architecture decisions with a dependency attached, so they follow the
`docs/adr/` process and get Funso's sign-off before any package is added.

- **Encryption at rest.** `docs/05-SECURITY-AND-DATA-PROTECTION.md` puts this
  obligation in Stage 3. Volume-level encryption on the platform and
  application-level encryption of the file field are very different in cost, in
  key management and in what they actually protect against. Write the ADR first.
- **Malware scanning.** There is nothing in the stack that scans an upload, and the
  stage summary's phrase "virus-safe handling" is doing a lot of work. The realistic
  options are a scanner sidecar, a scanning API, or accepting the risk on the strength
  of a narrow type allowlist and never serving anything inline. Whichever it is, decide
  it deliberately and record it — do not quietly implement the third by writing no code.

---

### Step 3.1 — DocumentType, Document and private storage

**Branch:** `feature/POS-3.1-documents`
**Depends on:** 2.1

**Build**
- `apps/documents` with `DocumentType` as **configuration, not a hard-coded list**:
  name, whether it expires, whether it is mandatory, which contract types it applies
  to, retention period after exit
- `Document`: person, type, file, issued date, expiry date, uploaded by, the original
  filename as a display field, content type, size, checksum, and a link to the document
  it supersedes
- Server-side upload validation: a content-type allowlist, a size ceiling, and a
  **magic-number check rather than an extension check**
- Storage under `MEDIA_ROOT`, which is already `private-media/` and outside anything
  the web server will serve

**Why the checksum and the supersedes link.** A document that can be replaced in place
is not evidence. Superseding keeps both versions and the order they arrived in; the
checksum is how you answer "is this the file that was uploaded in March".

**The things that will go wrong here**
- **Trusting the extension.** A file named `contract.pdf` is whatever its first bytes
  say it is. Validate the magic number, and reject when the two disagree rather than
  believing either one.
- **SVG and HTML are script containers.** Neither belongs in an allowlist. An SVG
  rendered inline runs JavaScript in the origin holding everybody's passport.
- **The filename comes from the uploader.** Store under a generated name; keep the
  original as a display string only. A filename is a path traversal waiting to happen,
  and it is also personal data — `Ada Lovelace query letter.pdf` in a log line is a
  disclosure. `check_no_personal_data_in_logs` will catch the obvious cases; it will
  not catch a filename you interpolate into a message yourself.

**Acceptance criteria**
- [ ] A document is stored outside any directory the web server serves, and is not
      reachable by URL, including by guessing the stored filename
- [ ] A file whose magic number contradicts its extension is rejected server-side
- [ ] `.svg` and `.html` are rejected whatever they are named
- [ ] A file over the size ceiling is rejected with a message that says the limit
- [ ] The stored name is generated; the original survives only as a display field
- [ ] No filename, original or generated, appears in any log line
- [ ] Adding a new `DocumentType` requires no code change and no migration
- [ ] A document cannot be deleted; superseding it keeps both versions
- [ ] Retention period is recorded per type, and nothing acts on it yet

**Verify locally yourself**
Rename an `.html` file to `.pdf` and upload it. Take the stored path out of the
database and request it directly. Upload something ten times the ceiling with `curl`.
All three must fail, and the third must fail before the file is fully read.

---

### Step 3.2 — Expiry tracking and the alert schedule

**Branch:** `feature/POS-3.2-expiry-alerts`
**Depends on:** 3.1

**Build**
- `ExpiryAlert`: what it concerns, which threshold, who it went to, when it was sent —
  an alert is a **record**, not only an email
- A `send_expiry_alerts` management command, idempotent, safe to run every hour
- Thresholds of 60, 30 and 7 days as configuration
- Delivery through the existing Mailjet relay, using the pattern in
  `people/services.py::_tell_the_employee` — a mail failure is logged loudly and
  changes nothing else

**Why "alerts that actually fire" is the goal and not a figure of speech.** The
prototype had an expiry column and a dashboard that coloured it red. Nobody is looking
at the dashboard on the day something turns red. An alert engine that runs only when a
page is opened is a report.

**The bug this step exists to avoid.** The obvious implementation asks
`days_until_expiry == 60`. That fires only if the job runs on exactly that day — so a
deploy, an outage, a scheduler that skipped an hour, and the alert is not late, it never
happens at all. The rule must be **"on or past the threshold, and not yet alerted at
this threshold"**, which also makes a re-run safe. Those are the same fix: the state
lives in the database, not in the calendar.

Two more of the same family:
- Sixty days computed in UTC and sixty days computed in Africa/Lagos are different days.
  Pick one, write it down, and test the boundary.
- Alerts about people who have left, and about superseded documents, are noise that
  trains everyone to ignore the real ones.

**The decision this step depends on.** Nothing in the stack runs anything on a
schedule. Whether that is the platform's own cron or something else is an infrastructure
decision — raise it, do not add a dependency to answer it. Write the command so that it
does not care how often it is called.

**Acceptance criteria**
- [ ] Running the command twice in a day sends each alert exactly once
- [ ] An alert whose day was missed still fires, once, at the next run
- [ ] Thresholds are configuration; changing them needs no code change
- [ ] A superseded document raises nothing
- [ ] A person who has left raises nothing
- [ ] A mail failure is logged and does not mark the alert as sent, so the next run
      retries it
- [ ] Every test uses fixed dates. A test written against `date.today()` passes today
      and fails in sixty days, in CI, with nobody having touched the code

---

### Step 3.3 — Employment and probation dates on the same engine

**Branch:** `feature/POS-3.3-end-date-alerts`
**Depends on:** 3.2

**Build**
- Generalise the alert engine so it takes anything with a date that matters, not only
  a `Document`
- `Employment.end_date` and `Employment.probation_end_date` feed it. Both fields
  already exist — this step gives them consequences
- One "what expires in the next 90 days" view listing every kind together

**Why.** The prototype tracked organisational certificates expiring and not a single
employment end date, while six people were on fixed terms. A contract that ends without
anyone noticing is not an administrative slip: the person keeps working, nobody knows
what their status is, and the Group's position if it is ever tested is that it did not
know either.

Probation is the same shape. A probation period that ends without a decision has, in
practice, been passed — but with nothing written down to say so.

**Acceptance criteria**
- [ ] A fixed-term employment nearing its end raises alerts on the same 60/30/7 schedule
- [ ] A probation end raises a decision alert to the line manager and to HR
- [ ] Adding a fourth kind of expiring thing requires no change to the sending code
- [ ] An employment with no end date raises nothing, ever, including on the day it
      is created
- [ ] The 90-day view lists documents, contract ends and probation ends together, in
      date order, in a constant number of queries

---

### Step 3.4 — The vault views

**Branch:** `feature/POS-3.4-vault-views`
**Depends on:** 3.1, 1.4

**Build**
- A person's document list, entity-scoped
- Upload, and supersede
- A download view that resolves the document through `visible_to()`, checks the
  permission, writes the access log and then streams the file
- The expiring-soon list from 3.3, as a view

**This is the most dangerous view in the system so far.** Read it twice.

- Resolve the document through the scoped queryset. `get_object_or_404(Document,
  pk=...)` with a permission check bolted on afterwards is the bug, and it is the
  easiest one in this codebase to write by accident.
- **404, not 403, for a document outside your scope.** A 403 confirms the document
  exists, which for a disciplinary file is itself the disclosure. 403 is for the wrong
  *kind* of access; 404 is for the wrong *row*. It is the first rule in
  `docs/05-SECURITY-AND-DATA-PROTECTION.md` §1, and the security tests enforce it.
- A download is the definition of a sensitive read. `SensitiveReadLogMixin`, one row,
  every time.
- **Log the denials too.** Somebody enumerating document ids is the single clearest
  signal of an insider problem this system can produce, and it is invisible if only
  successes are recorded.
- `Content-Disposition: attachment`, always. Never inline.

**Acceptance criteria**
- [ ] A user cannot download a document belonging to a person outside their scope by
      supplying its pk, and receives 404 rather than 403
- [ ] Every successful download writes exactly one `AccessLog` row
- [ ] Every denied attempt writes one too
- [ ] The list view's query count does not grow with the number of documents
- [ ] Superseding preserves the previous version and its access history
- [ ] `view_security_tests.py` covers every view in the app, one permitted role and
      at least one denied role each
- [ ] An employee can see their own documents and no one else's

**Verify locally yourself**
Sign in as an employee in one entity. Take a document pk belonging to another entity
straight out of the database and request it. You must get a 404, and there must be a
row in the access log saying you tried.

---

**→ Stage 3 has no HR review of its own.** It is demonstrated to Funso and reviewed
with Phibi as part of Stage 5, where documents and the disciplinary process meet. If
the document types turn out to be wrong, that is where it will surface — which is why
they come from her in writing before 3.1 rather than after 3.4.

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
- **6.3** The statutory obligation register, **per employing entity — three of
  everything**: PAYE by the 10th, pension within 7 days, NHF within a month, NSITF
  before the 16th, ITF annually by 1 April, NDPC compliance audit return by 31 March.
  Each with an owner, a due date, a status and a filed receipt
- **6.4** NDPA tooling: retention schedule per record type, data subject access export,
  breach register

**→ HR REVIEW MILESTONE.**

---

# Stage 7 — Cases

**Estimate:** 11 days — 8 for the case record, 3 for the anonymous channel.
**HR review: YES.**

The National Industrial Court expects a written query, a panel, contemporaneous notes,
a documented decision and a route of appeal, and treats failure to follow our own
handbook as denial of fair hearing.

- **7.1** `Case` with type (query, grievance, disciplinary), state machine, immutable
  timeline
- **7.2** `CaseEvent` — every step append-only, timestamped, attributed
- **7.3** Panel composition, notes, decision, appeal
- **7.4** Access: HR and the Executive Director only. **Not Finance. Not team leads**
- **7.5** An anonymous disclosure channel — requested by the ED, 2 September 2026. See
  ADR-0007 before building it; "anonymous" is a hard technical requirement, not a
  checkbox, and it interacts badly with the fair-hearing rules the rest of this stage
  exists to satisfy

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

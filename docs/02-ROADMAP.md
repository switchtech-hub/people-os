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

Stages 0 to 5 are written in full: every step has a branch, a build list and
acceptance criteria. Stages 6 to 11 are written at stage level only.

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

**Estimate:** 12 days. **HR review: YES.** **Demo to Funso:** yes.

This is the first thing in People OS that ordinary colleagues will open without
being asked to. Everything so far has been used by HR, by a line manager, or by
somebody looking at their own record once. Leave is used by everybody, every
month, and it is the module that decides whether the system is thought of as
useful or as another thing to fill in.

It is also the stage where being wrong is expensive in a new way. A wrong salary
history is embarrassing; a wrong leave balance is somebody being told they cannot
take the week they have already booked flights for.

### A change to the order, and why

The stage summary ran `LeaveType → entitlement → holidays → workflow → views →
half-days`. That puts the working calendar third and half-days last, and both are
needed by everything above them: an entitlement of "twenty working days" means
nothing until something can say which days are working days, and the half-day is
not a decoration on the end, it is a unit the whole ledger has to be denominated
in.

So the calendar moves to 4.2, ahead of entitlement, and the genuinely peripheral
edges stay at 4.6. Nothing is dropped.

### Before you start — what only Phibi can answer

Ask for these in one conversation, in writing, before 4.1. They are facts about
the Group, not defaults to be chosen, and every one of them is cheap to get now
and expensive to retrofit once balances exist and people have planned around
them.

| Question | Blocks |
|---|---|
| The entitlement in working days, per contract type, including whether interns and NYSC members get any | 4.3 |
| Whether entitlement accrues monthly or is granted whole at the start of the year | 4.3 |
| What a joiner part-way through the year gets, and how it is rounded | 4.3, 4.6 |
| Whether unused days carry over, how many, and when the carried days expire | 4.6 |
| Which types exist beyond annual: sick, compassionate, study, maternity, paternity, unpaid | 4.1 |
| Which of those need a certificate, and after how many days | 4.1, 4.4 |
| Whether a manager may approve their own leave, and who approves the Executive Director's | 4.4 |
| Whether leave can be taken before probation ends | 4.4 |
| What happens to an untaken balance when somebody leaves | 4.6, and Stage 9 |

**Do not choose a default for any of these.** "Twenty days, accrued monthly,
five carried over" is the most common answer in Nigeria and would be a perfectly
reasonable guess, which is exactly what makes it dangerous: it will look right,
nobody will check it, and the first person to notice will be somebody who was
refused leave they were entitled to.

### The statutory floor, and what it does not settle

The Labour Act sets a floor of **six working days of paid annual leave after
twelve months' continuous service**. The Group grants more than that, so the floor
is not the policy — but it is the line below which no configuration may fall, and
4.3 should refuse to save a leave type that goes under it rather than trusting
whoever is typing.

Two things the floor does not settle and that Phibi should be asked about
explicitly, because they are where Nigerian practice varies most:

- **Sick leave.** The Labour Act provides for paid sick leave on production of a
  medical certificate, separately from annual leave. Confirm the current terms
  with Phibi rather than taking that sentence as the law — and confirm whether
  the Group's own policy is more generous, because if it is, the policy governs.
  What matters for the build is whether sick days come out of the annual balance
  or sit in their own, and that must be a written answer rather than whichever
  way the first leave type happens to be configured.
- **Maternity and paternity** carry their own rules on service qualification and
  on what proportion of pay continues, and Nigerian practice varies between what
  the Act requires and what employers actually grant. Get the Group's terms in
  writing from Phibi, with the qualifying period stated. Model them as leave types
  that accrue nothing and are granted on eligibility, so the entitlement engine
  in 4.3 does not have to know anything special about them.

Neither is a question the development team can answer, and neither should be
guessed at from a template.

### Two decisions to write up, not to settle alone

Both follow the `docs/adr/` process, and both are cheaper to answer now than
after a balance exists.

- **Whose approval, for somebody split across two entities.** A person assigned
  60/40 can report to two line managers, and the whole register is built around
  the fact that shared-service people exist — the roster import was rewritten in
  Step 2.5a precisely because the first version could not hold one. Does either
  manager approve, must both, or does one entity own the person for leave
  purposes? The org chart already knows both managers; what it does not know is
  which of them is answerable. **The expiry alerts in Step 3.3 already send to
  both**, which is right for a warning and is not an answer for an approval.
- **Whether a balance is stored or derived.** A stored number is fast and drifts;
  a ledger of entries is always right and costs a sum. The rest of this codebase
  supersedes rather than overwrites, and 4.3 below assumes a ledger — but it is
  a decision, and the alternative should be refused on the record rather than
  never considered.

---

### Step 4.1 — LeaveType as configuration

**Branch:** `feature/POS-4.1-leave-types`
**Depends on:** 2.2

**Build**
- `apps/leave` with `LeaveType` as **configuration, not a list in the code**:
  name, whether it is paid, whether it accrues, the entitlement in working days,
  which contract types it applies to, whether a certificate is required and after
  how many days, whether it may be taken before probation ends, and whether it
  may be taken in half-days
- A seed migration with the types Phibi confirms, and no others
- Retirement rather than deletion, as with `DocumentType`

**Why the shape matters more than the content.** The list of leave types is the
part of this stage most likely to be wrong on the first attempt and most likely to
change after the first year. Making it a row rather than a branch in the code is
what allows it to be corrected in the review rather than in a release.

**Acceptance criteria**
- [ ] Adding a leave type requires no code change and no migration
- [ ] A type limited to certain contract types is offered to nobody else
- [ ] A type below the statutory floor is refused with a message saying so
- [ ] Retiring a type leaves every request already taken under it intact
- [ ] The paid/unpaid flag is recorded and nothing acts on it yet — that is Stage 9

---

### Step 4.2 — The working calendar

**Branch:** `feature/POS-4.2-working-calendar`
**Depends on:** 4.1

**Build**
- `PublicHoliday` as **editable data**: date, name, and which entities it applies
  to — a holiday can be declared for one state and not another
- A seed migration with the 2026 and 2027 Nigerian public holidays as known today
- `working_days_between(start, end)` and `add_working_days(start, count)`, both
  honouring weekends and holidays
- A management command to list the holidays in a year, so somebody can check the
  calendar without reading the database

**This is where the stage's worst bug lives.** The roadmap has said so since it
was written, and it is worth being specific about what it looks like:

- A leave request of "Monday to Friday" is five days. The same request across a
  Monday public holiday is four, and the person expects to be told that before
  they submit rather than after.
- **Nigerian public holidays are gazetted at short notice**, sometimes days
  ahead, and the Eid dates move with the moon. A calendar hard-coded in Python is
  wrong by design, and a calendar loaded once at deploy is wrong by the second
  week of Ramadan.
- A holiday declared *after* leave was approved changes a balance that somebody
  has already been told. Decide whether it is recalculated or honoured as
  approved — and whichever it is, say so on the screen.
- Weekends are Saturday and Sunday here, and that is an assumption worth writing
  down rather than leaving in a `weekday() < 5`.

**Write these tests first, against real 2026 dates**, before any of the code:
a week containing a Tuesday holiday; a request starting on a Saturday; a request
of a single day that is itself a holiday; the boundary at the end of December.

**Acceptance criteria**
- [ ] Adding a public holiday requires no code change and no deployment
- [ ] `working_days_between` is inclusive of both ends and never counts a weekend
      or a holiday
- [ ] A holiday that applies to one entity does not shorten leave at another
- [ ] Every test uses fixed 2026 and 2027 dates, never `date.today()`
- [ ] A one-day request on a public holiday costs nothing and says why

---

### Step 4.3 — Entitlement and the leave ledger

**Branch:** `feature/POS-4.3-entitlement`
**Depends on:** 4.2

**Build**
- `LeaveLedgerEntry`: person, leave type, working days as a signed decimal, the
  reason, the date it takes effect, and what caused it. Append-only, like
  `AccessLog` — a correction is another entry, never an edit
- Accrual as entries, generated by a command that is idempotent and safe to run
  every hour, exactly as `send_expiry_alerts` is
- `balance_for(person, leave_type, on)` as a sum over entries
- Pro-rata for somebody who joined part-way through the year

**Why a ledger rather than a number.** A stored balance is a number that drifts,
and the drift is invisible until somebody disputes it and nobody can reconstruct
how it got there. A ledger answers "why do I have 14.5 days" with a list. It is
also the only version that survives a correction: the entry that took two days
off in error stays, and another entry puts them back, and the history says what
happened. That is the same reason salary is superseded rather than overwritten.

**Half a day is a real unit.** Store working days as a decimal with one place, not
an integer, and not a float. This is the decision that is painful to change later,
because it is in every row.

**The accrual command must be idempotent.** Same rule as Step 3.2: what has
already been written is not written again, and running it twice in a minute is
harmless. An accrual that double-posts because a scheduler retried is a balance
nobody can trust again.

**Acceptance criteria**
- [ ] A balance is a sum over entries and is never stored
- [ ] Running the accrual twice produces one set of entries
- [ ] An accrual missed for a month is still posted, once, at the next run
- [ ] A correction is an entry; no path edits or deletes one
- [ ] Somebody who joined in September gets a pro-rata entitlement, rounded the
      way Phibi specified and not the way that seemed natural
- [ ] Balances are correct to half a day, and a test proves it with decimals
- [ ] A leave type that does not accrue produces no entries at all

---

### Step 4.4 — Requesting and approving

**Branch:** `feature/POS-4.4-requests`
**Depends on:** 4.3

**Build**
- `LeaveRequest` with an explicit state machine: draft, submitted, approved,
  refused, cancelled, taken
- Routed to the line manager from the current assignment's reporting line, with
  HR able to see everything
- **A delegated approver**, because the most common moment for a request to sit
  unanswered is when the approver is themselves away
- A certificate requirement enforced where the leave type demands one
- Email on submission, decision and cancellation, through the existing relay

**The check that has to hold under concurrency.** Two requests submitted a second
apart, each leaving the balance sufficient on its own, must not both be approved
into a negative balance. Take the row lock or take the constraint, but do not rely
on reading the balance and then writing.

**Things that will go wrong here**
- **Approving your own leave.** The line manager of the Executive Director is
  nobody. Decide it in the ADR rather than discovering it when he tries.
- **A request that spans the year end** draws from two entitlement years, and the
  second may not have accrued yet.
- **Cancelling approved leave that has already been taken** is a different act
  from cancelling leave in the future, and only one of them should return days.
- **A refusal with no reason** is the thing employees complain about most in every
  HR system ever built. Require one.

**Acceptance criteria**
- [ ] A request costs the working days between the dates, holidays excluded
- [ ] A request exceeding the balance is refused at submission with the figure
- [ ] Two simultaneous approvals cannot overdraw a balance
- [ ] Only the line manager, a delegate or HR may approve; the employee cannot
- [ ] A refusal without a reason cannot be saved
- [ ] Approval writes ledger entries; cancellation before the start returns them
- [ ] Every state change is recorded with who and when
- [ ] `view_security_tests.py` covers every view, permitted and denied

**Verify locally yourself**
Submit a request as an employee, approve it as their manager, and check the
balance moved by exactly the working days shown on the request. Then cancel it and
check it moved back.

---

### Step 4.5 — Balances and the team calendar

**Branch:** `feature/POS-4.5-balances`
**Depends on:** 4.4

**Build**
- An employee's own balance, with the entries that produced it
- A team lead's view of their reports' balances and pending requests
- HR's view across the Group
- A team calendar showing who is away when, scoped the same way

**Why the entries are shown and not only the total.** "You have 14.5 days" invites
an argument. "You have 14.5 days, and here is every day added and taken since
January" ends one. It is the same reasoning as the access log: the number is less
useful than the account of how it came about.

**The calendar is where a scoping mistake becomes visible.** A team lead seeing
another team's leave is a small thing; a team lead seeing that a colleague has
taken eight separate single days of sick leave is not.

**Acceptance criteria**
- [ ] An employee sees their own balance and entries, and nobody else's
- [ ] A team lead sees their reports and not their peers
- [ ] The calendar shows who is away without showing which leave type
- [ ] Query count does not grow with the number of people or entries
- [ ] Somebody split across two entities appears correctly for both managers

---

### Step 4.6 — The edges

**Branch:** `feature/POS-4.6-leave-edges`
**Depends on:** 4.5

**Build**
- Half-days, at the start or the end of a request
- Carry-over at the year end, with an expiry date on the carried days
- Pro-rata on exit, and the untaken balance at the leaving date
- Leave that spans a weekend, a holiday, or both

**These are the edges, and edges are where the complaints come from.** Every one
of them is somebody's actual week off. The half-day in particular is not a nicety:
it is how a colleague takes a morning for a clinic appointment without spending a
day, and a system that cannot do it gets worked around with unrecorded absence,
which is worse than not having the system.

**Carried days must expire, and the expiry must be visible.** Days that quietly
lapse are the single most resented thing in a leave system. If the policy is that
carried days lapse at the end of March, the balance should say so next to the
number, and the alert engine from Stage 3 should warn before it happens — which it
can, because adding a kind of deadline is a function in `SOURCES`.

**Acceptance criteria**
- [ ] A half-day costs 0.5 and reads as a half-day everywhere it appears
- [ ] Carry-over runs once a year, is idempotent, and writes ledger entries
- [ ] Carried days carry an expiry, shown on the balance, and warned about before
      they lapse
- [ ] A leaver's final balance is correct on their last working day
- [ ] A request spanning a holiday costs the right number of days and says so
      before submission, not after

---

**→ HR REVIEW MILESTONE.** Phibi books, approves, refuses and cancels leave on
staging, for somebody other than herself, and reconciles a balance by hand against
the ledger. Anything she cannot do without asking is a defect. Capture every change
as a roadmap edit rather than a message.

---

# Stage 5 — Lifecycle: onboarding, probation, offboarding

**Goal:** a joiner arrives, is set up, is confirmed or not, and one day leaves —
with a record of each step and nobody having to remember what comes next.

**Estimate:** 10 days. **HR review: YES.** **Demo to Funso:** yes.

Everything so far records what is true. This stage records what is *supposed to
happen*, which is a different kind of problem: a checklist that nobody finishes
is worse than no checklist, because it looks like assurance.

Two of the three ends of this stage carry real exposure. Probation is the one
the National Industrial Court has ruled on, and offboarding is where access to
personal data outlives employment.

### Before you start — what only Phibi can answer

| Question | Blocks |
|---|---|
| Probation length per contract type, and whether it differs for interns and corps members | 5.3 |
| What actually happens today on a joiner's first week — who does what, in what order | 5.2 |
| What happens today on exit: asset return, account deactivation, final settlement, certificate of service | 5.4 |
| Whether there is a written handbook procedure for any of it, and where it lives | 5.1 |
| The gadget policy, if one is written down | 5.5 |

**Do not invent a probation length.** Three months and six months are both
ordinary in Nigeria, and a probation that runs a month longer than policy is not
a tidy-up: it is a month of somebody's employment held open without authority.

### The decision this stage turns on

**Unilateral extension of probation has been held unlawful.** The end date is
therefore not a soft target, and this stage should treat a probation that reaches
its end without a recorded decision as a failure of the system rather than a
gentle reminder. Whether the Group's position is that silence confirms or that
silence extends is a question for Folahan with legal advice, not a default to be
chosen here — and 5.3 below is built so that either answer is a change to one
rule.

### What already exists and should not be rebuilt

- `Employment.probation_end_date` is recorded, and Step 3.3 already warns at
  60, 30 and 7 days. 5.3 adds the decision, not the reminder.
- `Invitation` (Step 2.7) already creates an account and emails a set-password
  link. 5.2 puts that step in a checklist; it does not write it again.
- The document vault (Stage 3) already holds contracts and certificates. 5.2
  collects documents by asking for them, not by storing them somewhere new.
- The alert engine takes a new kind of deadline as a function in `SOURCES`. Every
  reminder this stage needs goes there.

---

### Step 5.1 — Task templates and checklists

**Branch:** `feature/POS-5.1-checklists`
**Depends on:** 2.7

**Build**
- `TaskTemplate`: a named list of steps for a kind of event — joining, leaving,
  changing role
- `TaskTemplateItem`: one step, with who it falls to (HR, IT, the line manager,
  the employee), how many days after the event it is due, and whether it blocks
  the event being called complete
- `Checklist` and `ChecklistItem`: an instance of a template against one person,
  created when the event happens
- Each assignee sees their own items and nobody else's

**Why templates rather than a fixed list.** What happens when somebody joins is
a fact about the Group that changes, and HR flagged the assignable checklist as
an open question. Making it configuration means the answer can change without a
release, the same as `LeaveType` and `DocumentType`.

**Things that will go wrong here**
- **A checklist nobody finishes is worse than none**, because it reads as
  assurance. Something has to surface the ones that have stalled, and the
  obvious place is the alert engine rather than a dashboard nobody opens.
- **An item assigned to a role rather than a person** has no owner the day
  nobody holds that role. Resolve to a person when the checklist is created, and
  record who it resolved to.
- **Changing a template must not change checklists already in flight.** Somebody
  half way through joining should not acquire three new steps because HR edited
  the template this morning. Copy the items in at creation.

**Acceptance criteria**
- [ ] Adding or reordering a step requires no code change and no migration
- [ ] A checklist created from a template is unaffected by later edits to it
- [ ] Each assignee sees only their own items
- [ ] An item with no assignable person is visible to HR rather than to nobody
- [ ] A checklist reports what is outstanding, what is overdue, and what blocks
      completion
- [ ] `view_security_tests.py` covers every view, permitted and denied

---

### Step 5.2 — Onboarding

**Branch:** `feature/POS-5.2-onboarding`
**Depends on:** 5.1

**Build**
- Starting an employment offers to create the joining checklist
- Document collection as checklist items that point at the vault, so "signed
  contract received" is answered by a document existing rather than by a tick
- Account creation as a checklist item that uses the Step 2.7 invitation
- An HR view of everybody currently onboarding, and where each one has got to

**Why a tick is not enough for a document.** "Signed contract received" ticked by
somebody who meant to file it later is exactly the gap that matters in a dispute.
Where a step is satisfied by a document, the item should read the vault.

**Acceptance criteria**
- [ ] Starting an employment creates the checklist from the current template
- [ ] An item tied to a document type completes only when such a document exists
- [ ] Issuing a login from a checklist item uses the existing invitation flow
- [ ] The onboarding view shows every joiner and the step each is stuck on
- [ ] Nothing is deleted when onboarding finishes; the record stays

---

### Step 5.3 — Probation

**Branch:** `feature/POS-5.3-probation`
**Depends on:** 5.1

**Build**
- Standards recorded at the start: what this person is being assessed against
- Scheduled check-ins as checklist items, due before the end date
- A decision recorded before the end date: confirmed, not confirmed, or extended
  where the contract provides for it
- The decision produces a document in the vault — a confirmation letter is
  evidence, not a status field

**This is the step with a court ruling behind it.** Unilateral extension of
probation has been held unlawful. Practically:

- A probation reaching its end with no decision is a **failure**, not a pending
  item. It should be impossible to miss quietly, which means it goes to the alert
  engine and to a page somebody actually opens.
- An extension needs a basis. If the contract does not provide for one, the
  system should say so rather than offering it as a third button.
- **Whether silence confirms or silence extends is not ours to choose.** Build
  the rule in one place, named, so that whichever answer comes back is a change
  to that function and to its tests. See ADR-0012 and
  `lifecycle/probation.py::outcome_of_silence`.
- Standards recorded *at the start* are the whole point. A standard produced
  after somebody has failed it is not a standard, and the court will say so.

**Acceptance criteria**
- [ ] Standards are recorded when probation begins, and cannot be edited after
      the end date without leaving a trace
- [ ] A decision cannot be recorded without a reason and an author
- [ ] A probation past its end date with no decision appears on the alert engine
      and on an HR page, and stays there
- [ ] A confirmation or non-confirmation writes a document into the vault
- [ ] The "silence" rule lives in one named function with its own tests

---

### Step 5.4 — Offboarding

**Branch:** `feature/POS-5.4-offboarding`
**Depends on:** 5.1, 5.3

**Build**
- Ending an employment offers to create the leaving checklist
- Notice period worked out from the employment, not typed in
- Exit interview recorded, or recorded as declined
- **Access revocation as a step that actually revokes**, not one that reminds
  somebody to
- Final settlement: the untaken leave balance at the last working day, handed to
  Finance rather than calculated here
- Certificate of service produced as a document

**Access revocation is the one to get right.** `access_application` exists
precisely so that access can be withdrawn without deleting the account and losing
the audit trail anchored to it. The checklist item should remove it, record that
it did, and say so — a tick next to "revoke access" that revokes nothing is the
worst outcome in this stage, because everybody believes it.

**Things that will go wrong here**
- **A leaver's documents and record do not disappear**, and should not. Retention
  is Stage 6.4. What ends is access, not the record.
- **Somebody who leaves and returns** is one `Person` with a second
  `Employment`. The offboarding must not close anything that a rehire would need.
- **The final leave balance is a number Finance acts on.** It is produced here
  and paid elsewhere; this stage must not imply it has been paid.

**Acceptance criteria**
- [ ] Ending an employment creates the leaving checklist
- [ ] The access revocation step removes `access_application` and records it
- [ ] A revoked account can still be found in the access log and in the register
- [ ] The final leave balance is shown as at the last working day
- [ ] A certificate of service is written into the vault
- [ ] A rehire creates a second employment without disturbing the first

---

### Step 5.5 — Assets

**Branch:** `feature/POS-5.5-assets`
**Depends on:** 5.1

**Build**
- `Asset`: what it is, its identifier, which entity owns it, its condition
- Issue and return against a person, with dates and condition at each end
- Outstanding assets appear on the leaving checklist and block its completion
- An asset register HR and IT can both read

**Why it belongs in this stage rather than its own.** The only moment anybody
reliably thinks about a laptop is when somebody is leaving with it. An asset
register maintained separately from offboarding is an asset register that is
wrong.

**Acceptance criteria**
- [ ] An asset can be issued to one person at a time and the history is kept
- [ ] Outstanding assets block a leaving checklist being called complete
- [ ] Condition is recorded at issue and at return
- [ ] An asset belonging to one entity is not silently issued to another's staff
- [ ] Nothing is deleted; a written-off asset is marked, not removed

---

**→ HR REVIEW MILESTONE.** Phibi runs a joiner and a leaver end to end on
staging, for somebody other than herself, and checks that the access revocation
actually revoked. Anything she cannot do without asking is a defect. Capture
every change as a roadmap edit rather than a message.

---

# Stage 6 — Compliance

**Goal:** the Group can show, without preparing anything, what it told people, what
they acknowledged, what it owes each regulator and when, how long it keeps what, and
what it has deleted.

**Estimate:** 12 days. **HR review: YES.** **Demo to Funso:** yes.

Everything so far records what happens inside the Group. This stage records what the
Group owes **outsiders** — a regulator, a pension administrator, an employee
exercising a right — and that changes two things.

**The deadlines are not ours to move.** A leave request sitting unanswered for a week
is an annoyance. A PAYE remittance missed on the 10th is a penalty that compounds
daily, per entity, whether or not anybody noticed.

**The evidence is the product.** A policy nobody acknowledged is not a policy, it is a
document. The National Industrial Court's fair-hearing doctrine turns on being able to
show that somebody was told the rule before they broke it — which means the
acknowledgement, not the policy, is the thing being built.

### Before you start — what only other people can answer

| Question | Who | Blocks |
|---|---|---|
| Which policies exist today, where they live, and which are current | Phibi | 6.1 |
| Who has to acknowledge which policy, and on what trigger — joining, a new version, annually | Phibi | 6.2 |
| Whether acknowledgement is recorded anywhere today, and how | Phibi | 6.2 |
| Who actually files each statutory return, for each of the three entities | Victory | 6.3 |
| Which returns have been filed this year, per entity, and where the receipts are | Victory | 6.3 |
| Retention period per record type — a legal question, not an HR preference | Folahan, with legal advice | 6.4 |
| Whether "delete" means delete, or anonymise and keep the shape | Folahan, with legal advice | 6.5 |
| Whether the Group has appointed a Data Protection Officer | Folahan | 6.7 |

**Do not invent a retention period.** Six years and seven years are both ordinary for
employment records, and a file destroyed a year early is not a tidy-up: it is evidence
the Group no longer has in a dispute it did not know was coming.

### The decision this stage turns on

**Everything in this system is append-only, and the NDPA requires deletion.** Those
two statements are in direct conflict and Step 6.5 is where they meet.

`AccessLog`, `ProbationDecision`, `AssetIssue`, `Document`, `LeaveLedgerEntry` and the
rest were all built so that nothing is ever removed — that is the property the whole
thing rests on. The Act says personal data may not be kept longer than the purpose
requires. Both cannot be satisfied by the same row.

**The resolution is that they are different facts.** "Somebody read Ada's file on 3
March" and "that somebody was Chidi and the file was Ada's" are separable: the first
is the audit trail, the second is the personal data. Erasure under 6.5 must remove the
second and keep the first, so that a log which says *a read happened* survives a log
which can say *whose*.

That is a design decision with legal consequences and it is **not settled**. It is
written up as **ADR-0013** and is with Folahan. If the answer comes back "delete the
row", every append-only guarantee in the codebase needs revisiting — and it is much
cheaper to learn that now.

The numbers, since they are what make the choice concrete: twenty-six of the
twenty-eight models holding personal data refuse deletion outright, and twenty-two of
the thirty-four links to a person are not nullable. Neither answer is free.

### What already exists and should not be rebuilt

- `DocumentType.retention_basis` and `retention_years` already exist and are recorded
  at Step 3.1. They are blank on every seeded type because nobody has answered. 6.4
  fills them in and gives them somewhere to be read from; it does not add the fields.
- The alert engine in `documents/alerts.py` already turns "a date, a threshold and a
  recipient" into idempotent email with a record of having sent it. **A statutory
  deadline is that shape.** 6.3 adds a source function to `SOURCES`; it does not build
  a second reminder system.
- `AccessLog` already records who read what. 6.6 reads it; it does not extend it.
- `Entity.is_legal_employer` already separates the three filers from the Group itself.

---

### Step 6.1 — Policies and their versions

**Branch:** `feature/POS-6.1-policies`
**Depends on:** Stage 3 (the vault)

**Build**
- `Policy`: a named thing that persists across rewrites — "Disciplinary procedure"
- `PolicyVersion`: the document itself, with a version, an effective date and the file
  in the vault
- A policy library HR maintains and everybody can read
- Superseding a version, never replacing it

**Why two models rather than one.** The question asked in a dispute is "what did the
policy say in March", not "what does it say now". One model with an editable file
answers only the second, and answers it in a way that looks authoritative.

**Things that will go wrong here**
- **A version with no effective date** is a document nobody can place in time. It is
  the whole point of the model and it must not be optional.
- **Two versions in force at once.** Effective-dating needs the same treatment
  `SalaryRecord` got: the outgoing one closes the day before the new one opens, so no
  date falls in both or in neither.
- **The current version is a query, not a flag.** A boolean gets out of step the first
  time somebody backdates a version.

**Acceptance criteria**
- [ ] A policy keeps its history when a new version is published
- [ ] "What was in force on this date" is answerable for any past date
- [ ] A version cannot be published without an effective date and a file
- [ ] No two versions of one policy are in force on the same day
- [ ] Everybody can read the current version of every policy that applies to them
- [ ] `view_security_tests.py` covers every view, permitted and denied

---

### Step 6.2 — Acknowledgements

**Branch:** `feature/POS-6.2-acknowledgements`
**Depends on:** 6.1

**Build**
- `Acknowledgement`: this person, this **version**, this moment
- A page showing somebody what they have not yet acknowledged
- An HR view of who has not acknowledged what, by policy and by person
- Acknowledgement requested on the trigger Phibi specifies — joining, a new version,
  annually, or some combination

**This is the step the fair-hearing defence rests on.** Everything else in the stage is
administration; this is evidence.

**Things that will go wrong here**
- **Acknowledging a policy rather than a version.** Somebody who agreed to the March
  version has not agreed to the September one, and a record that cannot tell them
  apart is worth nothing in a hearing.
- **An acknowledgement that can be created by HR on somebody's behalf** is not an
  acknowledgement. If a paper record has to be entered, it is a different thing and
  should say so on its face — recorded by, on behalf of, from what evidence.
- **A tick with no opportunity to read.** The acknowledgement should be attached to
  having been shown the document, not to a checkbox on a form.
- **Never deleted.** Somebody who acknowledged and later disputes it is precisely when
  the row matters.

**Acceptance criteria**
- [ ] An acknowledgement names a version, not a policy
- [ ] A new version makes previous acknowledgements outstanding again
- [ ] Somebody can see what they owe and acknowledge it in one place
- [ ] HR can see who is outstanding, by policy and by person
- [ ] An acknowledgement entered on somebody's behalf is visibly different from one
      they made themselves
- [ ] Acknowledgements cannot be edited or deleted

---

### Step 6.3 — The statutory obligation register

**Branch:** `feature/POS-6.3-statutory-register`
**Depends on:** Stage 1 (entities)

**Build**
- `StatutoryObligation`: the kind of filing, its cadence, its deadline rule
- `ObligationInstance`: one period, for one entity, with an owner, a due date, a status
  and the filed receipt in the vault
- Generation of the next period's instances from the cadence
- A register page per entity, and one across the Group
- Due dates into the existing alert engine

**Three of everything.** CISD, GX Media House and Switch each file separately, and a
register that reports at group level will say "done" when one entity has filed and two
have not. Every instance belongs to exactly one entity.

The deadlines are facts of Nigerian law rather than Group policy, so unlike a probation
length they can be written down here: PAYE by the 10th of the following month, pension
within 7 working days of paying salaries, NHF within one month, NSITF before the 16th,
ITF annually by 1 April, NDPC compliance audit return by 31 March. **Who files each of
them, per entity, is a fact about the Group** and is Victory's to answer.

**Things that will go wrong here**
- **A receipt is the evidence, not the status.** "Filed" with nothing attached is a
  claim. Treat it the way Stage 5 treats a confirmation letter: the status can be
  recorded when it happens, and it stays visibly unevidenced until the receipt is in
  the vault.
- **A missed deadline must not age off.** The same rule as an undecided probation: one
  nobody filed in March is still unfiled in September, and a page that stops showing it
  has hidden the problem rather than solved it.
- **Weekends and public holidays.** "Within 7 working days" is not seven days, and the
  calendar built in Stage 4 already knows the difference. Use it.
- **Do not build a second alert system.** `SOURCES` in `documents/alerts.py` takes a
  new function and everything below it — the sending, the recording, the idempotency —
  is written once and already tested.

**Acceptance criteria**
- [ ] Every obligation instance belongs to exactly one legal employer
- [ ] The group view shows three rows where three entities owe the same filing
- [ ] A due date is worked out from the rule, using working days where the rule says so
- [ ] An overdue filing appears on the alert engine and on a page, and stays there
- [ ] A filing marked done with no receipt is visibly incomplete
- [ ] Nothing is deleted; a filing corrected later supersedes rather than overwrites

---

### Step 6.4 — The retention schedule and lawful basis

**Branch:** `feature/POS-6.4-retention-schedule`
**Depends on:** Stage 3

**Build**
- A retention schedule per record type, read from one place rather than scattered
- `retention_basis` and `retention_years` filled in for every document type
- Lawful basis recorded per processing purpose, as the Act requires
- A page showing what is due for erasure and when — **which erases nothing**

**This step records the rules and acts on none of them.** That separation is deliberate
and is the reason it is not one step with 6.5: writing down a retention period is
reversible, and running the erasure it implies is not.

**Things that will go wrong here**
- **A default retention period.** There must not be one. A record type with no period
  recorded is a question for Folahan, and the page should say so rather than quietly
  applying a number somebody guessed.
- **The clock start matters as much as the length.** Seven years after issue and seven
  years after the employee leaves are different dates, sometimes by decades.

**Acceptance criteria**
- [ ] Every record type either has a retention rule or is visibly missing one
- [ ] Nothing in this step deletes or anonymises anything
- [ ] The "due for erasure" page is answerable for a future date
- [ ] Lawful basis is recorded per purpose and is readable

---

### Step 6.5 — Erasure

**Branch:** `feature/POS-6.5-erasure`
**Depends on:** 6.4, and **ADR-0013**, which is open

**Build**
- Erasure of personal data whose retention period has run out
- An erasure log: what was erased, under which rule, when, and by what run
- A refusal path: a record under legal hold, or attached to a live case, is not erased
- Nothing automatic until somebody has watched it run in dry-run against real data

**This is the first thing in the codebase that destroys anything.** `CLAUDE.md` says
records are superseded, never removed, and the models are built to refuse deletion.
This step is the single exception and it must be more auditable than the records it
destroys, not less.

**Things that will go wrong here**
- **Erasing the audit trail along with the data.** See the decision above. If the
  answer is anonymise, `AccessLog` keeps its row and loses its subject; if the answer
  is delete, this step is far larger than it looks and the ADR needs to say so.
- **A legal hold that nothing checks.** A dispute freezes retention. If there is
  nowhere to record a hold, erasure will one day destroy the evidence in a live case.
- **Running it on a schedule before anybody has seen it run.** Dry-run first, with a
  report somebody reads, for at least one full cycle.
- **Cascading deletes.** A `PROTECT` that refuses is a good outcome here. A `CASCADE`
  discovered at this point would take rows nobody intended.

**Acceptance criteria**
- [ ] A dry run reports exactly what a live run would do, and changes nothing
- [ ] Every erasure is logged with the rule it was made under
- [ ] A record under legal hold is never erased, and the refusal is recorded
- [ ] The audit trail survives erasure of the data it refers to
- [ ] Nothing runs unattended until a dry run has been reviewed in writing

---

### Step 6.6 — Data subject access

**Branch:** `feature/POS-6.6-subject-access`
**Depends on:** 6.4

**Build**
- A complete export for one person: record, documents, leave, checklists, assets,
  acknowledgements, and who has read their file
- A record of the request, who made it, when, and when it was answered
- The 30-day clock the Act sets, on the alert engine

**Completeness is the hard part.** An export that misses a module is worse than no
export, because it is handed over as though it were everything. Every stage that adds
a model adds a line here, and 6.6 should fail loudly when it meets a model it does not
know about rather than quietly omitting it.

**Things that will go wrong here**
- **Other people's data in somebody's export.** A leave approval names the approver; a
  checklist step names who did it. Deciding what belongs to the subject and what
  belongs to a colleague is the whole content of this step.
- **The request itself is personal data**, and it has its own retention.

**Acceptance criteria**
- [ ] The export covers every model holding personal data, enumerated not guessed
- [ ] A new model that nobody added to the export makes the tests fail
- [ ] No third party's personal data appears in somebody else's export
- [ ] A request records who asked, when, and when it was satisfied
- [ ] An unanswered request past 30 days appears on the alert engine

---

### Step 6.7 — The breach register

**Branch:** `feature/POS-6.7-breach-register`
**Depends on:** none

**Build**
- `Breach`: what happened, when it was discovered, what data, how many people, what was
  done
- The 72-hour NDPC notification clock, from discovery rather than from occurrence
- Whether data subjects were notified, and when
- Visible to HR and the Executive Director only

**Small and almost entirely unused, which is the point.** A register built after the
first breach is a register written under pressure by somebody guessing what should have
been recorded.

**Acceptance criteria**
- [ ] The 72-hour clock runs from discovery and is shown as a deadline, not a duration
- [ ] A breach cannot be closed without recording what was done about it
- [ ] Entries are append-only
- [ ] Access is HR and the Executive Director. Not Finance, not team leads

---

**→ HR REVIEW MILESTONE.** Phibi publishes a policy, a second version of it, and
confirms that somebody who acknowledged the first is shown as outstanding on the
second. Victory walks the statutory register for one entity and says whether the owners
and dates are right. Anything either of them cannot do without asking is a defect.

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

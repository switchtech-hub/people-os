# Database model changes

Every migration gets an entry here, in the same commit as the migration.
Newest first. Enforced by `scripts/guardrails.py::check_dbmodel_changes_updated`.

Format:

```
## YYYY-MM-DD — Short description (Author)
- What changed, and why
- Backwards compatible: yes/no. If no, what the release order must be
```

---

## 2026-10-31 — Stage 9 Pay app (Festus Oyebami)

- `pay/0001_initial.py` — the full payroll data model.
- **SalaryStructure / SalaryStructureLine** — named templates that split gross into
  components (basic, housing, transport, other). Lines are unique per code within a
  structure. Optional entity FK; null means group-wide.
- **DeductionType / BenefitType** — configuration tables for statutory and voluntary
  deductions and employer-provided benefits.
- **Deduction / Benefit** — per-employment effective-dated records linking an employment
  to a type with an optional rate override or fixed amount.
- **PayrollRun** — one month's payroll for one entity. State machine:
  DRAFT → CALCULATED → REVIEWED → APPROVED → DISBURSED.
  Unique constraint on (entity, period_year, period_month).
- **Payslip / PayslipLine** — point-in-time pay records. One payslip per person per run.
  Lines capture component names and amounts at calculation time.
- **AuditExport** — immutable log of who exported payroll data and when.
- Backwards compatible: yes (new tables only).

---

## 2026-10-20 — `FiledThing` test model (Festus Oyebami)

- `libsupport/0003_filedthing.py` — concrete test model for `FileFieldsModel` mixin.
- Test-only table, not installed outside the test settings. No production impact.

## 2026-09-10 — `ProfileChangeRequest` (Festus Oyebami)

- `people/0005_profilechangerequest.py` — one new table.
- HR confirmed employees may update certain details "subject to HR approval". That is a queue
  with a state machine, not an editable form: **the record is not touched until somebody
  accepts the change**, and the request survives afterwards as the reason it changed.
- **One request per field**, not per form, so HR can accept a new phone number and query a new
  bank account separately.
- Holds the value the record carried when the change was asked for, alongside the requested
  one, so the queue reads as a diff rather than a demand.
- `person`, `requested_by`, `content_type`, `object_id` and `field_name` are write-once.
- The set of fields an employee may ask to change lives in `people/self_service.py` as data.
  It is checked in the form (which builds its fields from it), again in the service before
  anything is queued, and **a third time on approval** — a request could have been written
  before a field was taken off the list.
- Backwards compatible: yes. One new table.

## 2026-09-10 — `Assignment` (Festus Oyebami)

- `people/0003_assignment.py` and `0004_alter_assignment_options.py` — one new table, plus a
  custom `view_dataquality` permission.
- **`Assignment` is where a person's work goes**, and it is separate from `Employment` because
  the two answer different questions: employment is who pays you and is legally responsible;
  assignment is whose work you do. Four people on the current roster straddle entities, which
  the prototype could only express by duplicating them into two lists.
- **`reports_to` is a foreign key to a Person, not a name.** The workbook holds a supervisor
  recorded as the free text "Team Lead"; a system storing a name can never surface that, or a
  span of control of six, or a reporting line crossing an entity.
- `entity` may be *any* entity, the Group included — unlike `Employment.employer`, which is
  restricted to entities that actually employ people. Group-level work is a real assignment.
- Effective-dated, so "who did this person report to in March" has an answer.
- A check constraint keeps the allocation between 1 and 100; the rule that concurrent shares
  total 100 is about the *set* and lives in `services.set_assignments`, which replaces the whole
  allocation in one transaction.
- Backwards compatible: yes. One new table.

### Behaviour change worth noting

`Person.objects.visible_to` now narrows by entity and reporting line, which it could not do
before an assignment existed. HR and the Executive Director see people in the entities they can
reach **plus anyone not yet assigned** — otherwise somebody just added to the register would be
invisible to the person adding them. A team lead now sees their direct reports.

## 2026-09-10 — `Employment` and `SalaryRecord` (Festus Oyebami)

- `people/0002_employment_salaryrecord_and_more.py` — two new tables.
- **`Employment`** is the legal relationship: employer, contract type, start and end dates,
  probation end, notice period. `employer` is validated against
  `core.validators.validate_legal_employer`, so Greenswitch Group can never appear.
- **A partial unique constraint enforces one current employment per person** —
  `UniqueConstraint(fields=["person"], condition=Q(end_date__isnull=True))`. In the database
  rather than only in the service, because two overlapping employments would quietly double
  someone in every headcount and every payroll run.
- A check constraint refuses an end date before the start date.
- `person`, `employer` and `start_date` are write-once. Correcting who employed someone is a
  new employment, not an edit.
- **`SalaryRecord`** is effective-dated rather than a column on `Employment`, because "what
  were we paying in March" has to have an answer and an overwritten field cannot give one.
  Changes go through `services.change_salary`, which closes one record and opens the next
  inside a single transaction.
- `libsupport/0002_widget_origin.py` — a foreign key on the test-support model, added to cover
  the `lib` fix below.
- Backwards compatible: yes. New tables only.

### Fix to `lib`, found by this step

`FieldImmutabilityControlMixin` silently protected nothing on **foreign key** fields. It
stashed loaded values by declared field name, while Django loads a FK into its `attname`
(`employer_id`) — so there was never a match to compare and the check passed on every change.
Every existing use happened to be a plain field, so nothing had exposed it. It now resolves
names to attnames. Worst kind of failure for a control like this: everything looked configured.

## 2026-09-10 — The person register (Festus Oyebami)

- `people/0001_initial.py` — five new tables: `Person`, and four that hang off it.
- **`Person` holds only what everyone with access to the register may see** — legal name,
  preferred name, date of birth, gender. Legal name is kept alongside a preferred name
  because contracts and statutory returns need the name on the documents.
- **`StatutoryIdentity`** (1:1) — NIN, TIN, state of residence, PFA and RSA PIN, NHF number.
  NIN and TIN are unique *where present*, via constraints conditioned on non-blank, so the
  many records that have neither yet do not collide.
- **`BankAccount`** (1:1) is separate from `StatutoryIdentity` because different people need
  each. Finance runs payroll and must see an account number; it is deliberately excluded
  from personal files.
- **`ContactDetail`** (1:1) and **`NextOfKin`** (many) complete the record.
- Splitting the sensitive parts into their own models is what makes "a team lead sees the
  person but not their identity numbers" one absent row in the permission table rather than
  field-level logic in every template.
- `state_of_residence` is a controlled list of the 36 states plus the FCT. It is not
  decoration: PAYE is remitted to the internal revenue service of the state the employee
  lives in, not the one the employer is registered in.
- Backwards compatible: yes. New tables only.

## 2026-09-10 — `AccessLog` (Festus Oyebami)

- `accounts/0004_accesslog.py` — records who *read* a sensitive record, as distinct from the
  change audit every model already inherits, which records who *wrote*. Only the former can
  answer an employee asking who has been through their file.
- Columns: reader, content type, object id, view name, path, IP address. The timestamp is the
  inherited `created_date`. Two indexes: (content_type, object_id) for "who has seen this
  record", and descending created_date for the recent-first list.
- **Append-only.** `save()` refuses to update an existing row and `delete()` refuses outright,
  enforced on the model rather than only in the admin, so no code path can tidy the trail.
  The admin additionally declines add, change and delete.
- `SensitiveReadLogMixin` moved from `peopleos/lib/views.py` to
  `peopleos/apps/accounts/mixins.py`: it writes to an app model, and `lib` is shared
  infrastructure that apps depend on rather than the reverse.
- Backwards compatible: yes. One new table.

## 2026-09-10 — `EntityMembership`, and the role groups (Festus Oyebami)

- `accounts/0003_entitymembership.py` — one new table recording which entities a user may
  see, unique on (user, entity). Only meaningful for roles that are not group-wide: HR,
  Finance and the Executive Director see every entity by virtue of their role, so they
  hold no rows here.
- **No migration creates the role groups.** They are synced from
  `accounts/roles.py::ROLE_PERMISSIONS` by a `post_migrate` receiver, so a deploy, a fresh
  database and a test database all converge on whatever the table says. It sets rather
  than adds permissions, so deleting an entry from the table removes it from the group on
  the next migrate.
- Backwards compatible: yes. One new table, no changes to existing ones.

## 2026-09-10 — Reference data: `Entity`, `Department`, `Location` (Festus Oyebami)

- `core/0001_initial.py` — three new tables.
  - `Entity` carries `is_legal_employer`, plus `employer_tin`, `paye_state` and
    `pension_employer_code` which are only meaningful when that flag is true. `code` is a
    write-once field: it ends up in exports and filenames.
  - `Department` is group-wide, not scoped to an entity — Research & Data exists in more
    than one company and duplicating the name per entity would make "everyone in Research
    & Data" a join across rows meaning the same thing. The entity/department pairing
    belongs on `Assignment` in Step 2.3.
  - `Location` records where people work from.
- `core/0002_seed_reference_data.py` — data migration seeding four entities, eight
  departments and the Na-aka Hub. `is_legal_employer` is true for CISD, GX and Switch and
  false for Greenswitch Group, per the Executive Director's decision of 2 September 2026.
  Employer TIN and pension employer code are left blank: Finance holds the real values and
  a placeholder would look like an answer. Reversible, and idempotent on a second run.
- Backwards compatible: yes. New tables only.

## 2026-09-02 — Initial user model (Funso Oyebami)
- `accounts.User`: UUID primary key, email as the identity, no username field.
  Created in Stage 0 because `AUTH_USER_MODEL` must be set before the first migration.
- `libsupport` test-support models (`Widget`, `DatedRate`, `ScopedThing`) exist only
  under `peopleos.settings.test` and are never installed elsewhere.
- Backwards compatible: yes — first migration.

## 2026-09-10 — `access_application` permission on `User` (Festus Oyebami)

- Adds a custom permission `accounts.access_application` via `User.Meta.permissions`.
  Every role will hold it; revoking it suspends a person's access without deleting the
  account their audit trail is anchored to.
- Migration `accounts/0002_alter_user_options.py` — Meta options only, no schema change.
- Also applies the django-axes migrations (`axes.0001`–`0010`), which add its own
  `AccessAttempt`, `AccessLog` and `AccessFailureLog` tables.
- Backwards compatible: yes. No columns added, altered or dropped on existing tables.

## 2026-09-11 — `Invitation` (Festus Oyebami)

- Adds `accounts.Invitation`: one row per invitation sent, with the address it went to.
  `created_user` and `created_date` from `ProjectBaseModel` record who sent it and when,
  so resending writes another row rather than overwriting the first — the record answers
  "how many times was this person asked, and where did it go".
- `sent_to` is stored rather than read back off the user, because an address can be
  corrected afterwards and the question a month later is where the message actually went.
- **No token is stored.** The link is built from Django's password-reset token, derived
  from the password hash and last login, so it expires on use. Holding a token in a table
  would mean holding something that grants access to an account.
- `can_be_deleted()` returns `False` — an invitation is evidence that access was granted.
- Migration `accounts/0005_invitation.py` — one new table, no changes to existing ones.
- Backwards compatible: yes.

## 2026-09-18 — `DocumentType` and `Document` (Festus Oyebami)

- Adds `apps/documents` with two models.
- `DocumentType` is configuration: name, whether it expires, whether it is mandatory,
  which contract types it applies to (`ArrayField`), the retention basis and period, and
  whether it is still in use. Adding a type is a row, not a deployment — that is the
  only reason the list will stay accurate. Retired rather than deleted, so documents
  already filed keep their meaning.
- `Document`: person, type, file, original filename, content type, size, SHA-256
  checksum, issued and expiry dates, a note, and `superseded_by` as a self-referential
  `OneToOneField` — one-to-one, so two documents cannot both claim to replace the same
  one. Enforced by the database, not only by the service.
- `created_user` from `ProjectBaseModel` is who uploaded it. No second "uploaded by"
  field: two fields that must agree eventually will not.
- `can_be_deleted()` returns `False` on both. Documents are superseded, never replaced.
- Check constraint `document_expires_after_issue`; indexes on `(person, -created_date)`
  and on `expires_on`, which Step 3.2 will query every time it runs.
- **Settings change in the same commit:** `MEDIA_URL = None`. Django's default is `/`,
  which makes `file.url` return a real-looking path. With `None` it raises.
- Migration `documents/0001_initial.py` — two new tables, nothing existing touched.
- Backwards compatible: yes.

## 2026-09-18 — `ExpiryAlert` (Festus Oyebami)

- Adds `documents.ExpiryAlert`: a record that somebody was warned, not only an email
  that was sent. `created_date` is when; `sent_to` is where it went; `threshold_days`
  says which warning it was.
- **`UniqueConstraint(content_type, object_id, threshold_days)`** is what makes running
  the command twice harmless. Not a convention in the code that a later change can route
  around — the database will not hold a second warning at the same threshold about the
  same thing, even if two runs overlap.
- Generic (`content_type` + `object_id`) rather than a foreign key to `Document`,
  matching `accounts.AccessLog`. Step 3.3 puts contract ends and probation ends through
  the same engine and asks that adding a kind of expiring thing take no change to the
  sending code.
- `expires_on` is copied onto the row so the record still reads correctly if the date is
  afterwards corrected.
- `emailed` is False for a threshold already overtaken by a nearer one before anything
  ran — recorded so it does not resurface, without anybody being emailed twice about one
  document in a single run.
- `can_be_deleted()` returns `False`: deleting a row would make the same warning send
  again and would erase the evidence that somebody was told.
- Migration `documents/0002_expiryalert.py` — one new table, nothing existing touched.
- Settings: `DOCUMENT_EXPIRY_ALERT_DAYS`, default `[60, 30, 7]`.
- Backwards compatible: yes.

## 2026-09-18 — `ExpiryAlert.kind` (Festus Oyebami)

- Adds `kind` to `documents.ExpiryAlert` (`DOCUMENT`, `CONTRACT_END`, `PROBATION_END`)
  and replaces the uniqueness rule with
  `UniqueConstraint(content_type, object_id, kind, threshold_days)`.
- **This is a correctness fix, not a tidy-up.** A contract end and a probation end both
  hang off the same `Employment` row. Without `kind`, the sixty-day warning for one
  would occupy the only slot and silence the other — surfacing months later as "nobody
  told us about his probation", with nothing in the table to explain it.
- Existing rows default to `DOCUMENT`, which is what they all are.
- Migration `documents/0003_remove_expiryalert_one_alert_per_threshold_per_thing_and_more.py`
  — adds a column, swaps a constraint. No data is rewritten.
- Backwards compatible: yes.

## 2026-09-18 — `AccessLog.outcome` (Festus Oyebami)

- Adds `outcome` to `accounts.AccessLog` (`GRANTED` / `DENIED`), defaulting to `GRANTED`,
  which is what every existing row is.
- **Needed for the log to stay truthful.** Step 3.4 records refused attempts as well as
  successful reads — somebody working through document identifiers to see which ones
  answer is the clearest signal of an insider problem this system can produce, and it is
  invisible if only successes are kept. Without this column a refusal and a read would
  look identical, and the page that answers "who has seen my file" would name somebody
  who was turned away. That is a worse answer than saying nothing.
- Migration `accounts/0006_accesslog_outcome.py` — one column, default applied in place.
- Backwards compatible: yes.

## 2026-09-18 — `LeaveType` (Festus Oyebami)

- Adds `apps/leave` with one model. Configuration, not code: name, paid, whether it
  accrues, the entitlement in working days, which contract types it applies to, whether
  a certificate is required and after how many days, whether it may be taken before
  probation ends, whether it may be taken in half-days, and whether it is still in use.
- `entitlement_days` is a **decimal to one place**, not an integer and not a float. A
  half-day is a real unit — somebody taking a morning for a clinic appointment should
  not spend a whole day — and a quantity people argue about does not belong in a binary
  fraction. This is the decision that is painful to change later, because it will be in
  every ledger row from Step 4.3 onwards.
- Two check constraints. `annual_leave_not_below_the_statutory_floor` refuses a type
  marked as the statutory annual leave that grants fewer than six working days; the
  Labour Act floor is enforced at the database and not only in `clean()`, because a data
  migration, a shell or a fixture all go round `clean()` and this mistake is invisible
  afterwards. `leave_entitlement_not_negative` is the obvious companion.
- `is_annual_entitlement` exists so the floor applies to the right type only.
  Compassionate leave of three days is not a breach of anything.
- `can_be_deleted()` returns `False`. Types are retired, so leave already taken keeps
  its meaning.
- Registered in the admin under the `SuperuserOnlyAdmin` pattern from `core`, because
  configuration HR owns has to be editable without a deployment.
- Migration `leave/0001_initial.py` — one new table, nothing existing touched.
- **No seed data.** The step says "the types Phibi confirms, and no others", and she has
  confirmed none yet. The table ships empty on purpose.
- Backwards compatible: yes.

## 2026-09-18 — `PublicHoliday` (Festus Oyebami)

- Adds `leave.PublicHoliday`: date, name, the entities it applies to, whether it has
  been gazetted, and a note.
- **Editable data, not a list in the code.** Nigerian public holidays are gazetted at
  short notice and the Eid dates move with the moon. A calendar compiled into the
  application is wrong by design; one loaded at deploy is wrong by the second week of
  Ramadan.
- `entities` is a many-to-many, empty meaning national. That is the common case and
  saves whoever enters Independence Day from listing all three companies.
- **`is_confirmed` is a deviation from the field list in the roadmap step, and
  deliberate.** A date the Federal Government has gazetted and a date we have estimated
  are different things. Without the flag the seed migration would have to either omit
  Eid and Maulud — leaving holes that silently overcount somebody's leave — or state
  guesses as fact, which is the same mistake as hard-coding the calendar arriving by a
  longer route. Ten of the twenty-six seeded dates are estimates and say so.
- `can_be_deleted()` returns `False`. A holiday that was in force when leave was
  approved is part of why that leave cost what it did; correct it with a note.
- `UniqueConstraint(date, name)` so the seed is re-runnable and two people cannot enter
  the same holiday twice.
- Migrations `leave/0002_publicholiday.py` and `leave/0003_seed_public_holidays.py`
  (reversible). One new table and one join table; nothing existing touched.
- Backwards compatible: yes.

## 2026-09-18 — `LeaveLedgerEntry`, and two required choices on `LeaveType` (Festus Oyebami)

- Adds `leave.LeaveLedgerEntry`: person, leave type, signed days, kind, the date it takes
  effect, the period it is for, and a reason. **A balance is a sum over these and is
  never stored.** A kept number drifts, and the drift is invisible until somebody
  disputes it and nobody can reconstruct how it got there.
- Append-only. `days`, `effective_date`, `kind`, `period`, `person` and `leave_type` are
  immutable once written and `can_be_deleted()` returns `False`. A correction is another
  entry: the mistake stays where it is and the history says what happened.
- **Partial `UniqueConstraint(person, leave_type, kind, period) WHERE period IS NOT NULL`.**
  This is what makes the accrual command safe to run every hour. A double-posted accrual
  is a balance nobody trusts again, and nobody can tell afterwards which half was real.
  Partial because corrections carry no period, and NULLs do not collide in Postgres.
- Adds `accrual_method` and `proration_rounding` to `LeaveType`, both **with no default**.
  A twelfth a month and the whole year in January are both common here; nine and a bit
  days becomes nine, nine and a half or ten depending on a rule nobody has written down.
  Choosing either would be choosing somebody's policy for them, and it would look right
  in the admin for ever. `clean()` refuses a type that accrues without saying how.
- Migration `leave/0004_leavetype_accrual_method_and_more.py` — two nullable columns and
  one new table. Nothing existing is rewritten.
- Backwards compatible: yes.

## 2026-09-18 — `LeaveRequest` and `ApprovalDelegation` (Festus Oyebami)

- Adds `leave.LeaveRequest` with an explicit status rather than a pair of booleans.
  "Approved but cancelled" and "refused and then cancelled" are different things a flag
  cannot tell apart, and somebody will ask which one happened. `ALLOWED_TRANSITIONS` names
  what may follow what; anything else is refused by name rather than quietly allowed.
- `days` is worked out from the working calendar at submission **and stored**, not
  recomputed on the way past. A holiday gazetted after approval must not silently change
  what somebody was told they were spending.
- `approvers` is a many-to-many fixed at submission. A manager who moves on afterwards
  keeps the ability to finish deciding what they were asked, and a new manager does not
  silently inherit it.
- Adds `leave.ApprovalDelegation`: somebody standing in while an approver is away. Two
  check constraints — it cannot end before it starts, and nobody delegates to themselves.
- Adds `TAKEN` and `RETURNED` to `LedgerEntryKind`. Approval writes a negative entry;
  cancelling before the start writes a positive one. Cancelling leave already taken
  writes nothing, because that is a different act and calling both "cancel" is how a
  balance quietly grows.
- `can_be_deleted()` returns `False` on both. A refused request is part of why somebody
  did not take leave that week.
- Migration `leave/0005_alter_leaveledgerentry_kind_approvaldelegation_and_more.py` — two
  new tables, one join table, and a no-op choices change. Nothing existing is rewritten.
- Backwards compatible: yes.

## 2026-09-18 — half-days and carried-day expiry (Festus Oyebami)

- Adds `half_day_start` and `half_day_end` to `leave.LeaveRequest`. A half day is not a
  nicety: it is how a colleague takes a morning for a clinic appointment without spending
  a whole day, and a system that cannot do it gets worked around with unrecorded absence
  — which is worse than not having the system.
- Adds `expires_on` to `leave.LeaveLedgerEntry`, for carried days only. **Days that
  quietly lapse are the single most resented thing in a leave system**, so the date is on
  the entry and shown beside the balance rather than known only to whoever wrote the
  policy.
- Adds `CARRY_OVER` and `LAPSED` to `LedgerEntryKind`.
- Carry-over writes **two** entries: the year is closed out on 31 December and reopened
  on 1 January with whatever is carried. The ledger then reads as a year-end roll rather
  than as a number that mysteriously changed overnight, and a policy of carrying nothing
  still leaves a closing entry saying how much went — a balance that silently reached
  zero over new year is the version people find out about in February.
- Both entries are idempotent through the existing period constraint, on different dates.
- Migration `leave/0006_leaveledgerentry_expires_on_and_more.py` — three nullable columns
  and a no-op choices change. Nothing existing is rewritten.
- Backwards compatible: yes.

## 2026-09-19 — `TaskTemplate`, `Checklist` and their items (Festus Oyebami)

- Adds `apps/lifecycle` with four models. `TaskTemplate` and `TaskTemplateItem` are
  configuration — what happens when somebody joins is a fact about the Group that
  changes, and it changes without a release, the same as `LeaveType` and `DocumentType`.
- **`Checklist` is a copy, not a pointer.** Title, detail, assignee, due date and the
  blocking flag are copied onto `ChecklistItem` when it is created. Editing a template
  must not reach into somebody's half-finished joining and add steps they were never
  told about, or remove one they still owe.
- `ChecklistItem.assignee_role` keeps the role it came from and `assigned_to` records the
  person it resolved to at creation. **A step assigned to a role has no owner the day
  nobody holds that role**, so `assigned_to` is nullable and an unowned item is visible
  to HR rather than silently to nobody.
- `document_type` on both: where a step is answered by a document, completing it reads
  the vault. "Signed contract received" ticked by somebody who meant to file it later is
  exactly the gap that matters in a dispute.
- `can_be_deleted()` is `False` on `TaskTemplate`, `Checklist` and `ChecklistItem` — a
  step somebody was asked to do and did not is part of the record. It is `True` on
  `TaskTemplateItem`, because a template is edited and checklists already made hold
  their own copies.
- Migrations `lifecycle/0001_initial.py` and `0002_alter_checklistitem_status.py` —
  four new tables, nothing existing touched. 0002 is a label on `status`, no data change.

## POS-5.2 — Onboarding

- Adds `action` to `TaskTemplateItem` and `ChecklistItem`. It is the second half of
  the rule `document_type` started: where the platform already holds the fact, the
  step reads it instead of trusting a tick. `ISSUE_LOGIN` closes when the person has
  an account, not when somebody says they made one.
- **No field records "onboarding".** A joining checklist is a `Checklist` whose event
  is `JOINING`, and onboarding is a view over those. A separate `Onboarding` model
  would have given two places for the same facts to disagree about who is joining.
- **Starting an employment does not itself start a checklist.** The offer is on the
  form; the roster importer creates employments without one. Twenty-six joining
  checklists for people who started three years ago would leave the page that shows
  who needs chasing opening on a backlog nobody owes.
- Migration `lifecycle/0003_checklistitem_action_tasktemplateitem_action.py` — two
  added columns, both defaulted, nothing existing rewritten.
- Removed `ChecklistItem.is_overdue()` and `services.is_satisfied_by_a_document()`.
  Both were dead: `evidence_missing()` replaced the second, and nothing ever called
  the first. No database change.
- Backwards compatible: yes.
- Backwards compatible: yes.


## POS-5.3 — Probation

- Adds `Probation`, `ProbationStandard` and `ProbationDecision`, and one more value
  to `LifecycleEvent` (`CONFIRMATION`) so a probation can carry a checklist of
  check-ins the way joining does.
- **Not four more columns on `Employment`.** What matters here is not the dates but
  the paper: what somebody was told they would be assessed against, when they were
  told it, and what was decided. Those are records with their own authors and their
  own moments, and columns on a row HR edits have neither.
- **`ProbationStandard` is added, never edited** — `immutable_fields` covers
  description and date, and `can_be_deleted()` is `False`. A standard that can be
  rewritten in August is not evidence of what somebody was told in February.
  `recorded_on` is stored rather than inferred, so one that turned up the week of
  the decision says so.
- **`ProbationDecision` is append-only.** An extension is a decision in its own
  right and is followed by another, so a probation carries several in order.
  `outcome`, `decided_on`, `decided_by` and `extended_to` are immutable.
- **`Probation.ends_on` is the live date; `Employment.probation_end_date` keeps what
  was originally agreed.** An extension moves the first and never the second, so it
  adds to the history rather than rewriting it. The help text on
  `Employment.probation_end_date` changed to say so — it previously said probation
  could not be extended, which is wrong where a contract provides for one.
- `letter` is a nullable `OneToOneField` to `Document`. Nullable on purpose: the
  decision has to be recordable on the day it is made or the deadline that matters
  gets missed while somebody looks for a scanner, and a decision with no letter
  filed stays visible as one.
- Migrations `lifecycle/0004_alter_checklist_event_alter_tasktemplate_event_and_more.py`
  (three new tables plus the new event value) and
  `people/0006_alter_employment_probation_end_date.py` (help text only, no data
  change).
- Backwards compatible: yes. Every employment recorded before this step keeps its
  `probation_end_date` and keeps alerting on it; the alert engine falls back to that
  date where no `Probation` row exists.


## POS-5.4 — Offboarding

- Adds `accounts.AccessRevocation` and `lifecycle.ExitInterview`, and two values to
  `ItemAction` (`REVOKE_ACCESS`, `EXIT_INTERVIEW`).
- **Revoking is not deleting and not deactivating.** `revoke_access` removes the role
  group and any directly granted `accounts.access_application`; `User.is_active` is
  untouched. Deleting the account would take every audit row anchored to its id with
  it, and `is_active = False` would make an account that cannot authenticate
  indistinguishable later from one that never existed.
- `AccessRevocation.role_held` records what they had, because revoking removes the
  role group and the role is the only thing that says what they were. Somebody
  rehired in March needs it back. Append-only and undeletable, like the access log
  it sits beside.
- `ExitInterview` is a `OneToOneField` on `Employment` with a `declined` flag rather
  than a nullable record. An employment with nothing against it cannot say whether
  the person declined or nobody asked, and only one of those is anybody's fault.
  Immutable and undeletable.
- **No model records "offboarding".** A leaving checklist is a `Checklist` whose event
  is `LEAVING`, the same shape joining takes.
- `progress()` now returns `is_closed` and `everything_done` where it returned
  `is_complete`. A checklist closes when nothing *blocking* is outstanding, which is
  deliberate, but calling that "finished" on a leaving checklist with the laptop
  still out is how a checklist reads as assurance. Two states, two words.
- Migrations `accounts/0007_accessrevocation.py`,
  `lifecycle/0005_alter_checklistitem_action_and_more.py` (the two new action values)
  and `lifecycle/0006_exitinterview.py`. Nothing existing is rewritten.
- Backwards compatible: yes.


## POS-5.5 — Assets

- Adds the `assets` app: `Asset` and `AssetIssue`, plus a `RETURN_ASSETS` value on
  `ItemAction` so a leaving checklist can block on equipment still out.
- **Its own app, not part of `lifecycle`.** The register is a first-class thing with
  its own pages and permissions; the dependency runs `lifecycle` → `assets`, which
  keeps `assets` a leaf over `people` and `core`.
- **Condition is never a column somebody edits.** `Asset.condition_when_registered`
  is immutable, and every later reading lives on an `AssetIssue` as
  `condition_at_issue` / `condition_at_return`. `last_known_condition()` derives from
  the most recent return. A mutable condition field cannot say when it was last true.
- **One holder at a time, enforced by the database.** A partial `UniqueConstraint` on
  `asset` where `returned_on IS NULL`, not the service alone: a race between two HR
  screens must not be the thing that decides who has the laptop.
- `AssetQuerySet.issued()` uses `Exists` rather than
  `filter(issues__returned_on__isnull=True)`. The second turns the join into a LEFT
  OUTER JOIN and matches every asset that was *never* issued as well, so a register
  of two laptops with one out would report both as out.
- **Nothing is deleted.** `written_off_on` + `write_off_reason` mark it, and
  `can_be_deleted()` is `False` on both models. A laptop that was stolen is not an
  absence in the register.
- `cross_entity_reason` records - rather than prevents - issuing an asset to somebody
  who does not work for the owning entity. The register is built around people split
  across entities, so refusing outright would be wrong half the time and worked
  around by registering the laptop to the wrong company. The criterion is that it
  does not happen *silently*.
- The entity question is asked **as at the issue date**, not as at today. Asked of
  today, every asset a leaver still holds would look as though it was issued across a
  boundary, putting a spurious explanation on the record of exactly the people the
  register exists to chase.
- Migrations `assets/0001_initial.py` and
  `lifecycle/0007_alter_checklistitem_action_and_more.py` (the new action value).
- No admin for assets, deliberately: issuing and returning carry rules the admin
  would walk straight past, and the register's value is entirely in those being true.
- Backwards compatible: yes.


## POS-6.1 — Policies and their versions

- Adds the `compliance` app with `Policy` and `PolicyVersion`. The rest of Stage 6 —
  acknowledgements, the statutory register, retention, breaches — lands in the same app.
- **Two models rather than one.** The question asked in a dispute is what the policy
  said in March, not what it says now. One model with an editable file answers only
  the second, and answers it in a way that looks authoritative.
- `PolicyVersion` extends `EffectiveDatedModel`, so "what was in force on this date"
  is `as_of()` and the current version is a query rather than a flag. A boolean gets
  out of step the first time somebody publishes a version dated last month, which is
  the one situation the model exists for.
- **The version label is `label`, not `version`.** `ProjectBaseModel` already has a
  `version` field — the optimistic-locking counter — and a `CharField` of that name
  silently shadows it, which breaks concurrent-write protection on the model and
  stores the wrong value. Caught by a test that expected "2.0" and got "1".
- **A policy file is deliberately not a `Document`.** Every row in the vault is filed
  against a person and takes its visibility from that person; a policy has no person
  to follow, and making `Document.person` nullable to accommodate one would put a hole
  in the middle of the rule that keeps personal files private. `PolicyVersion` carries
  its own file, checksum and content type, and reuses the vault's validator and
  checksum function rather than its model.
- `immutable_fields` covers policy, label, effective_from and checksum; neither model
  can be deleted. Somebody was disciplined under it, and that does not stop being true.
- A unique constraint on (policy, label), with the service refusing first so a repeat
  is a sentence rather than a 500.
- Migration `compliance/0001_initial.py` — two new tables, nothing existing touched.
- No admin, deliberately: publishing closes the version it replaces in one
  transaction, and an admin that can create a `PolicyVersion` without doing that
  produces the one state the model exists to prevent.
- Backwards compatible: yes.


## POS-6.2 — Acknowledgements

- Adds `Acknowledgement`, and `Policy.applies_to` — an `ArrayField` of contract types,
  the same shape `DocumentType.applies_to` already takes. Empty means everybody.
- **An acknowledgement points at a `PolicyVersion`, never at a `Policy`.** Somebody who
  agreed to the March wording has not agreed to September's, and a record that cannot
  tell those apart is worth nothing in the hearing it exists for. "A new version makes
  previous acknowledgements outstanding again" then falls out of asking about the
  version in force rather than being a rule anybody has to remember.
- **`source` separates somebody's own act from a note that they made it elsewhere.**
  `SELF` needs nothing; `ON_BEHALF` cannot be created without naming who entered it and
  what the record rests on, enforced in the service and again in `clean()`. A paper copy
  signed at an induction is real and refusing to record it would only mean the evidence
  lives in a drawer — but it is not the same fact, so it is not stored as one.
- A new permission, `compliance.record_acknowledgement_for_others`, distinct from
  `add_acknowledgement`. Writing down that a colleague agreed to something is a
  different act from agreeing yourself and needs a different grant. HR alone holds it.
- Unique on (person, policy_version), so a double-click is not two records of one act.
  The service refuses first; the constraint is the backstop.
- `immutable_fields` covers person, version, timestamp, source and recorder;
  `can_be_deleted()` is `False`. Somebody who acknowledged and later disputes it is
  precisely when the row matters.
- Migration `compliance/0002_policy_applies_to_acknowledgement.py` — one added column
  with a default, one new table. Nothing existing is rewritten.
- Backwards compatible: yes.


## POS-6.3 — The statutory obligation register

- Adds `StatutoryObligation` and `ObligationInstance`, and one value to
  `documents.ExpiryKind` (`STATUTORY_FILING`).
- **Three of everything.** Every instance belongs to exactly one legal employer, and
  is unique on (obligation, entity, period_start). CISD, GX and Switch each file
  separately, so a register keyed at group level would report "done" the moment one of
  them had filed.
- `owner` is nullable and empty on every row. Who files each of these, per entity, is
  a fact about the Group nobody has stated, and a name invented here would be read as
  an answer. The page says "nobody recorded" rather than leaving the column blank.
- The six obligations are seeded in `0004_seed_statutory_obligations.py`. These are
  **facts of Nigerian law**, not Group policy, which is the whole reason they can be
  written down at all — a probation length could not be. Seeded rather than hard-coded
  because obligations change: the 2023 Data Protection Act added the last one.
- The receipt is a file on the instance, not a `Document`. Same reason as a policy
  version: every vault row is filed against a person and takes its visibility from
  that person, and a filing belongs to a company. **Three models now carry the same
  five file fields** — `Document`, `PolicyVersion` and now this. That is the point at
  which it should be extracted into an abstract; left for its own PR rather than
  reshaping the vault inside a feature branch.
- **`Deadline.person` became `Deadline.about`, a display string.** A statutory filing
  is about a company rather than a person, and an engine that knows which is which is
  one that changes every time a new kind arrives. It needs a name for a subject line
  and nothing else. Three existing sources, the email template, the upcoming page and
  the command updated; no model change and no migration.
- `immutable_fields` covers obligation, entity and the period; neither model can be
  deleted. A corrected filing supersedes rather than overwrites.
- Migrations `compliance/0003_statutoryobligation_obligationinstance_and_more.py`,
  `compliance/0004_seed_statutory_obligations.py` and
  `documents/0004_alter_expiryalert_kind.py` (the new `ExpiryKind` value; a label
  change, no data change). Nothing existing is rewritten.
- Backwards compatible: yes.


## POS-6.4 — The retention schedule and lawful basis

- Adds `RetentionRule`: one row per kind of personal data the Group holds, carrying
  both the retention period and the lawful basis it is processed under. Two things on
  one row deliberately — the Act wants a record of processing activities and a
  retention schedule, and they are the same list looked at twice. Keeping them apart
  would mean two lists that drift.
- **Every judgement field starts empty and there is no default.** Six years and seven
  years are both ordinary for employment records, and a file destroyed a year early is
  evidence the Group no longer has in a dispute it did not know was coming. The
  migration seeds thirteen rows, all blank: it creates the list of questions, not the
  answers.
- `clean()` refuses a number of years with no starting point. Seven years after issue
  and seven after somebody leaves are different dates, sometimes by decades.
- **`retention.RECORD_TYPE_OF` maps models to record types, and a test walks every
  model with a link to a person or an account and fails when one is not on it.** When
  Stage 7 adds `Case` and `CaseEvent`, that test fails until somebody has said what
  kind of record they are. A record type nobody mapped is personal data nobody is
  counting. `django.contrib.admin.LogEntry` is mapped rather than excluded — it
  records which of our people did what, and the Act does not care whose library made
  the table.
- Audit columns are excluded from that scan. `created_user` is on every row in the
  system and says who typed it, not whose data it is; counting it would make the
  schedule a list of every table in the codebase.
- **Nothing in this step deletes or anonymises anything**, and several tests exist only
  to prove it. The projection answers "who would fall out of retention on this date"
  for dates years away, so a period can be seen before it is acted on. Erasure is 6.5
  and waits on ADR-0013.
- The projection measures from somebody's **last** leaving date. A rehire whose first
  stint ended in 2019 has not left, and counting them would be the worst error this
  module could make.
- Migrations `compliance/0005_retentionrule.py` and `0006_seed_retention_rules.py`.
  Nothing existing is touched.
- Backwards compatible: yes.


## POS-6.6 — Data subject access

- Adds `SubjectAccessRequest`, one `RecordType` value (`SUBJECT_ACCESS`) with its
  retention row, and one `ExpiryKind` (`SUBJECT_ACCESS`).
- **The request is itself personal data**, so it is on the retention schedule and
  appears in the export it produces. Somebody asking what is held about them is
  entitled to know that they asked and when the Group answered.
- `due_on` is stored rather than worked out on the fly, so a change to the law later
  does not silently re-date every request already made. Thirty days run from the day
  they asked, not the day somebody entered it.
- **`subject_access.EXPORTS` has one entry per model on the retention schedule, and
  `export_for` raises `ExportIncomplete` rather than returning something partial.**
  That is a run-time refusal, not only a test: the screen somebody is about to send
  from is where it has to fail. The chain is deliberate — add a model, Step 6.4's test
  fails until it is on the schedule; put it on the schedule, this fails until somebody
  has said how it appears in an export.
- Each entry separates **subject** links (the row is about them) from **actor** links
  (they did something to somebody else's record). Actor rows are counted, never
  listed. The access log is split by the same rule: who read your file is yours and
  names the reader; whose files you read is a count.
- Row fields are enumerated from the model rather than listed by hand, so a field
  added later is in the export without anybody remembering. Audit columns are
  excluded, as are `User.password` and `Document.file`.
- Migrations `compliance/0007_alter_retentionrule_record_type_subjectaccessrequest.py`,
  `compliance/0008_seed_subject_access_retention.py` and
  `documents/0005_alter_expiryalert_kind.py` (label only, no data change).
- Backwards compatible: yes.


## POS-6.7 — The breach register

- Adds `Breach` and `BreachNote`, one `RecordType` value (`BREACH`) with its retention
  row, and an export entry for each. Completes Stage 6 apart from 6.5, which is blocked
  on ADR-0013.
- **The seventy-two hours run from discovery, not from occurrence**, and `notify_by` is
  stored rather than computed. Nobody knows when a breach happened until they have
  looked, and a clock starting at a time worked out afterwards has often already run
  out. Storing it means a change to the law later cannot silently re-date every breach
  already recorded.
- **Nobody affected is named.** `people_affected` is a count and may be empty while it
  is unknown. A register listing the individuals whose data leaked is itself a
  concentration of exactly that data. The only `Person` link on `Breach` is
  `closed_by`, and there is a test asserting that.
- `BreachNote` exists because the two requirements pull against each other: entries
  are append-only, and the facts of a breach arrive over days. Editing the description
  as they do would rewrite the history of the investigation, which is what a regulator
  is reading it for — so the description stays and the trail is added to. Notes are
  fully immutable and undeletable.
- Closing requires `action_taken`, enforced in the service and again in `clean()`, and
  requires the regulator question to be settled first — told, or a reason written down
  for not telling them. Closing with that unanswered would file away the one decision
  the Act is most interested in.
- These models reached the export through the chain 6.4 and 6.6 built: adding them
  broke `check_complete()` until they were declared. Both are actor-only — closing a
  breach is something somebody did, not a record about them.
- Migrations `compliance/0009_alter_retentionrule_record_type_breach_breachnote_and_more.py`
  and `compliance/0010_seed_breach_retention.py`.
- Backwards compatible: yes.

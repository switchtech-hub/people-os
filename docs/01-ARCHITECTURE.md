# 01 — Architecture

This is the specification. Where the prototype, the HR report or the gap analysis in
`docs/reference/` disagree with this document, **this document wins**.

---

## 1. Stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.12 | Pinned. Do not use 3.13+ features |
| Framework | Django 5.2 LTS | Supported to April 2028 |
| Database | PostgreSQL 16 | Local via docker-compose |
| Templates | Django templates, server-rendered | No SPA. See ADR-0004 |
| CSS/JS | Bootstrap 5.3 + vanilla JS, vendored locally | No CDN. Strict CSP |
| Async | Celery + Redis, from Stage 5 only | Not before it is needed |
| Hosting | Railway (staging + production) | GitHub Actions for CI |

Project package is `peopleos`. Layout follows `DEVELOPMENT_GUIDELINES.md` §2 exactly:
`peopleos/{apps,api,lib,templates,static,settings,tests}`.

---

## 2. The three-layer person model

This is the most important decision in the system and the one the prototype got wrong.
The prototype held three arrays of staff, one per entity, so a person working across
two entities existed as two unlinked copies.

We separate three things that are genuinely different:

```
Person          One row per human being, for life. Survives every change of job,
                entity and contract.
                  → legal name, preferred name, date of birth, gender

                The sensitive parts hang off it as separate models rather than
                extra columns, so "a team lead may see the person but not their
                pay" is one absent row in the permission table instead of
                field-level logic in every template:

                  StatutoryIdentity  NIN, TIN, state of residence,
                                     PFA + RSA PIN, NHF number
                  BankAccount        bank, account name, account number
                  ContactDetail      personal email, phone, address
                  NextOfKin          several per person

                BankAccount is split from StatutoryIdentity because different
                people need each: Finance must see an account number to run
                payroll, and is deliberately excluded from personal files.

Employment      The legal relationship with an employer. A Person may have several
                over a lifetime (rehire, conversion from intern to staff, transfer
                between registered employers).
                  → employer (Entity where is_legal_employer=True),
                    contract type, start date, end date, probation end,
                    notice period, current salary (effective-dated)

Assignment      Where the work actually goes. A Person may have several at once.
                  → entity, department, cost centre, reporting line,
                    allocation percentage, effective from / to
```

**Worked example.** A designer splits time between GX Media House and Switch:

- one `Person`
- one `Employment`, with whichever entity legally employs them
- two `Assignment` rows — 60% GX, 40% Switch — each with its own reporting line

The prototype's "split-service" flag becomes two rows with percentages that Finance can
post against. The unresolved allocation warning disappears because the model can express
the answer.

### Rules

- Nothing outside `apps.people` may create an `Employment` or `Assignment` directly.
  Use the service functions in `apps/people/services.py`.
- A `Person` is never deleted. An `Employment` is ended, not removed.
- Percentages across a Person's concurrent Assignments must sum to 100. Enforced by a
  model-level validator and a database constraint check in the service layer.

---

## 3. Effective dating

Anything that changes over time is a dated row, never an overwritten field. Salary,
cadre, role, entity, reporting line and contract terms are all evidence in a promotion
case, a donor audit or a tribunal.

Provide one abstract base in `peopleos/lib/models/effective.py`:

```python
class EffectiveDatedModel(ProjectBaseModel):
    effective_from = models.DateField(verbose_name=_("effective from"))
    effective_to = models.DateField(null=True, blank=True, verbose_name=_("effective to"))
    superseded_by = models.ForeignKey("self", null=True, blank=True,
                                      on_delete=models.PROTECT, related_name="supersedes")

    class Meta:
        abstract = True

    objects = EffectiveDatedManager()   # .current()  and  .as_of(date)
```

`effective_to = NULL` means "current". Closing a period and opening the next one is a
single transaction in the service layer — never two separate saves.

**Test every effective-dated model with an as-of query.** "What was this person's cadre
on 1 March?" must return one row, not two and not zero.

---

## 4. Entities, and the open employer question

`Entity` carries the flag that lets one codebase serve either answer to the
outstanding structural question:

```python
class Entity(ProjectBaseModel):
    name              = ...        # "CISD", "GX Media House", "Switch", "Greenswitch Group"
    code              = ...        # "CISD", "GX", "SW", "GRP"
    is_legal_employer = models.BooleanField(default=False)
    # populated only where is_legal_employer is True:
    employer_tin      = ...
    paye_state        = ...        # the state IRS this employer files with
    pension_employer_code = ...
```

**Settled 2 September 2026: three legal employers.** CISD, GX Media House and Switch are
separately registered with CAC and, since the 2026 tax year, separately registered with
FCT-IRS. Seed `is_legal_employer=True` on those three. **Greenswitch Group is `False`** —
it is a grouping, not an employer.

`Employment.employer` points only at entities where `is_legal_employer=True`.
`Assignment.entity` points at any entity, the Group included. No application code
branches on how many employers there are.

The `Greenswitch Group` entity still exists and still matters: group-level objectives
and group-wide assignments belong to it. But because it is not an employer, **the
Executive Director's `Employment` sits with whichever of the three actually employs him,
and his `Assignment` is to the Group.** That separation is the whole point of splitting
Employment from Assignment — the prototype could only model him as a row inside CISD,
which was an artefact of the allocation rule rather than a fact.

### Two allocations of staff to entities now exist, and they may disagree

- The allocation workbook assigns people by **department** — "all Communications roles
  map to GX". An operating rule. It drives `Assignment`.
- Finance has assigned people by **legal employer**, for PAYE. An employment fact. It
  drives `Employment.employer`.

Where the two disagree, neither is wrong; that is precisely the case the three-layer
model exists to express. But each disagreement is something a person should have decided
deliberately, so the Stage 2.5 import reconciles both lists and reports every mismatch
rather than silently preferring one.

The prototype also notes a *"future split between Switch Advisory and Switch Technologies
pending FJ decision"*, so the entity map is still not final — a second reason assignments
are dated rows rather than array membership.

### Entity scoping is a security control

Every queryset that returns person-linked data is filtered by the entities the
requesting user is assigned to. `EntityScopedMixin` in `peopleos/lib/views.py` does
this, and **`get_object()` is filtered too** — not just `get_queryset()`. Fetching by
primary key across an entity boundary is the most likely security bug in this system,
and there is a test for it in every app.

---

## 5. Roles and access

Five roles, implemented as Django groups seeded by `apps/accounts/roles.py`, following
the two-tier model in `DEVELOPMENT_GUIDELINES.md` §19. Adding a sixth role must be
configuration, not a code change.

| Role | Scope | Summary |
|---|---|---|
| `EMPLOYEE` | Self only | Own profile, leave, payslips, documents, acknowledgements |
| `TEAM_LEAD` | Own assigned team | Approve leave, run check-ins, see team basic profile. No salary |
| `HR` | All entities | Full access to people, lifecycle, compliance, cases |
| `FINANCE` | All entities | Pay, deductions, payroll runs, audit export. **No personal files, no cases** |
| `EXECUTIVE_DIRECTOR` | All entities | Group-wide read. Cases and salary visible. No routine edit rights |

Two deliberate constraints:

- **Team leads never see salary-sensitive data.** Confirmed by HR.
- **The Executive Director has a role of their own** rather than borrowing an HR login.
  The ED is the final authority on a disciplinary appeal and must not appear in the
  audit log as "HR" when reading the file they will later rule on.

An `AUDITOR` read-only role is anticipated but not built. When it is needed it uses the
existing read-only middleware from `DEVELOPMENT_GUIDELINES.md` §19.

The full role × module matrix is in `docs/reference/hr-requirements-report.pdf` §3.2,
extended with Finance and Executive Director. It is implemented as a **data table** in
`apps/accounts/roles.py` and there is a test that walks every cell.

---

## 6. Audit log

Two distinct things, and they are often confused:

1. **Change audit** — who changed what field, when. Comes free from
   `ProjectBaseModel` / `SecurityBaseModel`.
2. **Access audit** — who *read* a sensitive record, when. Does not come free. We build
   it in `apps/accounts/models.py::AccessLog`, written by `SensitiveReadLogMixin` on
   the views that touch salary, disciplinary cases and full personal records.

When an employee asks who has looked at their file, we need an answer. That is the
whole reason for the second one.

---

## 7. App map

One app, one domain. Do not merge them to save effort.

| App | Owns | Stage |
|---|---|---|
| `lib/` (not an app) | Base models, mixins, managers, logging, view mixins | 0 |
| `apps/core` | Entity, Department, Location, PublicHoliday, reference data | 1 |
| `apps/accounts` | User, roles, entity membership, AccessLog | 1 |
| `apps/people` | Person, Employment, Assignment, NextOfKin, StatutoryIdentity | 2 |
| `apps/documents` | Document, DocumentType, expiry alerts, the vault | 3 |
| `apps/leave` | LeaveType, Entitlement, LeaveRequest, Balance, accrual engine | 4 |
| `apps/lifecycle` | Onboarding/offboarding templates and tasks, probation, assets | 5 |
| `apps/compliance` | Policy, PolicyVersion, Acknowledgement, ObligationRegister | 6 |
| `apps/cases` | Case, CaseEvent, Panel, Appeal — the NICN record | 7 |
| `apps/cadre` | CadreLevel C1–C8, SalaryBand, CadreAssignment, PromotionCase | 8 |
| `apps/performance` | Goal, CheckIn, ReviewCycle, Review | 8 |
| `apps/pay` | SalaryStructure, Deduction, Benefit, PayrollRun, Payslip, provider port | 9 |
| `apps/recruitment` | Requisition, Vacancy, Candidate, Offer | 10 |
| `apps/insight` | Reports and dashboards. Read-only, ideally no models | 11 |

---

## 8. The payroll port

Payroll is the one area where the business decision is genuinely open, so the
architecture refuses to depend on it. See ADR-0003.

```
apps/pay/providers/base.py       PayrollProvider  — the interface
apps/pay/providers/schedule.py   ScheduleExportProvider  — produces the payment
                                 schedule and statutory returns for a third party.
                                 Built in Stage 9. Enough to run payroll.
apps/pay/providers/internal.py   InternalProvider — computes PAYE, pension, NHF
                                 in-platform. Built ONLY if that decision is taken.
apps/pay/providers/{vendor}.py   An adapter for a Nigerian provider API,
                                 if that decision is taken instead.
```

Everything above the port — salary structures, deductions, benefits, payroll run
approval, payslip rendering, the audit export — is provider-agnostic and gets built
regardless. Nothing outside `apps/pay/providers/` imports a provider directly; they are
resolved through `get_payroll_provider()` from settings.

**Never hard-code a tax rate anywhere outside a provider.** Rates are configuration
with effective dates, because they change — the bands changed on 1 January 2026.

---

## 9. Conventions specific to this project

- **URL names** are `app.ViewClassName`, per house standard. Example:
  `people.PersonDetailView`.
- **Service layer.** Any operation that touches more than one model, or that must be
  atomic, lives in `apps/{app}/services.py` and is wrapped in `transaction.atomic()`.
  Views call services. Services call models.
- **Money** is `DecimalField(max_digits=14, decimal_places=2)`. Never float. Currency is
  NGN throughout; there is no multi-currency requirement and we will not invent one.
- **Dates.** Everything HR is date-based, not datetime-based, except audit timestamps.
  Timezone is `Africa/Lagos`. `USE_TZ = True`.
- **Reference data is seeded by migration**, not by fixture loaded by hand — entities,
  cadre levels, roles, leave types and public holidays.
- **No feature flags.** The roadmap is the sequence. Unfinished work stays on its branch.

---

## 10. Architecture decision records

Significant decisions are recorded in `docs/adr/`. Add one whenever you make a choice a
future reader would otherwise have to reverse-engineer.

| ADR | Decision |
|---|---|
| [0001](adr/0001-record-architecture-decisions.md) | We record architecture decisions |
| [0002](adr/0002-person-employment-assignment.md) | Person / Employment / Assignment, and the entity flag |
| [0003](adr/0003-payroll-provider-port.md) | Payroll behind a provider interface |
| [0004](adr/0004-server-rendered-not-spa.md) | Server-rendered Django, not a SPA |
| [0005](adr/0005-internal-tool-visual-system.md) | Internal tool UI, not the Cinematic design system |
| [0006](adr/0006-uuid-primary-keys.md) | UUID primary keys on business models |
| [0007](adr/0007-anonymous-disclosure-channel.md) | Anonymous disclosure, separate from grievance — *proposed* |

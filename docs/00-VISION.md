# 00 — Vision

## What we are building

An internal HR platform for the Greenswitch Group — one system of record for every
person who works for CISD, GX Media House or Switch, and the operations that sit on
top of that record: leave, onboarding, compliance, discipline, cadre, performance,
pay and hiring.

It replaces a spreadsheet, a Google Drive folder, and a great deal of WhatsApp.

**Scale:** 26 people today, designed to hold 150 without redesign. This is a small
system that must be correct, not a large system that must be fast.

## Why we are building rather than buying

We looked. For ordinary HR administration, buying wins on cost — SeamlessHR, PaidHR
or Bento would cover most of `docs/reference/hr-requirements-report.pdf` for a few
million naira a year. We are building for three reasons that no per-seat product
serves:

1. **Multi-entity operation.** People work across CISD, GX and Switch. Reporting lines
   cross entity boundaries. Costs need to land in the right place. Off-the-shelf HR
   products model one employer.
2. **The C1–C8 cadre framework.** Our own grading ladder, with decision rights and
   promotion evidence defined per rung. It is Group IP and it is better specified than
   the generic job-level ladders the market ships.
3. **A defensible record.** The National Industrial Court expects a written query, a
   panel, contemporaneous notes and a documented decision. Today that record lives in
   chat. That is not a feature request — it is exposure.

## What "properly built" means here

In priority order. When two of these conflict, the earlier one wins.

1. **Correct.** An HR system that is wrong about someone's leave balance, salary or
   disciplinary record is worse than no system. Correctness beats everything.
2. **Safe.** This is the most sensitive data the Group holds. Every view is
   permission-checked and entity-scoped, every sensitive read is logged, and nothing
   personal is ever written to a log file.
3. **Auditable.** Every change to a person's record is attributable and dated. Nothing
   is overwritten; things are superseded.
4. **Simple to operate.** One HR administrator runs this for the whole Group. If a
   change of policy requires a developer, we designed it wrong. Leave types, holidays,
   approval chains and cadre bands are configuration, not code.
5. **Fast enough.** Every page under 300ms with realistic data, and no page whose query
   count grows with the number of rows on it.

## What we are deliberately not building

Saying no is part of the design. These are out of scope, and each is a decision, not
an oversight:

| Not building | Because | Instead |
|---|---|---|
| A skills matrix | Five self-declared skills across an entity is high maintenance and low decision value at 26 people | Capability evidence attaches to the cadre file |
| A learning management system | We do not deliver courses | Track completions and certificates against cadre evidence; link out to the CPSD library |
| An engagement survey engine | Anonymity is impossible at n=6 and no software fixes that | A form tool, plus a written action-planning ritual |
| Attendance clock-in | A hybrid, knowledge-work team does not need a time clock | Leave |
| Our own tax engine | PAYE bands changed on 1 January 2026 and will change again | A payroll provider behind our own interface — see ADR-0003 |
| An expenses system | Finance already has one | Out of scope entirely |

## The entity structure — settled

**CISD, GX Media House and Switch are three separately CAC-registered legal employers.**
Confirmed by the Executive Director, 2 September 2026. Finance has registered all three
with FCT-IRS, and from the 2026 tax year PAYE is remitted under the entity that actually
employs each person. Up to and including 2025 everything was remitted under CISD.

What follows from that:

- Three `Entity` rows carry `is_legal_employer=True`. **Greenswitch Group does not** —
  it is a grouping, not an employer. The Group entity still exists, and group-level
  objectives and assignments belong to it.
- Every `Employment` points at one of the three real employers.
- Three sets of statutory obligations: three PAYE registrations, three pension employer
  codes, three NHF, NSITF and ITF streams. The obligation register in Stage 6 is
  per-entity, not group-wide.
- Where someone is employed by one entity but assigned to another, the cost needs an
  intercompany recharge. That is a finance policy, not a platform feature, but the
  `Assignment` percentages are what it will be calculated from.

See ADR-0002.

## The one question still open

**Does payroll compute in-platform, or integrate a Nigerian provider?** Payroll sits
behind a provider interface, so the decision changes which adapter we write, not the
shape of anything above it. See ADR-0003.

If you find yourself blocked by it, you have gone outside the architecture. Stop and
raise it.

## Who uses it

| Role | Who, today | What they mainly do |
|---|---|---|
| HR Administrator | Phibi | Everything. Owns the record, the calendar, the files |
| Team Lead | 5 people | Approve leave, run check-ins, see their own team |
| Employee | Everyone | Own profile, own leave, own payslips, own documents |
| Finance | TBC | Payroll, deductions, the audit export. No personal files |
| Executive Director | Folahan | Group-wide visibility across all three entities |

## How we will know it worked

- HR stops maintaining the allocation workbook. There is one register.
- A leave request is submitted, approved and reflected in a balance without a message.
- We can produce, in under a minute, the complete dated file for one employee.
- A disciplinary process leaves a record we would be content to hand to a lawyer.
- Phibi can add a leave type or change a holiday without calling a developer.

# People OS — Human Testing Manual

This manual walks a tester through every feature of People OS with step-by-step instructions, expected results, and demo data. It covers the system as built on `main` as of December 2026.

---

## Table of Contents

1. [Setup](#1-setup)
2. [Accounts & Authentication](#2-accounts--authentication)
3. [People Register](#3-people-register)
4. [Employment & Salary](#4-employment--salary)
5. [Self-Service (Profile Changes)](#5-self-service-profile-changes)
6. [Org Chart & Data Quality](#6-org-chart--data-quality)
7. [Leave Management](#7-leave-management)
8. [Documents](#8-documents)
9. [Lifecycle (Onboarding, Offboarding, Probation)](#9-lifecycle-onboarding-offboarding-probation)
10. [Compliance (Policies, Breaches, SARs, Retention)](#10-compliance-policies-breaches-sars-retention)
11. [Assets](#11-assets)
12. [Payroll](#12-payroll)
13. [Access Log & Audit](#13-access-log--audit)
14. [Role-Based Access Matrix](#14-role-based-access-matrix)

---

## 1. Setup

### 1.1 Prerequisites

- Python 3.12+
- PostgreSQL 16 (via Docker)
- The project virtualenv (`.venv`)

### 1.2 Start the database

```bash
docker compose up -d
```

This starts PostgreSQL 16 on port 5433.

### 1.3 Seed the demo data

```bash
ALLOW_DEMO_SEED=1 .venv/bin/python manage.py seed_demo --password testing123
```

This creates 16 people, 8 user accounts, 2 assets, document types, checklist templates, and a pending profile change request.

> **Important**: Leave types are NOT seeded automatically. You must create them in the Django admin before testing leave features (see Section 7.1).

### 1.4 Start the dev server

```bash
.venv/bin/python manage.py runserver 8000
```

Open http://localhost:8000 in your browser.

### 1.5 Demo Accounts

All accounts share the password you set with `--password` (e.g. `testing123`).

| Email | Role | Person | What they see |
|---|---|---|---|
| `employee@demo.test` | Employee | Amara Eze | Own record, leave, tasks, payslips |
| `reports.to.lead@demo.test` | Employee | Ngozi Achebe | Same as above, reports to Tunde |
| `lead@demo.test` | Team Lead | Tunde Falana | Own record + 6 direct reports |
| `hr@demo.test` | HR | Halima Bello | Full access to all HR functions |
| `finance@demo.test` | Finance | Chidi Nwachukwu | Own record + payroll views |
| `director@demo.test` | Executive Director | Adaeze Okonkwo | Read-only oversight of everything |
| `norole@demo.test` | No role | No person record | Cannot access any page (403) |
| `admin@demo.test` | Superuser | — | Django admin at /admin/ |

### 1.6 Demo People (no login)

These people exist in the register but do not have user accounts:

| Name | Entity | Department | Reports to | Notes |
|---|---|---|---|---|
| Femi Balogun | CISD | Technology | Tunde Falana | Dev team |
| Zainab Sule | CISD | Technology | Tunde Falana | Dev team |
| Emeka Obi | CISD | Technology | Tunde Falana | Dev team |
| Ruth Danjuma | CISD | Technology | Tunde Falana | Dev team |
| Segun Ayodele | CISD | Technology | Tunde Falana | Dev team |
| Bisi Adewale | GX Media House | Communications | Adaeze Okonkwo | GX team lead |
| Kelechi Umeh | GX Media House | Communications | Bisi Adewale | GX staff |
| Fatima Yusuf | Switch | Research & Data | Adaeze Okonkwo | Cross-entity report |
| Ifeoma Nwosu | CISD (60%) + Switch (40%) | Operations | — | Shared assignment |
| Yakubu Musa | Switch | Programs | — | Employed but NOT assigned |

### 1.7 Entities

| Code | Name | Type |
|---|---|---|
| GRP | Greenswitch Group | Grouping (not an employer) |
| CISD | CISD | Legal employer |
| GX | GX Media House | Legal employer |
| SW | Switch | Legal employer |

---

## 2. Accounts & Authentication

### Test 2.1 — Sign in (happy path)

1. Go to http://localhost:8000/accounts/login/
2. Enter `hr@demo.test` / `testing123`
3. **Expected**: Redirected to the dashboard. Sidebar shows full HR navigation.

### Test 2.2 — Sign in as employee

1. Sign out, then sign in as `employee@demo.test`
2. **Expected**: Dashboard loads. Sidebar shows only: My record, My leave, My balance, Who is away, My tasks, My payslips, My policies.

### Test 2.3 — Wrong password

1. Enter `hr@demo.test` with the wrong password
2. **Expected**: "Please enter a correct email address and password" error. Page stays on login.

### Test 2.4 — Account lockout

1. Enter `hr@demo.test` with the wrong password 5 times
2. **Expected**: After the 5th failure, redirected to `/accounts/locked-out/` with a message about trying again later (30-minute cooldown).
3. Wait or restart the server, then sign in with the correct password.
4. **Expected**: Lockout clears on success.

### Test 2.5 — No-role user

1. Sign in as `norole@demo.test`
2. Try to visit http://localhost:8000/people/
3. **Expected**: 403 Forbidden. This user has no role and no person record.

### Test 2.6 — Change password

1. Sign in as any user. Go to http://localhost:8000/accounts/password/change/
2. Enter the old password and a new one (twice).
3. **Expected**: "Password changed successfully" confirmation. Can sign in with the new password.

### Test 2.7 — Password reset

1. Go to http://localhost:8000/accounts/password/reset/
2. Enter `hr@demo.test`
3. **Expected**: "Password reset sent" page. (In development, the email is printed to the console.)
4. Copy the reset link from the console, open it, set a new password.
5. **Expected**: "Password reset complete" page with a link to sign in.

---

## 3. People Register

> Sign in as `hr@demo.test` for all tests in this section unless noted.

### Test 3.1 — List people

1. Go to http://localhost:8000/people/
2. **Expected**: All 16 people listed alphabetically. Each row shows name, entity, department, and status.

### Test 3.2 — View a person's record

1. Click on "Amara Eze" in the list.
2. **Expected**: Detail page with cards for: who they are, access, contact details, statutory identity, assignments, employment history, bank account, next of kin. Amara is on probation (badge visible).

### Test 3.3 — Add a new person

1. Go to http://localhost:8000/people/add/
2. Fill in: Legal name = "Test Person", Gender = "Female", tick "Active".
3. Submit.
4. **Expected**: Redirected to the people list. "Test Person" appears.

### Test 3.4 — Duplicate name warning

1. Go to http://localhost:8000/people/add/
2. Enter Legal name = "Amara Eze" (already exists), Gender = "Female", Active = on.
3. Submit.
4. **Expected**: Warning banner: "Somebody with this name is already on the register." The person is NOT created yet.
5. Submit again (the form re-renders with the warning and a hidden `_confirmed_name` field).
6. **Expected**: Now the second "Amara Eze" is created. Redirected to the list.

### Test 3.5 — Double-submit protection

1. Go to http://localhost:8000/people/add/
2. Fill in a unique name. Submit the form.
3. Use the browser back button and submit again with the same form token.
4. **Expected**: Redirected to the list without creating a duplicate. Only one person with that name exists.

### Test 3.6 — Edit a person

1. Go to Amara Eze's detail page and click "Edit".
2. Change the preferred name to "Amy".
3. Submit.
4. **Expected**: Back on the detail page, display name shows "Amy".

### Test 3.7 — Edit contact details

1. On a person's detail page, click "Edit" on the Contact card.
2. Enter a phone number and email.
3. Submit.
4. **Expected**: Contact card shows the new details.

### Test 3.8 — Edit bank account

1. On a person's detail page, click "Edit" on the Bank Account card.
2. Enter bank name, account number, sort code.
3. Submit.
4. **Expected**: Bank card shows the new details.

### Test 3.9 — Edit statutory identity

1. On a person's detail page, click "Edit" on the Statutory Identity card.
2. Enter an ID number and tax number.
3. Submit.
4. **Expected**: Statutory card shows the updated values.

### Test 3.10 — Add next of kin

1. On a person's detail page, find the Next of Kin section.
2. Click "Add next of kin".
3. Fill in name, relationship, phone.
4. Submit.
5. **Expected**: Next of kin appears on the detail page.

### Test 3.11 — My record (employee view)

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/people/me/
3. **Expected**: Shows Amara Eze's own record. Cannot edit other people.

### Test 3.12 — Employee sees only themselves in the people list

1. While signed in as `employee@demo.test`, go to http://localhost:8000/people/
2. **Expected**: "1 person on the register" — only their own record appears. They cannot see anyone else.

### Test 3.13 — Team lead sees direct reports

1. Sign in as `lead@demo.test`.
2. Go to http://localhost:8000/people/
3. **Expected**: Sees themselves (Tunde Falana) and their 6 direct reports. Does NOT see people in GX or Switch, or the director.

---

## 4. Employment & Salary

> Sign in as `hr@demo.test`.

### Test 4.1 — Start employment

1. If you created "Test Person" in 3.3, go to their detail page.
2. Click "Start employment".
3. Fill in: Entity = CISD, Start date = today, Contract type = Permanent, Job title = "Analyst".
4. Submit.
5. **Expected**: Employment card shows the new employment. Person now has an active employment.

### Test 4.2 — Change salary

1. On a person with an active employment, click "Change salary" (or the salary link).
2. Enter gross annual salary: 6000000.
3. Submit.
4. **Expected**: Employment card shows the new salary figure.

### Test 4.3 — End employment

1. On a person with an active employment, click "End employment".
2. Enter an end date and reason.
3. Submit.
4. **Expected**: Employment shows as ended with the date. The person can no longer be assigned.

### Test 4.4 — Set entity/department assignments

1. On a person's detail page, click "Edit" on the Assignments card.
2. Assign to entity = CISD, department = Technology.
3. Submit.
4. **Expected**: Assignment card shows CISD / Technology. Person appears under Technology on the org chart.

---

## 5. Self-Service (Profile Changes)

### Test 5.1 — Employee requests a change

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/people/me/
3. Click "Request a change" (or navigate to `/people/me/change/<section>/` for phone, address, etc.).
4. Enter a new phone number.
5. Submit.
6. **Expected**: "Change request submitted" message. The record is NOT updated yet.

### Test 5.2 — HR reviews change requests

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/people/change-requests/
3. **Expected**: The queue shows Amara Eze's pending change(s) (phone + address from seed data, plus any new ones).
4. Click on a request. Click "Approve".
5. **Expected**: The person's record is updated with the new value.

### Test 5.3 — HR rejects a change request

1. On a pending change request, click "Reject".
2. **Expected**: The request is marked rejected. The person's record is unchanged.

---

## 6. Org Chart & Data Quality

### Test 6.1 — Org chart

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/people/org-chart/
3. **Expected**: Visual org chart showing the reporting hierarchy:
   - Adaeze Okonkwo (Director) at the top
   - Halima Bello, Chidi Nwachukwu, Tunde Falana, Bisi Adewale, Fatima Yusuf reporting to her
   - Tunde's 6 dev reports underneath him
   - Kelechi Umeh under Bisi Adewale
   - Yakubu Musa should NOT appear (employed but not assigned)

### Test 6.2 — Data quality report

1. Go to http://localhost:8000/people/data-quality/
2. **Expected**: Shows reporting structure issues — orphans (people with no manager), people not assigned, etc. Yakubu Musa should appear as "not assigned."

---

## 7. Leave Management

### 7.1 — Create leave types (prerequisite)

Leave types are not seeded. Create them in the Django admin first:

1. Sign in as `admin@demo.test` at http://localhost:8000/admin/
2. Go to Leave > Leave types > Add.
3. Create these:

| Name | Paid | Accrues | Entitlement | Half-days | Certificate | Probation |
|---|---|---|---|---|---|---|
| Annual Leave | Yes | Yes | 20 days | Yes | No | No |
| Sick Leave | Yes | Yes | 10 days | No | After 2 days | Yes |
| Compassionate Leave | Yes | No | 5 days | No | No | Yes |

For Annual Leave: set Accrual method = "Monthly", Proration rounding = "Round up", tick "counts as statutory annual leave". Leave "Applies to" empty (applies to everyone).

For Sick Leave: set `requires_certificate` = True, `certificate_required_after_days` = 2.

### Test 7.2 — Request leave (employee)

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/leave/ask/
3. Select "Compassionate Leave" (allowed before probation ends), start date = tomorrow, end date = day after tomorrow.
4. Submit.
5. **Expected**: Request created with status "Submitted". Appears in "My leave" list.

> Note: Amara Eze is on probation. If you try "Annual Leave" (not allowed before probation ends), the form should not list it.

### Test 7.3 — Request leave with half-day

1. Sign in as `reports.to.lead@demo.test` (Ngozi, not on probation).
2. Go to http://localhost:8000/leave/ask/
3. Select "Annual Leave", start date = next Monday, end date = next Friday, tick "Half day start" = morning.
4. Submit.
5. **Expected**: Request created. The first day counts as half, so total is 4.5 days.

### Test 7.4 — End date before start date

1. Try to submit a leave request with end date before start date.
2. **Expected**: Form error: "The last day cannot be before the first."

### Test 7.5 — View my leave balance

1. Sign in as `reports.to.lead@demo.test`.
2. Go to http://localhost:8000/leave/balance/
3. **Expected**: Shows balance breakdown per leave type — entitlement, used, remaining.

### Test 7.6 — Approve leave (team lead)

1. Sign in as `lead@demo.test`.
2. Go to http://localhost:8000/leave/to-decide/
3. **Expected**: Ngozi's leave request appears (she reports to Tunde).
4. Click "Approve".
5. **Expected**: Status changes to "Approved". Days are deducted from the balance.

### Test 7.7 — Refuse leave (team lead)

1. Create another leave request as Ngozi, then sign in as `lead@demo.test`.
2. Go to the pending request, click "Refuse".
3. Enter a reason (required).
4. Submit.
5. **Expected**: Status changes to "Refused". A reason is recorded. Days are NOT deducted.

### Test 7.8 — Cancel leave

1. Sign in as the employee who made the request.
2. Go to "My leave", find an approved request.
3. Click "Cancel".
4. **Expected**: Status changes to "Cancelled". If the leave hadn't started, days are returned to the balance.

### Test 7.9 — Team balances (team lead)

1. Sign in as `lead@demo.test`.
2. Go to http://localhost:8000/leave/team/
3. **Expected**: Shows balances for all 6 direct reports.

### Test 7.10 — Who is away (calendar)

1. Go to http://localhost:8000/leave/calendar/
2. **Expected**: Calendar view showing approved leave. If you approved Ngozi's leave in 7.6, it appears here.

### Test 7.11 — HR sees all leave

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/leave/to-decide/
3. **Expected**: HR sees pending requests from ALL entities, not just their own.

### Test 7.12 — Delegation (HR only)

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/leave/delegations/
3. **Expected**: Empty list (no delegations yet).
4. Click "New delegation" or go to http://localhost:8000/leave/delegations/new/
5. Set Approver = Tunde Falana, Delegate = Halima Bello, Start = next Monday, End = next Friday, Reason = "On leave".
6. Submit.
7. **Expected**: Delegation appears in the list.

### Test 7.13 — Delegation validation

1. Try to create a delegation where the approver and delegate are the same person.
2. **Expected**: Error: "The delegate must be a different person."

3. Try to create a delegation where the end date is before the start date.
4. **Expected**: Error: "The end date cannot be before the start."

---

## 8. Documents

> Sign in as `hr@demo.test`.

### Test 8.1 — View a person's document vault

1. Go to a person's detail page (e.g. Amara Eze).
2. Click the "Documents" link, or go to http://localhost:8000/documents/<person-uuid>/
3. **Expected**: Document vault page. May be empty if no documents uploaded yet. Document types available: "Signed contract" (mandatory), "Confirmation letter", "Certificate of service".

### Test 8.2 — Upload a document

1. Click "Upload" in the document vault.
2. Select type = "Signed contract", choose a file (PDF, image, etc.).
3. Submit.
4. **Expected**: Document appears in the vault with file name, size, upload date.

### Test 8.3 — Download a document

1. Click on an uploaded document.
2. **Expected**: File downloads correctly. The access is logged.

### Test 8.4 — Supersede a document

1. Click "Replace" on an existing document.
2. Upload a new version.
3. **Expected**: New document replaces the old one. The old version is kept as history.

### Test 8.5 — Upcoming expiries

1. Go to http://localhost:8000/documents/upcoming/
2. **Expected**: Shows documents nearing their expiry date (if any have been given expiry dates).

### Test 8.6 — Employee can see own documents

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/documents/<own-person-uuid>/
3. **Expected**: Can see their own documents.

### Test 8.7 — Employee cannot see another person's documents

1. While signed in as `employee@demo.test`, try to access another person's document vault.
2. **Expected**: 404 (not 403 — no information leak about the other person).

### Test 8.8 — Finance can see own, not others'

1. Sign in as `finance@demo.test`.
2. Can access own document vault (200).
3. Try another person's vault.
4. **Expected**: 404.

### Test 8.9 — ED cannot access the document vault

1. Sign in as `director@demo.test`.
2. Try to access any document vault URL.
3. **Expected**: 403. The ED intentionally does not have document vault access (group-wide scope would expose everything).

---

## 9. Lifecycle (Onboarding, Offboarding, Probation)

> Sign in as `hr@demo.test`.

### Test 9.1 — View checklist templates

1. Go to http://localhost:8000/tasks/checklists/
2. **Expected**: Two templates: "Joining (draft)" with 4 steps, "Leaving (draft)" with 4 steps.

### Test 9.2 — Start onboarding

1. Go to http://localhost:8000/tasks/onboarding/
2. **Expected**: Queue of people who may need onboarding.
3. Click "Start" next to a person.
4. **Expected**: A checklist is created from the "Joining" template, with steps assigned to the right people.

### Test 9.3 — View my tasks

1. Sign in as whoever was assigned checklist steps.
2. Go to http://localhost:8000/tasks/
3. **Expected**: "My tasks" shows the checklist items assigned to you.

### Test 9.4 — Complete a task

1. Click "Done" on a checklist item.
2. **Expected**: Item marked as completed with a timestamp. Progress updates on the checklist.

### Test 9.5 — Skip a task

1. Click "Skip" on a checklist item.
2. **Expected**: Item marked as skipped with a note.

### Test 9.6 — Offboarding

1. Go to http://localhost:8000/tasks/offboarding/
2. Start offboarding for a person who has had their employment ended.
3. **Expected**: "Leaving" checklist created. Steps include revoking access, exit interview, etc.

### Test 9.7 — Revoke access (checklist action)

1. On an offboarding checklist, click "Revoke access" on the relevant step.
2. **Expected**: The person's user account is deactivated.

### Test 9.8 — Exit interview

1. On an offboarding checklist, click "Record exit interview" on the relevant step.
2. Fill in the form.
3. **Expected**: Interview recorded and step completed.

### Test 9.9 — Probation tracker

1. Go to http://localhost:8000/tasks/probation/
2. **Expected**: Amara Eze appears (seeded as on probation, ending in ~21 days from seed date).

### Test 9.10 — Start probation

1. Click on a person or go to http://localhost:8000/tasks/probation/start/<person-uuid>/
2. Set the probation end date.
3. **Expected**: Probation record created.

### Test 9.11 — Add probation standard

1. On a probation detail page, click "Add standard".
2. Enter a performance standard (e.g. "Complete onboarding training").
3. Submit.
4. **Expected**: Standard appears on the probation record.

### Test 9.12 — Record probation decision

1. On a probation detail page, click "Decide".
2. Choose "Confirm" or "Extend" with a reason.
3. **Expected**: Decision recorded. If confirmed, the probation badge is removed from the person's record.

### Test 9.13 — Finance sees own tasks, not others'

1. Sign in as `finance@demo.test`.
2. Go to http://localhost:8000/tasks/
3. **Expected**: Can see own checklist steps (200). Cannot see other people's checklists (404).

---

## 10. Compliance (Policies, Breaches, SARs, Retention)

> Sign in as `hr@demo.test` unless noted.

### Test 10.1 — Create a policy

1. Go to http://localhost:8000/policies/
2. Click "Add policy".
3. Enter title = "Data Protection Policy", upload a document.
4. Submit.
5. **Expected**: Policy created in draft.

### Test 10.2 — Publish a policy version

1. On the policy detail page, click "Publish".
2. **Expected**: Version is published. Employees can now see it in "My policies".

### Test 10.3 — Employee acknowledges a policy

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/policies/mine/
3. **Expected**: Published policies appear here.
4. Click on a policy, then "Acknowledge".
5. **Expected**: Acknowledgement recorded with timestamp.

### Test 10.4 — Acknowledgement report

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/policies/acknowledgements/
3. **Expected**: Report showing who has/hasn't acknowledged each policy.

### Test 10.5 — Record a breach

1. Go to http://localhost:8000/policies/breaches/
2. Click "Record a breach".
3. Fill in details: description, date, severity.
4. Submit.
5. **Expected**: Breach appears in the register with status open.

### Test 10.6 — Breach lifecycle

1. On a breach, click "Add note" to add investigation notes.
2. Click "Mark notified" or "Not notifying" for regulator notification.
3. Click "Close" to close the breach.
4. **Expected**: Each action updates the breach status and is timestamped.

### Test 10.7 — ED can see breaches

1. Sign in as `director@demo.test`.
2. Go to http://localhost:8000/policies/breaches/
3. **Expected**: Can view the breach register (read-only oversight).

### Test 10.8 — Subject access request (SAR)

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/policies/requests/
3. Click "Record a request".
4. Fill in the requester details and submit.
5. **Expected**: SAR created.
6. Click "Download export" to generate the data export.
7. Mark as "Answered".
8. **Expected**: SAR marked with answered date.

### Test 10.9 — Retention schedule

1. Go to http://localhost:8000/policies/retention/
2. **Expected**: Table of data categories with retention periods.
3. Click on a category to edit its retention rule.

### Test 10.10 — Statutory obligations register

1. Go to http://localhost:8000/policies/register/
2. **Expected**: Table of statutory obligations (tax filings, pension, etc.).
3. Click "Record a filing" to log a filing.
4. Attach a receipt.
5. **Expected**: Filing recorded with date and downloadable receipt.

---

## 11. Assets

> Sign in as `hr@demo.test`.

### Test 11.1 — View asset register

1. Go to http://localhost:8000/assets/
2. **Expected**: Two seeded assets:
   - MacBook Air (GS-LAP-0001) — CISD, issued to Amara Eze
   - Android handset (GS-PHN-0001) — Switch, issued to Fatima Yusuf

### Test 11.2 — Register a new asset

1. Click "Register asset".
2. Fill in: Name = "Dell Monitor", Tag = "GS-MON-0001", Entity = CISD.
3. Submit.
4. **Expected**: Asset appears in the register, unissued.

### Test 11.3 — Issue an asset

1. On the Dell Monitor detail page, click "Issue".
2. Select person = Tunde Falana.
3. Submit.
4. **Expected**: Asset status changes to "Issued", showing Tunde's name and issue date.

### Test 11.4 — View a person's assets

1. Go to http://localhost:8000/assets/person/<person-uuid>/
2. **Expected**: Shows all assets issued to that person.

### Test 11.5 — Return an asset

1. On an issued asset, click "Return".
2. **Expected**: Asset status returns to available. Return date recorded.

### Test 11.6 — Write off an asset

1. On an asset, click "Write off".
2. Enter a reason.
3. **Expected**: Asset marked as written off. Cannot be re-issued.

---

## 12. Payroll

### Test 12.1 — Create a payroll run (HR)

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/pay/
3. Click "New payroll run".
4. Select Entity = CISD, Period = December 2026.
5. Submit.
6. **Expected**: Payroll run created in DRAFT status.

### Test 12.2 — Calculate payslips

1. On the payroll run detail page, click "Calculate".
2. **Expected**: Status changes to CALCULATED. Payslips are generated for every person with an active employment at CISD. Each payslip shows gross, components, deductions, and net.

### Test 12.3 — Review payslips

1. Click through individual payslips on the run detail page to verify amounts.
2. Click "Mark as reviewed".
3. **Expected**: Status changes to REVIEWED.

### Test 12.4 — Approve (Finance)

1. Sign in as `finance@demo.test`.
2. Go to http://localhost:8000/pay/
3. Find the REVIEWED payroll run, click into it.
4. Click "Approve".
5. **Expected**: Status changes to APPROVED.

### Test 12.5 — Mark as disbursed

1. Click "Mark as disbursed".
2. **Expected**: Status changes to DISBURSED (terminal). No further changes possible.

### Test 12.6 — Send back to draft (recalculate)

1. Create another payroll run, calculate it.
2. Click "Recalculate" (sends back to DRAFT).
3. **Expected**: Status returns to DRAFT. Payslips are cleared. Can re-calculate.

### Test 12.7 — Export payment schedule

1. On a calculated/reviewed/approved run, click "Export payment schedule".
2. **Expected**: CSV file downloads with employee names, bank details, and net amounts.

### Test 12.8 — Export statutory deductions

1. Click "Export statutory deductions".
2. **Expected**: CSV file downloads with tax and pension deduction details.

### Test 12.9 — Employee views own payslips

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/pay/payslips/
3. **Expected**: Shows only Amara Eze's payslips from disbursed runs.
4. Click into a payslip to see the breakdown.

### Test 12.10 — ED views payroll (read-only)

1. Sign in as `director@demo.test`.
2. Go to http://localhost:8000/pay/
3. **Expected**: Can view payroll runs and payslips but cannot create, calculate, or approve.

### Test 12.11 — Payroll run state machine

Verify these transitions work and others are blocked:

| From | Allowed | Blocked |
|---|---|---|
| DRAFT | Calculate (-> CALCULATED) | Review, Approve, Disburse |
| CALCULATED | Review (-> REVIEWED), Recalculate (-> DRAFT) | Approve, Disburse |
| REVIEWED | Approve (-> APPROVED), Back to Calculated | Disburse, Draft |
| APPROVED | Disburse (-> DISBURSED) | Anything else |
| DISBURSED | Nothing (terminal) | Everything |

---

## 13. Access Log & Audit

### Test 13.1 — View access log (HR)

1. Sign in as `hr@demo.test`.
2. Go to http://localhost:8000/accounts/access-log/
3. **Expected**: Table of recent access events: who accessed what, when, from what IP.

### Test 13.2 — ED can view access log

1. Sign in as `director@demo.test`.
2. Go to http://localhost:8000/accounts/access-log/
3. **Expected**: Can view the log (read-only oversight).

### Test 13.3 — Employee cannot view access log

1. Sign in as `employee@demo.test`.
2. Go to http://localhost:8000/accounts/access-log/
3. **Expected**: 403 Forbidden.

### Test 13.4 — Document downloads are logged

1. Sign in as `hr@demo.test`, download a document.
2. Check the access log.
3. **Expected**: An entry for the document download.

---

## 14. Role-Based Access Matrix

This matrix summarises who can reach each major area. Use it for ad-hoc permission checks.

| Area | Employee | Team Lead | HR | Finance | ED |
|---|---|---|---|---|---|
| **Dashboard** | Own | Own | Full | Own | Full |
| **People list** | Own | Reports | Full | Own | Full (read) |
| **My record** | Yes | Yes | Yes | Yes | Yes |
| **Org chart** | 403 | 403 | Yes | 403 | Yes |
| **Data quality** | 403 | 403 | Yes | 403 | Yes |
| **Leave: my requests** | Yes | Yes | Yes | Yes | Yes |
| **Leave: ask** | Yes | Yes | Yes | Yes | Yes |
| **Leave: balance** | Yes | Yes | Yes | Yes | Yes |
| **Leave: who is away** | Yes | Yes | Yes | Yes | Yes |
| **Leave: to decide** | 403 | Reports | Full | 403 | 403 |
| **Leave: team balances** | 403 | Reports | Full | 403 | 403 |
| **Leave: delegations** | 403 | 403 | Full | 403 | 403 |
| **Documents vault** | Own | Own | Full | Own | 403 |
| **Upcoming expiries** | 403 | 403 | Yes | 403 | Yes |
| **Policies** | View+ack | View+ack | Full | View+ack | View+ack |
| **Breaches** | 403 | 403 | Full | 403 | View |
| **SARs** | 403 | 403 | Full | 403 | 403 |
| **Retention** | 403 | 403 | Full | 403 | View |
| **Statutory register** | 403 | 403 | Full | View | View |
| **Assets** | 403 | View | Full | 403 | 403 |
| **Lifecycle: my tasks** | Yes | Yes | Yes | Yes | Yes |
| **Checklists (admin)** | 403 | 403 | Full | 403 | 403 |
| **Onboarding/Offboarding** | 403 | 403 | Full | 403 | 403 |
| **Probation** | 403 | View | Full | 403 | 403 |
| **Payroll runs** | 403 | 403 | Full | View+Approve | View |
| **My payslips** | Yes | Yes | Yes | Yes | Yes |
| **Change requests** | Submit | 403 | Decide | Submit | 403 |
| **Access log** | 403 | 403 | Yes | 403 | Yes |

> **Key**: "Own" = can see only their own record. "Reports" = sees direct reports. "Full" = all records. "View" = read-only. "403" = access denied.

---

## Quick Smoke Test Checklist

For a fast pass through the system, run these in order:

1. [ ] Seed the database and start the server
2. [ ] Sign in as HR, verify the people list shows 16 people
3. [ ] Add a new person with a duplicate name, verify the warning
4. [ ] Start employment, set a salary, assign to an entity
5. [ ] Create leave types in Django admin
6. [ ] Sign in as employee, request leave
7. [ ] Sign in as team lead, approve the leave
8. [ ] Sign in as HR, upload a document, verify it downloads
9. [ ] Start onboarding for a person, complete a checklist step
10. [ ] Create a policy, publish it, sign in as employee and acknowledge it
11. [ ] Record a breach, add a note, close it
12. [ ] Register an asset, issue it, return it
13. [ ] Create a payroll run, calculate, review, approve (finance), disburse
14. [ ] Sign in as employee, verify own payslip is visible
15. [ ] Sign in as ED, verify read-only access to payroll, breaches, retention
16. [ ] Sign in as norole user, verify 403 on all pages
17. [ ] Trigger account lockout with 5 wrong passwords, verify lockout page

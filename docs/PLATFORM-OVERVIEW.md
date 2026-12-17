# People OS — Platform Overview 2026

---

## Manage every person. *Like one team.*

*A people operations platform for Greenswitch Group — turning spreadsheets, paper files, and scattered WhatsApp threads into one clean system of record.*

---

## OVERVIEW

### What People OS *is.*

**People OS is the operational system Greenswitch Group uses to know, at any moment, exactly where every team member stands — their role, their leave, their pay, their documents, and their compliance status.**

One platform — from the Executive Director down to every employee across three entities — that replaces the manual HR processes most growing Nigerian organisations default to. People records, leave management, payroll, compliance tracking, document storage, and asset registers all live in one system, with one truth per person per day.

### Three capabilities anchor the platform.

**→ A multi-entity control plane.** Three companies (CISD, GX Media House, Switch) run independently under one group; the Executive Director sees everything, while each entity's HR and Finance see only their own people.

**→ Scope instead of suspicion.** Every query is filtered by who is asking. An employee sees their own records. A Team Lead sees their direct reports. HR sees their entity. The system enforces this automatically — no one has to remember who should see what.

**→ Accountability without ceremony.** Five role tiers with clear permission boundaries — the system enforces what each person can do, from viewing their own payslip to approving a leave request to running a full payroll cycle.

---

## THE PROBLEM IT SOLVES

### The cost of managing people *blind.*

*Most growing Nigerian organisations are not under-performing because they lack talent. They are under-performing because they are being run by the chaos that scales with headcount.*

**01 — Paper files treated as "the system."**
Employee records live in filing cabinets, personal laptops, and shared Google Drives. When someone asks "is Chinedu's NSITF up to date?" the answer takes a phone call, a dig through folders, and sometimes a guess. People OS puts every record in one searchable, auditable place.

**02 — 4–8 hours a month lost to leave coordination.**
The average HR officer in a 20-person company spends half a day every month reconciling leave requests across WhatsApp messages, email threads, and paper forms. People OS gives every leave request a state machine — drafted, submitted, approved, refused, or cancelled — with a full audit trail.

**03 — Payroll as a monthly fire drill.**
Without a system that knows each person's basic salary, allowances, deductions, and tax bands, payroll is rebuilt from scratch every month. People OS walks payroll through five states — Draft → Calculated → Reviewed → Approved → Disbursed — with each step owned by a specific role.

**04 — Compliance deadlines missed because nobody is watching.**
Pension remittances, NSITF contributions, tax filings — each has a deadline that matters. People OS tracks every statutory obligation with effective dates, expiry alerts, and proof-of-filing uploads.

*People OS turns "who handles what for whom?" from a question that takes three phone calls into one screen that is always current.*

---

## WHAT THE SYSTEM DOES

### From group HQ to every entity. *One operational fabric.*

People OS is one system with one data model — serving every role from the employee checking their leave balance to the Executive Director reviewing group-wide payroll. Each sees the slice of the organisation their role is accountable for.

### THE EMPLOYEE LIFECYCLE

| STEP 01 | STEP 02 | STEP 03 | STEP 04 |
|---------|---------|---------|---------|
| **Person joins** | **Day-to-day ops** | **Growth & compliance** | **Separation** |
| Onboarding, entity assignment, role setup | Leave requests, document uploads, asset assignment | Training records, statutory renewals, pay reviews | Offboarding checklist, asset recovery, final pay |

One register across every entity. One timeline. One source of truth.

### Core capabilities

| Module | What it does |
|--------|-------------|
| **People Register** | Central register of all personnel across three entities. Legal name, employee ID, entity, role, employment type, contact details, emergency contacts, and bank information. Duplicate-name detection on entry. |
| **Leave Management** | Leave requests with a five-state workflow (Draft → Submitted → Approved / Refused / Cancelled). Leave types with configurable annual entitlements. Approval delegation for when managers are away. Balance tracking per person per year. |
| **Payroll** | Monthly payroll runs with a five-state workflow (Draft → Calculated → Reviewed → Approved → Disbursed). Tax bands (PAYE), pension (8% employee / 10% employer), NHIS, NSITF, housing fund. Per-person allowances and deductions. Payslip generation. |
| **Documents** | Typed document storage per person — contracts, offer letters, ID copies, certificates. Upload with metadata, download, and version tracking. |
| **Compliance** | Statutory card per person: pension, NHIS, NSITF, tax (TIN), NHF. Each with provider, ID number, effective/expiry dates, and proof-of-filing. Bulk editing for HR. |
| **Assets** | Company asset register — laptops, phones, ID cards, keys. Assignment to persons with checkout/return tracking. |
| **Lifecycle** | Employment events: hires, promotions, transfers, role changes, separations. Each event is effective-dated and immutable once recorded. |
| **Accounts & Security** | Custom user model, session-based auth, login rate limiting (django-axes), 30-minute session timeout, role-based permissions, entity-scoped access. |

---

## A DAY IN THE PLATFORM

### What HR actually *sees.*

*Consider Adaeze — HR Officer at CISD, one of three companies under Greenswitch Group. Wednesday morning, 8:30 a.m. This is her first screen.*

**Dashboard at a glance:**

| YOUR ENTITY | PENDING LEAVE | COMPLIANCE |
|------------|--------------|------------|
| **CISD** | **2** requests | **1** expiring |
| 12 active staff | awaiting approval | NSITF renewal due |

**Her people register — everyone in her entity.**

| NAME | EMPLOYEE ID | ROLE | STATUS |
|------|-----------|------|--------|
| Chinedu Okafor | CISD-001 | Software Engineer | Active |
| Amara Eze | CISD-002 | Product Designer | Active |
| ... | ... | ... | ... |

Every row links to that person's full record — their documents, leave history, compliance cards, assigned assets, and pay information. Adaeze clicks Chinedu's name. His NSITF card shows "Expires: 15 Jan 2027". She opens the statutory card, uploads the renewal document, and updates the expiry date. Done in forty seconds.

*She can finally answer the only question that matters each morning: "is everyone's paperwork in order, and who needs attention today?"*

---

## BUILT FOR NIGERIAN ORGANISATIONS

### Built for Nigerian HR — *not translated for it.*

People OS was built in Nigeria, for a Nigerian multi-entity context, from the first line of code. The tax bands, the pension calculation, the statutory bodies, and the compliance schedule all assume you operate here.

| | |
|---|---|
| **₦** | **PAYE** |
| **Naira-native, always.** Every salary, allowance, deduction, and payslip is in Naira. Not a toggle on a US-dollar system. The tax bands, pension splits (8% / 10%), and statutory rates all follow Nigerian law. | **Nigerian tax tables built in.** PAYE is calculated against the actual CIT Act bands — ₦300k at 7%, ₦300k at 11%, ₦500k at 15%, ₦500k at 19%, ₦1.6m at 21%, above at 24%. Consolidated relief allowance included. |
| **NSITF · NHIS · NHF** | **WAT** |
| **Every statutory body tracked.** Each employee's compliance card tracks Pension, NHIS, NSITF, TIN, and NHF — with provider, ID number, effective date, expiry, and proof of filing. | **On your clock.** Timezone-aware at the system level, defaulting to West Africa Time. Reports group by your Monday, not London's or San Francisco's. |

**Standalone.** Not a subsidiary of any foreign HR platform. Owned, operated, and supported locally.

**Transparent.** Every permission, every scope rule, every audit trail field is visible and documented.

**Yours to keep.** All data belongs to Greenswitch Group. The system is self-hosted — no vendor lock-in.

---

## SECURITY & TRUST

### Serious about the records *you keep here.*

People OS holds personal data for real employees — names, bank details, salaries, tax IDs, medical scheme numbers. The security posture reflects that responsibility.

| | |
|---|---|
| **🔒 Entity-scoped access** | **🔑 Role-based permissions** |
| Every query is automatically scoped to the requesting user's entity. An HR officer at CISD cannot see GX Media House's employees — not by URL manipulation, not by API, not by accident. | Five roles — Employee, Team Lead, HR, Finance, Executive Director — each with explicit Django permissions. The system checks both "may this role do this?" and "whose data may they see?" |
| **🛡️ Login rate limiting** | **📋 Immutable audit trail** |
| Five failed sign-in attempts from the same username + IP locks that path for thirty minutes — without punishing everyone on a shared office connection. Powered by django-axes. | Every model inherits `created_at`, `updated_at`, `created_by`, `updated_by`. Business records cannot be deleted — only deactivated or superseded. The `version` field enables optimistic locking. |
| **⏰ Session timeout** | **🔐 Password policy** |
| Idle sessions expire after 30 minutes. No "remember me" on a shared office computer. | Minimum 12 characters. Similarity, common-password, and numeric-only checks enforced at registration and every password change. |

---

## ROLES & ACCOUNTABILITY

### Five roles. One shared *accountability.*

Every user belongs to exactly one entity and has exactly one role. Roles translate directly to what they can see and what they can do.

| ROLE | PRIMARY RESPONSIBILITY | ENTITY SCOPE | KEY PERMISSIONS |
|------|----------------------|-------------|----------------|
| **Employee** | Views own records, submits leave requests, downloads own payslips | Own records only | View own person, request leave, view own documents |
| **Team Lead** | Approves leave for direct reports, views team records | Direct reports + own | All Employee permissions + approve/refuse leave for reports |
| **HR** | Manages people register, compliance, documents, leave administration | Entire entity | Full people management, compliance editing, document management, leave administration |
| **Finance** | Runs payroll, manages pay records, reviews financials | Entire entity | Payroll lifecycle (calculate, review, approve, disburse), pay record management |
| **Executive Director** | Oversees all entities, final authority on group-wide decisions | All entities | All permissions across every entity in the group |

**Why entity scope matters.**
An HR officer at CISD manages twelve people. The HR officer at GX Media House manages eight. Neither can see the other's employees. The Executive Director sees all twenty-six across three entities. The system enforces this at the database query level — not with UI hiding, but with actual queryset filtering. A direct URL to someone else's record returns a 403, not a leak.

---

## TECHNICAL FOUNDATION

### What it runs on.

| Component | Technology |
|-----------|-----------|
| **Framework** | Django 5.2 LTS |
| **Database** | PostgreSQL 16 |
| **Authentication** | Session-based with django-axes rate limiting |
| **Static files** | WhiteNoise with compressed manifest |
| **Application server** | Gunicorn |
| **Hosting** | Railway (PaaS) |
| **CI/CD** | GitHub Actions — lint, guardrails, full test suite, security audit, coverage gate |
| **Test suite** | 2,379 tests, 100% pass rate |
| **Architecture** | Server-rendered (no SPA), 8 Django apps, 31+ models |

### The data model at a glance

```
Greenswitch Group
├── Entity: CISD
│   ├── Person → Documents, Leave, Pay, Compliance, Assets, Lifecycle
│   └── Person → ...
├── Entity: GX Media House
│   └── Person → ...
└── Entity: Switch
    └── Person → ...
```

Every business model inherits `ProjectBaseModel` — UUID primary key, audit trail fields, optimistic locking, and soft-delete protection. Every view enforces `LoginRequiredMixin` and `PermissionRequiredMixin`. Every queryset is scoped by `visible_to(request.user)`.

---

## WHAT IS LIVE TODAY

### Current release — *December 2026.*

| Module | Status | Coverage |
|--------|--------|----------|
| Accounts & Auth | ✅ Live | Login, logout, password change, session timeout, rate limiting |
| People Register | ✅ Live | Full CRUD, duplicate detection, entity scoping, search |
| Leave Management | ✅ Live | Request lifecycle, approval/refusal, delegation, balance tracking |
| Payroll | ✅ Live | Full 5-state lifecycle, PAYE calculation, pension, statutory deductions |
| Documents | ✅ Live | Upload, download, typed storage, per-person filing |
| Compliance | ✅ Live | Statutory cards (Pension, NHIS, NSITF, TIN, NHF), bulk edit |
| Assets | ✅ Live | Asset register, assignment, checkout/return |
| Lifecycle | ✅ Live | Employment events, effective dating |

**2,379 automated tests. All passing. CI enforced on every pull request.**

---

## GETTING STARTED

### Onboarding in four steps.

**→ Sign in.** Your admin creates your account and assigns your role and entity. You receive your credentials and sign in.

**→ Find your people.** The People Register shows everyone you are authorised to see — your entity if you are HR, your reports if you are a Team Lead, yourself if you are an Employee.

**→ Do your work.** Submit a leave request. Upload a document. Check a compliance card. Run payroll. Each action follows a clear workflow with audit trails.

**→ Trust the record.** Every change is timestamped, attributed, and versioned. The system is the source of truth — not a WhatsApp thread, not a spreadsheet, not a filing cabinet.

---

## END-TO-END TESTING GUIDE

### How to verify People OS is working.

*Use this checklist to confirm every module is functional after a fresh deployment or upgrade. All tests below were verified on the production instance on 17 December 2026.*

### Prerequisites

| Item | Detail |
|------|--------|
| **URL** | The Railway deployment URL (see team documentation) |
| **Superuser** | Obtain credentials from your system administrator |
| **Role** | The test user must hold the **HR** group (assigned via Django Admin → Users → Groups) |
| **Django Admin** | `/admin/` — available to any user with `is_staff` and `is_superuser` flags |

### Test checklist

#### 1. Authentication & Access Control

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 1.1 | **Sign in** | `/accounts/login/` → enter credentials → Sign in | Redirects to Dashboard, shows "Welcome, [name]" |
| 1.2 | **Sign out** | Click "Sign out" in header | Redirects to login page |
| 1.3 | **Change password** | `/accounts/password/change/` | Shows old password, new password (12+ chars), confirmation fields |
| 1.4 | **Password reset** | `/accounts/password/reset/` | Shows email input and "Send reset link" button |
| 1.5 | **Access log** | `/accounts/access-log/` | Lists every read of a sensitive record with timestamp, reader, record type, and IP address |
| 1.6 | **Unauthenticated redirect** | Visit any page while signed out | Redirects to `/accounts/login/?next=...` |
| 1.7 | **Health check** | `/health/` | Returns `{"status": "ok", "database": true}` |

#### 2. Dashboard & Navigation

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 2.1 | **Dashboard** | `/` | Shows welcome message and sidebar navigation |
| 2.2 | **Sidebar nav (HR role)** | Inspect sidebar | Shows: Dashboard, People, Change requests, Org chart, Onboarding, Offboarding, Checklists, Policies, Breaches, Record requests, Retention, Statutory register, Acknowledgements, Payroll, Assets, Probation, Coming up, Reporting structure |
| 2.3 | **Django Admin** | `/admin/` | Shows all registered models grouped by app |

#### 3. People Register

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 3.1 | **List people** | `/people/` | Shows count and table of registered persons |
| 3.2 | **Add person** | `/people/add/` → fill legal name, preferred name, DOB, gender → Save | Redirects to list with new person shown as "Current" |
| 3.3 | **Person detail** | Click person name | Shows sections: Who they are, Access, Contact, Statutory, Assignments, Employment, Bank account, Next of kin |
| 3.4 | **Edit person** | Click "Edit" on person detail | Shows edit form with current values pre-filled |
| 3.5 | **Give a login** | Click "Give a login" on person detail | Shows form to create a user account linked to this person |
| 3.6 | **Contact details** | Click "Edit" under Contact section | Shows personal email, phone, address fields |
| 3.7 | **Statutory details** | Click "Edit" under Statutory section | Shows NIN, TIN, state of residence, PFA/RSA, NHF fields |
| 3.8 | **Org chart** | `/people/org-chart/` | Shows reporting lines from assignment data |
| 3.9 | **Change requests** | `/people/change-requests/` | Shows pending profile change requests with Person, Field, From, Status columns |
| 3.10 | **Data quality** | `/people/data-quality/` | Flags persons without assignments or with reporting structure issues |

#### 4. Employment & Assignments

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 4.1 | **Start employment** | Person detail → "Start an employment" | Shows form with employer (CISD/GX/Switch), contract type, start date, probation end, notice period, annual gross |
| 4.2 | **Save employment** | Fill and submit | Shows "Employment recorded." alert, employment details on person page |
| 4.3 | **Set assignments** | Person detail → "Set assignments" | Shows form to assign person to entity/department with reporting line |

#### 5. Leave Management

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 5.1 | **Leave types** | Configured via admin or seed data | Leave types with annual entitlements exist |
| 5.2 | **Submit leave** | As employee role, submit a leave request | Request created in "submitted" state |
| 5.3 | **Approve/Refuse** | As team lead or HR, action a leave request | Request moves to "approved" or "refused" |
| 5.4 | **Balance tracking** | Check leave balance after approval | Balance decremented by days taken |

#### 6. Payroll

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 6.1 | **List runs** | `/pay/` | Shows existing payroll runs with status |
| 6.2 | **New run** | `/pay/new/` → select entity, year, month → Create | Shows "Payroll run created." with draft status |
| 6.3 | **Calculate** | Click "Calculate" on a draft run | Status changes to "calculated", payslips generated with gross, deductions, net for each employee |
| 6.4 | **View payslip** | Click "View" on a payslip row | Shows employee name, period, entity, annual gross, earnings breakdown, net pay |
| 6.5 | **Mark as reviewed** | Click "Mark as reviewed" | Status changes to "reviewed" |
| 6.6 | **Export** | Click "Export payment schedule" or "Export statutory returns" | Downloads CSV/Excel file |
| 6.7 | **Back to draft** | Click "Back to draft" on a calculated run | Status reverts to "draft" |

#### 7. Documents

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 7.1 | **Person documents** | `/documents/{person-id}/` | Shows "Documents: [Name]" with filed documents or "Nothing filed yet" |
| 7.2 | **File a document** | Click "File a document" → upload file with type | Document appears in person's vault |
| 7.3 | **Coming up** | `/documents/upcoming/` | Shows documents and obligations expiring in next 90 days |

#### 8. Compliance

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 8.1 | **Policies** | `/policies/` | Lists all policies with status |
| 8.2 | **Add policy** | `/policies/add/` → enter name, reference, description → Save | Shows "Added. Publish a version to put something in force." |
| 8.3 | **Publish version** | Click "Publish a version" on a policy | Publishes the policy, making it available for acknowledgement |
| 8.4 | **Acknowledgements** | `/policies/acknowledgements/` | Shows policies in force and who has not acknowledged them |
| 8.5 | **Breaches** | `/policies/breaches/` | Shows open and closed data breach records |
| 8.6 | **Record a breach** | Click "Record a breach" → fill form | Creates breach record with 72-hour regulator notification reminder |
| 8.7 | **Record requests** | `/policies/requests/` | Shows subject access requests (DSAR) with 30-day deadline |
| 8.8 | **Retention schedule** | `/policies/retention/` | Shows data categories with retention periods or "not recorded" flags |
| 8.9 | **Statutory register** | `/policies/register/` | Shows statutory obligations with due dates |

#### 9. Assets

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 9.1 | **Asset register** | `/assets/` | Lists all registered assets |
| 9.2 | **Register asset** | `/assets/add/` → fill owner, kind, description, serial, acquired date, condition → Save | Shows "On the register." with asset detail |
| 9.3 | **Issue asset** | Click "Issue it" → select person, date → Save | Shows "Issued." with holder name and "still out" status |
| 9.4 | **Return asset** | Click "Take it back" → fill return date, condition → Save | Updates history with return date and condition |
| 9.5 | **Write off** | Click "Write it off" | Marks asset as written off |

#### 10. Lifecycle

| # | Test | URL / Action | Expected result |
|---|------|-------------|-----------------|
| 10.1 | **Onboarding** | `/tasks/onboarding/` | Shows joining checklists in progress |
| 10.2 | **Offboarding** | `/tasks/offboarding/` | Shows leaving checklists and leavers with untaken leave |
| 10.3 | **Checklists** | `/tasks/checklists/` | Shows all checklists in flight across onboarding/offboarding |
| 10.4 | **Probation** | `/tasks/probation/` | Shows employees currently on probation with decision-due dates |

### Entity seed data

The database is seeded with four entities via migration:

| Entity | Code | Legal employer | PAYE state |
|--------|------|---------------|------------|
| Greenswitch Group | GRP | No | — |
| CISD | CISD | Yes | FCT |
| GX Media House | GXMH | Yes | FCT |
| Switch | SWTCH | Yes | FCT |

### Role groups

Five role groups are auto-synced on every deployment via `post_migrate` signal:

| Group | Scope | Key capabilities |
|-------|-------|-----------------|
| EMPLOYEE | Own records only | View own person/leave/documents/payslips, submit leave, acknowledge policies |
| TEAM_LEAD | Direct reports + own | Approve/refuse leave, view team assets, view team records |
| HR | Entire entity (group-wide) | Full people CRUD, compliance, documents, leave admin, payroll, assets, breach register |
| FINANCE | Entire entity (group-wide) | Payroll lifecycle, pay records, statutory obligations, own records |
| EXECUTIVE_DIRECTOR | All entities | Read-only oversight of everything, breach register, payroll, compliance |

---

*People OS — Greenswitch Group*
*Manage it. Track it. Trust it.*

© 2026 Greenswitch Group

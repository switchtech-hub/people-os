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

*People OS — Greenswitch Group*
*Manage it. Track it. Trust it.*

© 2026 Greenswitch Group

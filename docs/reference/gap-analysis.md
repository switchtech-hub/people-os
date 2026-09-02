# Greenswitch People OS — Gap Analysis and Build Direction

**Prepared for:** Funso Oyebami, CTO · Switch Technologies
**Input:** `GS.html` — Greenswitch People OS, Prototype v0.3
**Date:** 26 August 2026
**Roster in scope:** 25 staff + 1 pending allocation, across CISD (11), GX Media House (6), Switch (8)

---

## 1. What the prototype actually is

Fifteen modules, three entity workspaces, twenty-six real named people, a C1–C8 cadre ladder, a weighted 360° model, an OKR cascade and a cross-entity analytics view. It is a single 71KB HTML file. All state lives in memory, every write is a toast notification, and there is no authentication, no database, no permissions model and no server. The Skills Matrix regenerates every proficiency dot with `Math.random()` on each render, so the capability grid shows different data each time you open it. The footer is honest about the rest: review scores, leave figures and survey numbers are placeholders.

That is not a criticism. It is the right artefact for this stage and a better one than most teams produce before writing code. But the `v0.3` label and the `P2` / `P3` phase chips read as though a build is already underway, and Switch's own OKR in the prototype claims *"Deliver People OS Phase 1 modules to pilot"* at 33% complete. Nothing behind the screen exists. **Every estimate in this document assumes you are starting from zero lines of production code.**

**What it gets right and should survive into the build:**

- The **entity switcher** as the primary navigation concept. Most HRIS products bolt multi-entity on as an afterthought; you started there.
- The **C1–C8 cadre framework**, with `meaning` / `decision rights` / `promotion evidence` per rung. This is genuinely original IP and is better specified than the generic job-level ladders shipped by BambooHR, HiBob or Personio. It is the most valuable thing in the file.
- **Carrying the source-workbook data flags into the UI** instead of silently cleaning them — the Aug 2004 hire date, the duplicate Juliana Ali record, the four mixed-department labels. Most migrations bury these.
- The **≥5-response anonymity threshold** on surveys. You spotted the small-team problem unprompted.
- The decision to run payroll **through a Nigerian provider API** rather than build statutory computation. This is the single best architectural decision in the document and section 7 explains why.

---

## 2. Executive read — the five things that matter

**One. The data model is entity-first; it has to be person-first.** `DATA.cisd.staff[]`, `DATA.gx.staff[]`, `DATA.sw.staff[]` are three separate arrays of people. When you press "Split-service" on Adebayo Toyosi Taofeek, the code literally does `DATA.gx.staff.push({...p0})` and `DATA.sw.staff.push({...p0})` — two unlinked copies of one human being. Four other people already carry mixed-entity labels (Chinonso Aluma, Hope Elijah, Shamsu Adamu, and Adebayo). Fix this before anything else is written.

**Two. There is no group layer, and the group is where the decisions happen.** The OKR page renders a "Greenswitch Group Objective." The analytics page says the group view is "restricted to the Office of Folahan Johnson." Neither exists in the data. FJ is modelled as *Executive Director of CISD* because the allocation rule says everything left over maps to CISD — so the group's principal is a row in a subsidiary's staff list. Five people report to him across three entities, and the group's cross-subsidy objective has no owner in the model.

**Three. The module that would justify building rather than buying is the one you have not specified: time and effort allocation.** Everything else in the prototype can be bought for roughly ₦2–5m a year. Section 6 makes this case in full.

**Four. Two live legal exposures have no system behind them.** Disciplinary and probation record-keeping under settled NICN doctrine, and multi-state PAYE plus NDPA obligations. Neither appears anywhere in fifteen modules. Section 5 is the detail.

**Five. People OS is not in the portfolio.** `PORTFOLIO_MASTER.md` runs seven projects, 65.5 developer-weeks, against 17.5 available weeks and two planned contract lanes. People OS is an eighth project with no lane, no brief, no milestone schedule and no budget — while its own OKR card claims it is a third built. Section 8.

---

## 3. Benchmark — what a complete HR platform is in 2026

Nine capability groups, drawn from the module maps of BambooHR, HiBob, Personio, SeamlessHR, PaidHR and Bento. Coverage is scored against the prototype: **●** built or specified, **◐** gestured at, **○** absent.

| # | Capability | Market standard | You |
|---|---|---|---|
| **1** | **System of record** | Person record with legal + preferred name, IDs, contacts, next of kin, bank, statutory numbers; employment records separate from person; effective-dated history of role/pay/grade/entity; org chart; document store with e-signature; employee self-service; role-based access; audit log | ◐ |
| **2** | **Hire** | Headcount requisition + budget approval, ATS pipeline, structured scorecards, offer generation, reference/background, pre-boarding | ◐ (stub) |
| **3** | **Onboard / Offboard** | Task orchestration across HR/IT/Finance/Facilities, probation tracking with documented standards, policy acknowledgement, exit interview, asset return, access revocation, clearance and final settlement | ○ |
| **4** | **Time** | Leave entitlement engine (accrual, balances, carry-over, half-days, public holidays, delegated approval), attendance, **timesheets with project/grant allocation**, overtime | ◐ (no balances) |
| **5** | **Pay & reward** | Payroll or provider integration, salary bands mapped to grade, compensation review cycles, pay equity reporting, benefits, expenses, statutory remittance calendar with evidence | ◐ (stub) |
| **6** | **Perform & grow** | Goals/OKR, continuous check-ins, review cycles with calibration, 9-box and succession, performance improvement plans, skills, learning, certification tracking | ● |
| **7** | **Engage & protect** | Surveys with action planning, recognition, **case management: grievance, disciplinary, query, panel, appeal**, whistleblowing, policy library | ◐ (surveys only) |
| **8** | **Analytics** | Headcount, turnover and regretted attrition, tenure, absence rate, time-to-hire, cost-per-hire, span of control, grade pyramid, gender/diversity disaggregation, payroll cost per entity | ◐ |
| **9** | **Platform** | SSO, integrations and public API, notifications, mobile, retention schedule, DSAR export, breach register, backup/DR, CI and environments | ○ |

Coverage is strongest exactly where an off-the-shelf product would already serve you (performance, goals, skills) and weakest in the plumbing that determines whether an HR system is trusted, legal and adopted.

### How these platforms actually operate — four things worth stealing

1. **Configuration, not code.** Leave types, review cycles, approval chains and grade ladders are all data, editable by an HR admin. Your cadre ladder, entity list and review weights are hard-coded constants in the prototype. Ship them as configuration or you will be doing a deployment every time HR changes a policy.
2. **Self-service is the adoption engine.** If employees never log in, HR keeps doing everything by hand and the system becomes a second place to type the same data. Vendors drive adoption with mobile access, payslips and leave balances on the phone, and notifications. Your prototype has one admin-shaped view and no employee experience at all.
3. **Compliance is the product.** Vendors maintain the tax tables. The Nigeria Tax Act 2025 rewrote the PAYE bands on 1 January 2026 and abolished the Consolidated Relief Allowance; the minimum wage moved in 2024; NDPC extended the audit filing deadline this year. If you build payroll, you inherit that maintenance forever.
4. **Implementation is most of the cost.** Industry guidance puts subscription at only 60–70% of total cost of ownership, with the rest in migration, integration, training and internal labour. Whatever you build, budget for the cutover, not just the code.

---

## 4. Tier 0 gaps — architecture that must be settled before code

These are not features. They are decisions that are cheap now and very expensive in month four.

### 4.1 Person → Employment → Assignment

Replace the three staff arrays with:

```
Person            one row per human, for life. Legal name, preferred name, DOB,
                  gender, NIN, TIN, contacts, next of kin, bank, PFA + RSA PIN,
                  NHF number, state of residence.

Employment        the legal relationship. Which registered entity employs them,
                  contract type, start date, end date, probation end, notice
                  period, salary. A person can have more than one over time.

Assignment        where the work actually goes. Entity or cost centre, project
                  or grant, percentage of effort, department, reporting line,
                  effective from/to.
```

Adebayo then has **one** Person, one Employment with whichever entity legally employs him, and **two** Assignments at (say) 60% GX and 40% Switch. Chinonso, Hope and Shamsu resolve the same way. The "split-service" flag stops being an unresolved warning and becomes two rows with percentages that finance can actually post against.

### 4.2 Effective dating on everything that changes

Cadre, role, entity, salary, reporting line and contract terms all change, and every one of them is evidence in a promotion case, a donor audit or an NICN hearing. Store a history, never an overwrite. The studio's `ProjectBaseModel` — audit fields, immutability, concurrency control — is already built for this and is the correct base class for the whole application.

### 4.3 Access control and audit trail

The prototype's entire security model is a sentence: *"Group-level view restricted to the Office of Folahan Johnson role. Entity leads see their entity only."* That sentence needs to become a permission matrix before you write a view. At minimum five roles — Employee, Line Manager, Entity Lead, HR Administrator, Group Principal — and a rule that says who may read salary, who may read review scores, who may read disciplinary files, and who may read another entity's data. The house guidelines already mandate `LoginRequiredMixin` + `PermissionRequiredMixin` on every class-based view and a `view_security_tests.py` per app. For an HR system that is not bureaucracy, it is the point.

Then log every read of a sensitive record, not just every write. When someone asks who looked at their file, you need an answer.

### 4.4 The group entity

Create Greenswitch Group as a first-class entity. FJ's employment sits there, not in CISD. Group objectives, the cross-subsidy view, cadre framework governance and the analytics rollup belong to it. Entity membership then becomes an assignment attribute rather than an array you live in.

### 4.5 The question underneath all of this

**Are CISD, GX Media House and Switch three separate CAC registrations with three separate employer TINs, PAYE registrations and pension employer codes — or one legal employer with three trading identities?** The prototype allocates people to entities by *department* ("all Communications roles map to GX"), which is an operating rule, not an employment fact. If there is one legal employer, "entity" is a cost centre and the payroll design collapses to something much simpler. If there are three, you need three statutory calendars, three remittance streams and a written intercompany recharge policy. And the prototype already notes a *"future split between Switch Advisory and Switch Technologies pending FJ decision"* — so the entity map is not stable, which is a second reason assignments must be dated rows rather than array membership.

**Nothing else in this document can be costed until that question is answered.**

---

## 5. Tier 1 gaps — live legal exposure

### 5.1 No disciplinary or case management. This is the biggest one.

Nigerian National Industrial Court doctrine is settled and unforgiving: employers must issue a formal written query, convene an investigation or disciplinary panel, keep contemporaneous notes, give the employee a genuine opportunity to respond, and put the decision in writing. Failure to follow *your own employee handbook* is treated as denial of fair hearing and renders a dismissal wrongful, and the court increasingly requires a valid stated reason even where the contract permits termination without cause.

Fifteen modules and not one of them holds a query, a panel record, a grievance, an appeal or a warning letter. Today that record lives in WhatsApp and personal email — which is to say, in a form you cannot produce in court. A case management module with an immutable timeline is worth more to the group than the Skills Matrix, the ATS and the LMS combined.

### 5.2 Probation is a review row, not a process

You have one probation review in the queue ("Blessing Ozoemena — 90 days"). The NICN has held that unilateral extension of a probationary period is unlawful, and that termination on vague or subjective grounds is an unfair labour practice. Probation therefore needs: documented standards set at start, scheduled feedback points, a decision recorded before the end date, and an alert that fires early enough to act. With three CISD interns, two NYSC members and a part-timer on the roster, fixed-term end dates need the same treatment. The Document Vault tracks *organisational* certificates expiring — SCUML, indemnity, CAC returns — but not a single *employment* end date.

### 5.3 The employee record is missing every field payroll and the regulator need

Current fields: role, department, supervisor, engagement type, mode, hire date, qualification, cadre. Missing and mandatory: **TIN** (the Nigeria Tax Administration Act now requires a valid TIN for every taxable person, and HR is where that is collected), NIN, date of birth, gender, personal contact details, next of kin, bank account, **PFA and RSA PIN**, NHF number, salary, contract end date, notice period, and **state of residence**.

### 5.4 State of residence is a real, quantified exposure

Nigerian PAYE follows the *employee*, not the employer: personal income tax is remitted to the State Internal Revenue Service of the employee's state of residence, regardless of where the company is registered. Your roster is nine remote staff and eleven hybrid, with the hub in Gudu, FCT. The prototype records `Remote` / `Hybrid` / `On-site` and nothing else — it cannot tell you which state anyone lives in. If remote staff are resident outside the FCT and everything has been remitted to FCT-IRS, you have misallocated remittances accruing across multiple authorities, with penalties up to ₦500,000 per corporate body for failure to file proper returns. Capturing state of residence is one database column; the exposure it closes is not small.

### 5.5 The statutory calendar has no dates, no owner and no evidence

The Payroll page renders six checkboxes with an `onchange` that fires a toast. What that needs to be is a recurring obligation register per entity, each with a due date, an owner, a status and a filed receipt:

| Obligation | Rate | Deadline |
|---|---|---|
| PAYE remittance | Per NTA 2025 bands | 10th of the following month |
| Pension | 10% employer / 8% employee (3+ employees) | Within 7 days of salary payment; 2% per month penalty |
| NHF | 2.5% of basic | Within one month of deduction; ₦50,000 penalty |
| NSITF (employer only) | 1% of gross | Before the 16th of the succeeding month; 10% penalty |
| ITF | 1% of payroll, if ≥5 staff or ₦50m turnover | Annual return by 1 April |
| NDPC compliance audit return | — | 31 March annually (2025 returns extended to 30 May 2026) |

Note also that the PAYE computation itself changed on 1 January 2026 under the Nigeria Tax Act 2025: six bands from 0% to 25%, the first ₦800,000 at 0%, CRA abolished, and a new rent relief of 20% of annual rent capped at ₦500,000. Your provider will handle the arithmetic. Your system has to hold the inputs and prove the filing happened.

One correction to the Payroll page copy: the NYSC ₦77,000 monthly allowance is paid federally by the NYSC, not by you. Employer top-ups to corps members are yours, and they are taxable. The system should model those as two different things.

### 5.6 NDPA 2023 — the platform itself is a regulated processing activity

An HRIS is the most sensitive dataset the group holds. The Act requires appropriate technical and organisational security measures, a lawful basis, data protection impact assessments for high-risk processing, and — for data controllers of major importance — a designated DPO and an annual Compliance Audit Return by 31 March. The "major importance" threshold is processing the personal data of more than 200 data subjects in six months: your 26 staff do not reach it on their own, but CISD's research respondents and the grievance platforms you build for state governments almost certainly do, at group level.

Build in from day one: a retention schedule per record type, a data subject access export, a breach register, encryption at rest for the document vault, and a DPIA covering the analytics module. Retrofitting these is three times the work.

---

## 6. Tier 2 — the gap that decides whether you build at all

### 6.1 Time and effort allocation

This is the module that is missing, and it is the reason to build rather than buy.

The group's stated group-level objective is *"sustain the cross-subsidy model: commercial revenue funds CISD's nonprofit mission."* You cannot evidence a cross-subsidy you cannot measure. CISD holds an HBS grant running to March 2027. Four people already straddle two entities. GX serves Switch Advisory as an internal client. Every one of those facts is a cost-allocation question, and the prototype's answer is a flag that reads *"cost/time allocation to be defined."*

The donor-audit standard is unambiguous and it is where the risk sits:

- Time charged to a grant must be supported by records of **actual effort**, not budgeted percentages applied after the fact.
- Records must cover **all** activities the employee is paid for, not only the funded portion — someone on three projects documents time across all three.
- The allocation method must be **written down, approved by leadership, and applied consistently**; changing method mid-year is a recognised audit red flag.
- Personnel costs are the **largest category of disallowed costs** in donor audits, and inadequate time records typically mean dollar-for-dollar repayment.

So the requirement is: every person, every month, allocates their time across entities, projects and grants; the manager approves it; the record is immutable and dated; and finance can pull a report that says what proportion of Chinonso Aluma's salary belongs to Switch programmes versus CISD operations. That is a system no per-seat HR SaaS will give you, because it sits at the join of HR, project delivery and grant finance — and it is the module that would let you say, with evidence, that the cross-subsidy is real.

**Do this before you build the ATS.**

### 6.2 The cadre framework is your best asset and it is currently decorative

C1–C8 is well-specified and unusual. But in the prototype it is a chip on a row. Nothing connects to it:

- **No salary bands.** A grade ladder without pay ranges cannot answer "is this offer fair," cannot support a compensation review, and cannot produce a pay-equity report. Attach a band to each rung.
- **No promotion workflow.** Each rung already names its promotion evidence. Turn that into a process: nomination → evidence pack assembled from reviews, training completions and delivery record → FJ Real-World Assessment → HR Analytical Assessment → decision → effective-dated cadre change. Those last two assessment columns exist in your source workbook and are absent from the system.
- **No cadre history.** Someone's grade path is the core of their file.
- **Training does not actually link.** The Training page says tracks "map to the promotion evidence column" — in prose. Make it a real foreign key so completing a track visibly builds a promotion case.

### 6.3 The org chart the data is already telling you about

There is no org chart module, and running the reporting lines by hand surfaces things worth seeing:

- **The C4 rung is empty.** Distribution across 26 people is C1×5, C2×13, C3×3, **C4×0**, C5×2, C6×1, C7×1, C8×1. Seventy percent of the group sits at C1–C2, above them three C3s, then a hole where "Specialist / Manager" should be, then leadership. Your own analytics page spots this — *"C2-heavy with a thin C3–C4 middle: a succession-planning signal"* — and then nothing in fifteen modules acts on it.
- **One supervisor carries six reports, three of them interns** (Job Olaniran, Research & Data). Another carries five, six once Adebayo lands (George Kaduna).
- **One supervisory line is same-grade:** Shamsu Adamu (C2, Switch) reports to Idoko Salihu (C2, CISD) — cross-entity, no grade gap.
- **One reporting line is unresolved:** Chinonso Aluma reports to "Team Lead."
- **Four reporting lines cross entity boundaries**, including the CISD Finance Officer reporting to Switch's Head of Operations.

None of these are errors. They are the normal shape of a 26-person group that grew fast. But a system that models supervisor as a free-text name — which is what the prototype does — can never surface them. Model the reporting line as a foreign key, validate it, and put a chart on the screen.

---

## 7. Tier 3 and Tier 4 — standard features, and the measurement design

### 7.1 Standard features absent

**Onboarding and offboarding orchestration.** The highest-value automation in any small-company HRIS, and entirely missing. Onboarding: contract issued and signed, statutory numbers collected, Google Workspace account, laptop issued against the gadget policy, policy acknowledgements, probation standards set, 30/60/90 check-ins. Offboarding: notice recorded, exit interview, asset return, **access revocation**, final settlement, certificate of service. Note that with the interns and NYSC members you already run several of these a year, and every one currently happens in someone's head.

**Leave has no balances.** Leave rows carry a name, a type, dates and a status. There is no entitlement, no accrual, no balance, no carry-over rule, no half-days and no delegated approver for when the approver is the one on leave. Nigerian statutory minimum is six working days after twelve months' continuous service — you almost certainly grant more, so the entitlement is a policy the system must hold, per contract type, with different rules for interns and corps members. Twelve working days of certified sick leave and twelve weeks of maternity at full pay after six months' service are statutory. The claim that the "Nigerian public holiday calendar auto-applied" is aspirational; public holidays are gazetted, sometimes at a few days' notice, so that calendar needs to be editable data.

**No employee self-service, no notifications, no mobile.** Everything is simulated as "Gmail notice sent." With nine remote staff across states and a hybrid majority, the phone is the primary device and WhatsApp is where your people already are. An approval flow they cannot complete on a phone will not be used.

**No e-signature, no policy acknowledgement.** The vault stores documents; it cannot get one signed or record that someone read the gadget policy. And per §5.1, an acknowledgement record is exactly what a fair-hearing defence rests on.

**Expenses have no policy engine.** Two hard-coded claim rows, no categories, no limits, no approval chain, no receipt capture, no export to accounting — and no link to the project or grant the cost belongs to, which is the same gap as §6.1 in a different suit.

**Analytics is missing the metrics that drive decisions.** Present: retention, review completion, training uptake, goal progress, engagement — five invented bars. Absent: turnover and regretted attrition, tenure distribution, absence rate, time-to-hire, cost per head per entity, span of control, payroll cost as a share of entity revenue, and **gender disaggregation**, which for a development organisation reporting to donors is not optional.

### 7.2 The measurement model will misfire at your size

This is the part of the design I would most want you to revisit, because the arithmetic is fine and the psychology is not.

**Peer scoring at 25% cannot be anonymous in a six-person entity.** GX has six staff, all reporting to one lead. Switch has eight. The research position is blunt: on a team of eight, people can generally work out who wrote what, which undermines candour. A weighted peer *score* in a six-person team is a politics engine, and it will be read as one. Recommendation: keep peer input, make it qualitative and attributed to the manager rather than scored into the total, and only run scored peer assessment where there are at least five credible raters. Best practice is four to six raters who genuinely observe the person's work.

**The 20% "Output score (Asana feed)" is a Goodhart trap.** Task-completion counts reward splitting tickets and punish the person who took the one hard problem. Surface the Asana record as *evidence in front of the manager*, not as an automatically weighted number.

**A single weighted integer implies precision you do not have.** "78 / 100" from four subjective inputs across 26 people invites arguments about three points that mean nothing. Publish four or five bands. Keep the number internal if you must keep it at all.

**Nothing in the model calibrates.** Weighted 360 without a calibration step just averages bias more confidently. A thirty-minute calibration session per cycle — leads walking through behaviour-based versus personality-based judgements against real examples — does more for fairness than any change to the weights.

**Quarterly 360 for everyone is too heavy for 26 people.** The market has moved to continuous check-ins with one formal cycle. Recommendation: lightweight quarterly check-ins, one full cycle a year, plus probation and mid-service reviews on their own schedule.

**eNPS on six respondents is noise.** Your ≥5 threshold protects anonymity, which is right, but at n=6 a single person swings the score by roughly 33 points. Report qualitative themes at entity level and a number only at group level.

### 7.3 What to cut

Fifteen modules is too many for twenty-six people. Cutting is as valuable as adding:

- **Skills Matrix** — a grid of five self-declared skills across a whole entity is high-maintenance and low-decision-value at this size. Fold capability evidence into the cadre file.
- **Recruitment ATS** — you hire perhaps six to ten people a year. A structured scorecard and a shared pipeline board beat a built ATS. Integrate or use a form; do not build.
- **Training / LMS** — track completions and certificates against the cadre evidence; link out to the CPSD library rather than building course delivery.
- **Engagement Surveys as a module** — a form tool plus a written action-planning ritual. The constraint here is anonymity at small n, and no amount of software fixes that.

If AI features are on your mind — and they will be — the low-risk, high-value ones here are drafting review summaries from evidence, a policy Q&A assistant over the handbook, anomaly detection on timesheets, and job description drafting. Avoid candidate ranking, attrition prediction, and sentiment scoring on free-text survey responses from six people; those carry re-identification risk under NDPA, need a DPIA, and are precisely the uses that regulators worldwide — the EU AI Act from August 2026, NYC Local Law 144, the EEOC — classify as high-risk employment decisions.

---

## 8. Delivery reality

### 8.1 People OS is not in the portfolio

`PORTFOLIO_MASTER.md` sets seven projects and 65.5 developer-weeks against 17.5 available weeks to 31 December 2026 — already oversubscribed, with the recommendation to contract four lanes and the warning that *"the way to fail is to hire two and plan for four."* People OS is an eighth project. It has no brief in `briefs/`, no milestone schedule, no shared terms and no budget, while its OKR card reports 33% progress. Either it gets a named lane and a brief like the other seven, or the OKR is retired. Carrying it as an implied commitment is how the twenty-three orphaned CISD branches happened.

### 8.2 Honest sizing

Assuming the house Django stack, one developer, and the architecture in section 4:

| Phase | Scope | Effort |
|---|---|---|
| **Phase 1 — System of record** | Person/Employment/Assignment model, effective dating, RBAC + audit log, org chart, document vault with expiry alerts, leave with a real entitlement engine, employee self-service, notifications, migration from the workbook | **7–9 dev-weeks** |
| **Phase 2 — The differentiator** | Time and effort allocation with approval and grant reporting; cadre bands, promotion workflow and history; case management (query, panel, grievance, appeal); onboarding/offboarding orchestration; probation and contract-expiry tracking | **7–9 dev-weeks** |
| **Phase 3 — Operations** | Payroll provider integration, statutory obligation register, expenses with project coding, reviews and OKR, analytics and NDPA tooling (retention, DSAR export, breach register) | **8–10 dev-weeks** |

**22–28 developer-weeks** for a system you would trust with the group's employment records. Not the three sprints the prototype's phase chips imply.

### 8.3 Build versus buy, with the numbers

Buying, for 30 people: mid-market platforms run roughly $15 PEPM, so about $5,400 a year plus a one-time implementation, with guidance to budget 10–30% above subscription for a small organisation. Nigerian options — SeamlessHR, PaidHR, Bento — price per staff in naira and already carry PAYE, pension, NHF and NSITF compliance, which is the maintenance burden you most want to avoid owning.

On HR value alone, buying wins and it is not close. **Building is only justified by two things**, and both need to be true:

1. **The cross-entity effort allocation and the C1–C8 cadre machinery are genuinely not purchasable.** This is true. No per-seat HRIS will let you allocate one person's month across three entities and a grant, then produce an audit-defensible report from it.
2. **It becomes a product.** Multi-entity Nigerian groups, NGOs with donor-funded personnel costs, and organisations that need NICN-defensible discipline records are a real market, and it is the same replication playbook as Niger GRM → Katsina. If that is the intent, say so in the brief, because it changes the architecture — tenancy, configurability, deployment — from day one.

**My recommendation is hybrid, and it is close to what you have already chosen:**

- **Buy** payroll (provider API — you already decided this, and it is right), e-signature, and the ATS.
- **Build** the system of record, the effort allocation engine, the cadre and promotion machinery, and case management.
- **Integrate** Google Workspace for SSO and identity, Calendar, Drive for the vault, and Asana as a read-only evidence feed rather than a scoring input.

### 8.4 Against the studio standards

The house stack fits this well: Django LTS, server-rendered templates, Bootstrap 5.3, PostgreSQL, `ProjectBaseModel` for audit and immutability, `LoginRequiredMixin` + `PermissionRequiredMixin` on every view, and the mandatory `view_security_tests.py` per app. For an HR system those guidelines stop being ceremony and start being the specification. Two notes:

- The prototype loads **Google Fonts from a CDN**, which `DEVELOPMENT_GUIDELINES` §8 forbids; vendor assets are committed and pinned under a strict CSP. Vendor IBM Plex and Archivo locally.
- The visual language here — IBM Plex / Archivo, dense data UI — is **not** the studio's Cinematic Web Platform system, and that is the correct call for an internal tool. Write it up as a short ADR so the deviation is a decision on the record rather than drift.

### 8.5 The migration is not a copy-paste

The source workbook is already known to contain a hire date of Aug 2004, a duplicated record for Juliana Ali, four mixed-department labels and one unresolved supervisor. Build an import pipeline with validation rules, run it into staging, produce an exception report, and have a named data owner sign off entity by entity before cutover. Then freeze the workbook. Two sources of truth for the staff register is worse than one imperfect one.

### 8.6 Who operates this

The group has one HR person: an HR & Admin Associate at C2, hired April 2026, four months in, covering twenty-six people across three entities. Whatever gets built, that person will run it — plus the statutory calendar, the NDPA obligations, the discipline files and the effort-allocation approvals. That is a genuine capacity question and it is worth answering before scope is set, because a platform that assumes an HR function larger than the one you have will be half-used and half-trusted. Scope the build to the operator you actually have.

---

## 9. Recommended shape

Nine modules instead of fifteen.

| Module | Contents |
|---|---|
| **1. People** | Person, Employment, Assignment. Effective-dated history. Org chart. Full statutory fields. Self-service profile. |
| **2. Time off** | Entitlement engine, balances, accruals, carry-over, editable public holiday calendar, delegated approval. |
| **3. Effort** | Monthly allocation across entity / project / grant. Manager approval. Immutable, dated, exportable for donor audit. *The differentiator.* |
| **4. Cadre** | C1–C8 with salary bands. Promotion workflow with evidence pack. Cadre history. Succession view over the C4 gap. |
| **5. Performance** | Quarterly check-ins, one annual cycle, calibration step, banded outcomes, probation and mid-service reviews. OKRs folded in here. |
| **6. Cases** | Query, panel, grievance, appeal, warning. Immutable timeline. The NICN defence file. |
| **7. Lifecycle** | Onboarding and offboarding orchestration, probation and contract-expiry alerts, policy acknowledgement, asset issue and return. |
| **8. Records** | Document vault with expiry alerts, e-signature integration, retention schedule, DSAR export, breach register. |
| **9. Insight** | Headcount, turnover, tenure, absence, span of control, cadre pyramid, gender split, cost per entity. Statutory obligation register. |

Payroll, ATS and LMS sit outside as integrations. Expenses attach to module 3, because an expense without a project code has the same problem as an hour without one.

---

## 10. Decisions needed from FJ before a line is written

1. **Legal entity structure.** Three employers or one? This determines the payroll design, the statutory calendar, the intercompany recharge policy and half the data model. Nothing can be costed until it is answered.
2. **Adebayo, and the split-service policy in general.** Not just where he lands, but the written, leadership-approved allocation method for every shared person — required by donor audit standards and required by the effort module.
3. **Build, buy or hybrid** — and if build, **is People OS a product or an internal tool?** The answer changes the architecture on day one.
4. **Does People OS get a contractor lane**, a brief and a milestone schedule alongside the other seven projects, or does the OKR get retired?
5. **State of residence for all 26 staff**, collected this month, and a review of where PAYE has actually been remitted. This one does not wait for the platform.
6. **Who is the Data Protection Officer**, and has the group filed its Compliance Audit Return?
7. **Sign-off on the performance model** as revised in §7.2 — peer input unscored, Asana as evidence not weight, banded outcomes, calibration session. Better to change it before the first cycle runs on it than after.

---

## Sources

- [Nigeria Tax Act 2025 — effective 1 January 2026](https://www.safeguardglobal.com/resources/blog/nigeria-tax-act-2025/) · [PAYE bands and CRA abolition](https://cowrywise.com/blog/how-the-new-tax-laws-could-affect-your-salary-savings-and-investments-in-2026/) · [employer compliance and TIN](https://infosteps.com.ng/personal-income-tax-in-nigeria/)
- [Statutory deductions and remittance deadlines](https://smartsmssolutions.com/resources/blog/ng/statutory-deductions-payroll-pension-nhf-emtl-nigeria) · [NSITF and ITF obligations 2026](https://anoorehr.com/blog/nsitf-itf-employer-obligations-2026) · [detailed guide](https://www.myworkpay.com/blogs/statutory-deductions-in-nigeria-a-comprehensive-overview-and-detailed-guide)
- [PAYE for remote employees across states](https://smartsmssolutions.com/resources/blog/ng/paye-remote-employees-different-states-nigeria) · [multi-state PAYE compliance](https://blog.myeazipay.com/2026/07/06/multi-state-paye-compliance-nigeria/)
- [Nigeria Data Protection Act 2023 obligations](https://securiti.ai/overview-of-nigeria-data-protection-act/) · [GAID 2025 highlights](https://www.mondaq.com/nigeria/privacy-protection/1618278/key-highlights-of-the-nigeria-data-protection-act-general-application-and-implementation-directive-2025) · [audit filing deadline extension](https://nigeriadataprotection.com/ndpc-extends-2025-data-audit-filing-deadline-what-your-business-needs-to-know/)
- [Probation rules and NICN rulings 2026](https://anoorehr.com/blog/nigeria-probation-period-rules-2026) · [NICN rulings every SME must know](https://efficentra.com/3-nigerian-industrial-court-nicn-rulings-your-nigerian-sme-must-know/) · [termination — legal considerations](https://globallawexperts.com/termination-of-employment-in-nigeria-legal-considerations-for-employers/)
- [Leave entitlement rules 2026](https://smartsmssolutions.com/resources/blog/ng/ng05-s07-leave-entitlement-rules-nigeria-employers-2026) · [Nigeria leave laws](https://vacationtracker.io/leave-laws/africa/nigeria/)
- [NYSC allowance ₦77,000](https://guardian.ng/life/nysc-begins-payment-of-%E2%82%A677000-allowance-to-corps-members-gain-reactions/)
- [Time and effort reporting requirements](https://www.smartgrantsolutions.com/time-and-effort-reporting-2026/) · [disallowed personnel costs](https://grantmetric.com/grant-management/federal-grant-time-effort-reporting) · [NGO shared cost allocation](https://abvius.org/en/articles/ngo-shared-cost-allocation-multi-donor-compliance)
- [Multi-entity HRIS requirements](https://www.talenta.co/en/blog/enterprise-hris-multi-entity/) · [multi-company HR](https://dataon.com/en-id/blog/what-is-multi-company-hr/)
- [BambooHR vs HiBob vs Personio module comparison](https://treegarden.io/blog/bamboohr-vs-hibob-2026/) · [HiBob vs Personio vs Workday](https://www.hibob.com/blog/hibob-vs-personio-vs-workday/)
- [SeamlessHR module suite](https://seamlesshr.com/blog/top-5-hr-software-in-nigeria-in-2026/) · [Nigerian payroll platforms compared](https://www.paidhr.com/blog/best-payroll-processing-systems)
- [HR software cost per employee 2026](https://www.compono.com/articles/hr-software-cost-per-employee-2026) · [TCO breakdown](https://hrtechsaas.com/blog/hr-software-pricing/) · [custom vs off-the-shelf](https://datasofttechnologies.com/blog/custom-hrms-vs-off-the-shelf-hr-software-a-build-vs-buy-guide-for-smes-in-2026)
- [360 feedback best practices and pitfalls](https://decisionwise.com/resources/articles/360-feedback-best-practices/) · [anonymity in small teams](https://www.tinyteam.io/blog/360-feedback-questions) · [rater bias and calibration](https://www.charthop.com/resources/360-review-pitfalls)
- [EU AI Act compliance for HRIS](https://www.outsail.co/post/eu-ai-act-compliance-for-hris) · [agentic AI in HR 2026](https://www.valuex2.com/agentic-ai-hr-systems-guide-2026/)

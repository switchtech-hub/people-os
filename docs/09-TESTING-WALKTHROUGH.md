# Testing walkthrough

Everything built so far, in the order it makes sense to try it. About twenty
minutes end to end.

The point of this document is not to confirm the code works — the test suite
does that, 732 times, on every push. The point is for a human to decide whether
it does the **right** thing, which no test can tell you.

Write down anything that made you hesitate. Hesitation is the finding.

---

## Setting up

```bash
cd ~/Projects/greenswitch-people-os
source .venv/bin/activate
python manage.py migrate
python manage.py seed_demo --reset
```

`seed_demo` builds sixteen invented people across the three employers, with a
reporting chain, one person split across two entities, four deliberate
data-quality faults and a change request already waiting. It refuses to run
unless `DEBUG` is on.

Then start the server and open <http://localhost:8077/>.

### Accounts

`seed_demo` prints the credentials it created, including the password it
generated. Use those. Nothing is committed to the repository — set the
`DEMO_PASSWORD` environment variable, or pass `--password`, if you would
rather choose your own.

| Sign in as | Role | What they are for |
|---|---|---|
| `director@demo.test` | Executive Director | Sees the whole group |
| `hr@demo.test` | HR | The register, approvals, data quality |
| `finance@demo.test` | Finance | Pay and employment, no personal files |
| `lead@demo.test` | Team Lead | Six direct reports and nobody else |
| `employee@demo.test` | Employee | Their own record only |
| `norole@demo.test` | *(none)* | Every page must refuse this one |
| `admin@demo.test` | Superuser | `/admin/` only |

---

## 1. Signing in, and being locked out  ·  2 min

1. Sign in as `hr@demo.test`. You land on the dashboard.
2. Sign out. Sign in again with a **deliberately wrong password, five times.**

   The fifth attempt should refuse you and keep refusing — **including when you
   then type the correct password.** That is the point of a lockout: an attacker
   who guesses right on the sixth try still does not get in.

3. **Look at what it locked.** It locks the combination of *this email* and
   *this address*, not the email alone. Ask yourself whether that is what you
   want: locking on email alone would let anyone lock out any colleague by
   typing their address wrongly five times.

To clear the lock: `python manage.py axes_reset`.

---

## 2. The register, as HR  ·  3 min

Sign in as `hr@demo.test`.

1. **People** — sixteen people. Open **Adaeze Okonkwo**.
2. On her record you should see her employment, her assignment, her contact
   details and her next of kin.
3. **Judge the record, not the code.** Is anything here you would not want a
   colleague in HR to see? Is anything missing that Phibi asks for every week?

---

## 3. One person, two entities  ·  2 min

1. Open **Ifeoma Nwosu**. She is assigned to CISD at 60% and Switch at 40%.
2. Go to **Org chart**. She appears twice, once per entity, with the split shown.
3. **This is the thing the prototype could not do.** It kept two copies of a
   split person in two lists, and the copies drifted. Here she is one person, so
   her record, the chart and the allocation always agree.
4. Try to break it: as HR, edit her assignments to 60% and 50%. It must refuse —
   concurrent shares have to total 100.

---

## 4. The reporting-structure report  ·  3 min

**Reporting structure** in the sidebar. Seven exceptions, none of them errors:

| What you should see | Why it is there |
|---|---|
| Adaeze Okonkwo — no reporting line | Somebody has to be at the top. Confirm it is her. |
| Three people reporting across an entity boundary | Legitimate here, but somebody decided it |
| Adaeze with 7 reports, Tunde with 6 | More than five is worth a look, not a rule |
| Yakubu Musa — not assigned anywhere | On the register, invisible on the chart |

**This is the payoff for storing the supervisor as a link rather than a name.**
A spreadsheet holding "Team Lead" in a cell can never produce this list.

Ask yourself: is a span of five the right threshold for us, or is it wrong for a
group this size?

---

## 5. Self-service and approval  ·  4 min

The part employees touch most, so it is the part worth judging hardest.

1. Sign in as `employee@demo.test` (Amara Eze).
2. **My record** — she sees herself. Change her phone number.
3. **Her record does not change.** It says the change is waiting for HR.
   Deliberate: HR confirmed employees may update certain fields *subject to HR
   approval*, and that is a queue with a state machine, not an editable form.
4. Sign in as `hr@demo.test` → **Change requests**. You see old value and new
   value side by side. Approve one; reject the other and give a reason.
5. Back as the employee, the approved change is on her record and the rejected
   one shows the reason.

**Judge this:** is the approval step right for a phone number, or only for a
bank account? It is currently the same for all three. That is a policy choice
and Phibi's to make.

---

## 6. Who can see whom  ·  4 min

The most important section. **Do not skip it.**

Sign in as each account and try to reach the same page.

| Page | director | hr | finance | lead | employee | norole |
|---|---|---|---|---|---|---|
| Dashboard | 200 | 200 | 200 | 200 | 200 | **403** |
| Register | 200 | 200 | 200 | 200 | 200 | **403** |
| My record | 200 | 200 | 200 | 200 | 200 | **403** |
| Amara Eze's record | 200 | 200 | **404** | **404** | 200 | 403 |
| Ngozi Achebe's record | 200 | 200 | **404** | 200 | **404** | 403 |
| Kelechi Umeh (GX) | 200 | 200 | **404** | **404** | **404** | 403 |
| Org chart | 200 | 200 | 200 | 200 | 200 | **403** |
| Reporting structure | 200 | 200 | 403 | 403 | 403 | 403 |
| Add someone | **403** | 200 | 403 | 403 | 403 | 403 |
| Access log | 200 | 200 | 403 | 403 | 403 | 403 |

Two things to notice.

**404, not 403, for someone else's record.** Sign in as the employee and paste
another person's URL. You get 404 — the same answer as a record that does not
exist. A 403 would tell you the person exists, and for a personal file that is
itself a disclosure.

**The Executive Director cannot add people.** He sees everything and creates
nothing. If that is wrong, say so — it is one line in the role table.

**And the interesting one: Finance.** Sign in as `finance@demo.test`. You get
your own record and nothing else — the register holds exactly one row. Finance
holds the permission to see pay, but its scope stops at itself, so it reaches no
salary but its own. That is deliberate: the only route to a salary today runs
through the personal record, and Finance has no business in personal files. Pay
arrives properly in Stage 9 as a payroll view — a name and a figure, not a
record.

**Judge whether that is right.** Finance cannot currently reconcile a payroll
against this system at all. If that blocks Victory before Stage 9, say so and it
moves up the roadmap.

---

## 7. The access log  ·  2 min

As `hr@demo.test`, open several people's records, then go to **Access log**.

Every read is there, with who, what and when. The log is append-only: there is
no edit or delete path, including in the admin.

**Judge this:** when somebody is dismissed and claims their file was tampered
with, is this enough to answer them?

---

## 8. The importer  ·  2 min

```bash
python manage.py import_roster roster-data/roster-2026-09-10.csv
```

Dry run by default; it changes nothing without `--apply`. It reports rather than
repairs — every conflict is either a blocker (row not imported) or a review
(imported, flagged), and none is guessed, because several of them are HR
decisions rather than data cleaning.

`--report exceptions.csv` writes the spreadsheet Phibi signs off entity by
entity.

---

## What to do with what you find

Anything that made you hesitate goes on the list, whether or not it is a bug. A
question you had to stop and think about is worth more than a broken button.

Roadmap corrections go into `docs/02-ROADMAP.md` as edits, not into a chat
message that gets lost.

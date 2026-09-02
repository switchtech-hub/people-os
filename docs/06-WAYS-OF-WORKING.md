# 06 — Ways of working

---

## The rhythm

| When | What | With |
|---|---|---|
| Every working day, by 09:30 WAT | Written stand-up in the team channel. Three lines: what you finished yesterday, what you are doing today, what is blocking you. Three lines is enough | Team channel |
| Every step | Pull request, reviewed and merged before the next step starts | Funso |
| Every stage | 30-minute live demo against the stage goal. The next stage is specified in detail | Funso |
| Stages 2, 4, 5, 6, 7, 8, 9 | 45-minute HR review. Phibi drives on staging | Phibi + Funso |

**Say you are blocked on the day you are blocked.** A blocker raised in the morning
stand-up costs an hour. The same blocker raised on Friday costs a week. Nobody has ever
been criticised here for saying "I do not know how to do this."

---

## Branches, commits, pull requests

Per `DEVELOPMENT_GUIDELINES.md` §26, with the People OS ticket prefix `POS`.

```
Branch      feature/POS-2.3-assignment
            bugfix/POS-2.3-fix-percentage-validation

Commit      feat(people): add assignment percentage validation

            Concurrent assignments must sum to 100 so that finance can
            allocate salary cost across entities without a manual step.

            Refs: POS-2.3
```

Types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `perf`, `ci`.

**Pull requests**
- One roadmap step. Never two
- Under 400 lines of diff excluding migrations and tests. If it is bigger, the step was
  too big — say so and we will split the next one
- Fill in the template completely. `docs/03-DEFINITION-OF-DONE.md` pasted and ticked
- Screenshots for anything with a screen
- One approval, and green CI, before merge
- Never push to `main`. Never force-push a shared branch

**A gap you should know about.** GitHub branch protection and rulesets require a paid
plan on private repositories, and this repository is on the free tier. So `main` is
*not* server-enforced: nothing on GitHub will physically stop a direct push.

What guards it instead:

- the `no-commit-to-branch` pre-commit hook, which refuses a local commit on `main` -
  this is why `pre-commit install` is not optional
- CI still runs on every pull request, so a broken change is still visible
- convention, and the fact that the tech lead reads the commit log

If we upgrade the plan, enabling protection is a five-minute job and should be done the
same day. Until then, treat "never push to `main`" as a rule you keep rather than one
the tooling keeps for you.

---

## Working with AI assistance

You will use AI to write much of this code. That is expected and fine. `CLAUDE.md` is
the contract; here is how to hold up your end.

**You are the author.** When it is merged, it is your code. "The AI wrote it" explains
nothing in a review and is not a defence for a bug. Read every line before you commit it.

**Give it the step, not the project.** Paste the roadmap step. Do not paste the roadmap.
A model given the whole plan will help you build three stages at once, and you will not
be able to review any of it.

**Make it restate the acceptance criteria before it writes code.** This single habit
catches most misunderstandings while they are still free.

**Watch for the four failure modes.**

| Failure | What it looks like | What you do |
|---|---|---|
| Scope creep | "I also improved..." | Revert the extra. Note it in "Noticed, not done" |
| Confident invention | An HR rule you never gave it — a probation length, an accrual rate | Delete it. Ask Phibi. **Never let a business rule enter this system from a model's guess** |
| Test theatre | Tests that assert the implementation, or `assert True` | Rewrite. Ask what behaviour would break if the code were wrong |
| Silent completion | "Done" when a criterion is unmet | Check every box yourself before you believe it |

**Never let it edit the guardrails.** `scripts/guardrails.py`, `ci.yml` and
`.pre-commit-config.yaml` are not touched during feature work. If a check is wrong,
that is its own PR, reviewed by Funso.

**When it is stuck, stop asking it.** Two failed attempts at the same error means the
problem is not in the code you are looking at. Ask Funso. An hour of his time beats a
day of regenerating.

---

## Asking questions

| Question | Ask |
|---|---|
| How should this be built? Am I allowed to? Is this the right model? | Funso |
| What does HR actually do? What is the policy? What does this field mean? | Phibi |
| Should we build this at all? What does it cost? Entity structure? | Funso, who takes it to Folahan |

**Never invent a business rule.** Leave entitlements, probation lengths, notice periods,
approval chains, cadre criteria — these are facts about the organisation, not design
decisions. A sensible-sounding default that is wrong will be discovered a year later,
in a payslip or a tribunal.

---

## What "done" means for the project

Not "the code is written". A stage is done when Phibi can do her actual job on it, in
staging, without asking you how. That is the bar, and it is the reason for the HR
review milestones.

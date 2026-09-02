# 07 — Getting started

Welcome. This document takes you from a new laptop to your first merged pull request.

Work through it in order. It is written to be followed literally.

---

## Day 1 — Read and set up

### 1. Read, in this order (about 2 hours)

| Document | Why |
|---|---|
| `docs/00-VISION.md` | What we are building and what we are deliberately not building |
| `CLAUDE.md` | The rules. Read it even though it is addressed to your AI assistant |
| `docs/01-ARCHITECTURE.md` | The data model. Especially §2, the three-layer person model |
| `docs/02-ROADMAP.md`, Stage 0 and Stage 1 only | Your first few weeks |
| `docs/03-DEFINITION-OF-DONE.md` | The gate. You will use this every day |

Do not read the whole roadmap. Stages 5 to 11 are sketches and will be rewritten
before you get there.

Then skim `DEVELOPMENT_GUIDELINES.md` in `Festorah/studio-build-standards` — sections
2, 4, 5, 11 and 19. That is the house standard and it is the authority.

**Write down every question as you read.** Bring the list to your first session with
Funso. Questions at this stage are cheap and expected; the same question in week six
means a week of rework.

### 2. Set up the machine

```bash
# Python 3.12 exactly — not 3.13, not 3.14
python3.12 --version

git clone git@github.com:Festorah/greenswitch-people-os.git
cd greenswitch-people-os

python3.12 -m venv .venv
source .venv/bin/activate

make install
pre-commit install          # do not skip this
```

You will also need: Docker Desktop, PostgreSQL client tools, and access to the team
channel, the staging environment, and this repository.

### 3. Prove the toolchain works

```bash
make up          # postgres in docker
make migrate
make run         # http://localhost:8000
make check       # everything CI runs
```

If `make check` does not pass on a clean checkout, stop and tell Funso. Do not start
work on a red baseline.

---

## Day 2 — Understand what you are replacing

### 1. Open the prototype

`docs/reference/prototype-v0.3.html` — open it in a browser. It is a static demo with
no backend, but it is the clearest picture of what the Group has in mind. Click every
screen.

As you click, notice what it does **not** do: nothing is saved, there is no login, and
the same person appears twice if they work across two entities. Those are the problems
`docs/01-ARCHITECTURE.md` exists to solve.

### 2. Read the HR requirements report

`docs/reference/hr-requirements-report.pdf`. This is Phibi's own specification of what
HR needs. Where it disagrees with `docs/01-ARCHITECTURE.md`, the architecture wins —
but the report tells you what the work actually is, in HR's language.

### 3. Skim the gap analysis

`docs/reference/gap-analysis.md`. Longer, and background rather than specification. Read
sections 4, 5 and 6 — the architecture, the legal exposure, and the reasoning.

### 4. Meet Phibi

Half an hour, no agenda beyond: *how do you do this today?* Leave requests, a new hire,
a leaving intern, a contract that needs renewing. Take notes.

You are building a system for one specific person to operate. Meet her before you build
it, not at the first review.

---

## Day 3 onward — Start Stage 0

Stage 0 is paired with Funso. Do not do it alone. It sets up everything that keeps the
rest of the project honest, and it is the one stage where getting it wrong is expensive
to undo — `AUTH_USER_MODEL` in particular cannot be changed after the first migration
without rebuilding the database.

### The loop, every step

```
1. Read the step in docs/02-ROADMAP.md, in full.
2. Create the branch it names.
3. Restate the acceptance criteria to your AI assistant and confirm the file list.
4. Write the failing test first where practical.
5. Implement the smallest thing that satisfies the criteria.
6. make check   — fix everything. Never disable a check.
7. Run the step's "Verify locally yourself" script by hand, in a browser,
   logged in as at least two roles, with Django Debug Toolbar open.
8. Open the PR. Paste the Definition of Done. Tick it honestly.
9. Stop. Do not start the next step.
```

---

## Your first week, day by day

| Day | What |
|---|---|
| 1 | Read. Set up. Bring your question list to Funso |
| 2 | Prototype, HR report, meet Phibi |
| 3 | Step 0.1 with Funso — skeleton |
| 4 | Step 0.2 with Funso — guardrails, and break each one to prove it works |
| 5 | Step 0.3 — `lib/` foundations. First solo PR |

By the end of week one you will have merged one pull request. That is the goal — not
volume, but one step done to the standard, so we both know what the standard feels like.

---

## Things worth knowing early

**Ask early, ask often.** There is no expectation that you know this stack. There is an
expectation that you say so on the day rather than the week after.

**The daily stand-up is three lines.** It is not a status report and it is not a
performance. Yesterday, today, blocked.

**You will use AI heavily, and you are still the author.** Read every line before you
commit it. If you cannot explain it in review, do not commit it.

**Never invent an HR rule.** If the roadmap does not say how long probation lasts or
how leave accrues, that is a question for Phibi, not a default for you to choose.

**Slow is fine. Silent is not.** A step taking twice its estimate is normal. A step
taking twice its estimate that nobody hears about until the stage review is the problem.

---

## Access you should have

Ask Funso if any of these is missing:

- [ ] GitHub — `Festorah/greenswitch-people-os`, write access
- [ ] GitHub — `Festorah/studio-build-standards`, read access
- [ ] Team channel
- [ ] Railway staging
- [ ] Sentry
- [ ] A calendar invite to the weekly session with Funso
- [ ] An introduction to Phibi

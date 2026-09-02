# Greenswitch People OS

The Greenswitch Group's internal HR platform. Django, server-rendered, PostgreSQL.
Built and operated in-house for CISD, GX Media House and Switch.

**Status:** Stage 0 complete and provided — skeleton, base models, effective dating,
entity scoping, user model, guardrails and CI. 68 tests, 100% coverage.
Next: Step 0.D, staging deployment.

---

## Start here

If you are new to this repository, read these four documents in order. It takes about
an hour and it is not optional.

| # | Document | What it gives you |
|---|----------|-------------------|
| 1 | [docs/00-VISION.md](docs/00-VISION.md) | What we are building and why, and what we are deliberately not building |
| 2 | [docs/07-GETTING-STARTED.md](docs/07-GETTING-STARTED.md) | Machine setup, first run, your first three days |
| 3 | [docs/02-ROADMAP.md](docs/02-ROADMAP.md) | Every stage and every step, in order. This is your work queue |
| 4 | [docs/03-DEFINITION-OF-DONE.md](docs/03-DEFINITION-OF-DONE.md) | The gate every step must pass before you open a pull request |

Then keep these open while you work:

- [CLAUDE.md](CLAUDE.md) — the rules your AI assistant must follow. Read it yourself too.
- [docs/01-ARCHITECTURE.md](docs/01-ARCHITECTURE.md) — the data model and why it is shaped this way
- [docs/04-TESTING.md](docs/04-TESTING.md) — what to test and how
- [docs/05-SECURITY-AND-DATA-PROTECTION.md](docs/05-SECURITY-AND-DATA-PROTECTION.md) — the baseline, and the NDPA obligations
- [docs/06-WAYS-OF-WORKING.md](docs/06-WAYS-OF-WORKING.md) — branches, PRs, milestones, who you report to

## The house standard

This repository sits under the studio engineering standard in
`Festorah/studio-build-standards` → `DEVELOPMENT_GUIDELINES.md`. That document is the
authority on Django structure, models, views, tests, settings and code style.

Everything in `docs/` here is **additional** and **People OS specific**. Where the two
disagree, `DEVELOPMENT_GUIDELINES.md` wins, and you raise the conflict rather than
choosing for yourself.

## Quick commands

```bash
make install     # install dependencies and the pre-commit hooks
make up          # start postgres in docker
make migrate     # apply migrations
make run         # run the development server
make test        # run the test suite
make check       # run every gate CI runs — do this before every push
```

## Who to ask

| Question | Person |
|----------|--------|
| Anything technical, architectural, or "am I allowed to" | Funso (tech lead) |
| Anything about what HR actually does, policy, or field meaning | Phibi (HR) |
| Anything that changes scope, cost, or the entity structure | Funso, who takes it to Folahan |

Never guess at an HR rule. Ask.

## Reference material

`docs/reference/` holds the inputs this project came from — the v0.3 prototype, the HR
functional requirements report, and the gap analysis. They are **background, not
specification**. The specification is `docs/01-ARCHITECTURE.md` and `docs/02-ROADMAP.md`.
Where reference material and the specification disagree, the specification wins.

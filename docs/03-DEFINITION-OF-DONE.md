# 03 — Definition of Done

A step is done when every box below is ticked **honestly**. Paste this into the pull
request and tick it there.

If you cannot tick a box, the step is not done. Say which box and why. Do not tick a box
you have not verified — CI runs most of these anyway, so it is both dishonest and futile.

---

## The step

- [ ] The step's acceptance criteria are each ticked individually in the PR
- [ ] Nothing outside the step's **Files you will touch** list was modified
- [ ] The next step has not been started in this branch
- [ ] Anything noticed but not fixed is listed under "Noticed, not done"

## Automated gates

- [ ] `make check` passes locally
- [ ] CI is green on the pull request
- [ ] Coverage has not decreased. Overall ≥ 80%; `peopleos/lib/` at 100%
- [ ] No check was disabled, skipped, `# noqa`'d or weakened to get here

## Tests

- [ ] Every new view has an entry in the app's `view_security_tests.py`, covering one
      permitted role and at least one denied role
- [ ] Every new list view has an `assertNumQueries` test proving the query count does
      not grow with row count
- [ ] Every new effective-dated model has an as-of test covering the boundaries:
      the day a period opens, the day it closes, and a date in a gap
- [ ] Tests describe behaviour from the acceptance criteria, not the implementation

## Data and models

- [ ] Every new model inherits `ProjectBaseModel`
- [ ] Every new field has `verbose_name`; every FK and M2M has `related_name`
- [ ] Migrations are generated, read by you, and committed
- [ ] `DBMODEL_CHANGES.md` updated in the same commit as the migration
- [ ] No destructive migration — no column drop without a prior release
- [ ] No real employee data in factories, fixtures or test files

## Security and privacy

- [ ] Every new view has `LoginRequiredMixin`, `PermissionRequiredMixin` and
      `permission_required`, and does **not** set `raise_exception`
- [ ] Every new view is entity-scoped, and `get_object()` is scoped, not only
      `get_queryset()`
- [ ] Cross-entity access by primary key returns 404, not 403 — we do not leak existence
- [ ] No personal data is written to any log
- [ ] No secrets, no `.env`, no credentials in the diff
- [ ] Any new document or file upload is validated server-side and served privately

## Manual verification

- [ ] You ran the step's **Verify locally yourself** script by hand, in a browser
- [ ] You logged in as at least two different roles and confirmed both the allowed and
      the denied path
- [ ] Django Debug Toolbar was open while you did it, and you looked at the query count

## The pull request

- [ ] Title follows conventional commits: `feat(people): add employment record`
- [ ] Description names the roadmap step
- [ ] Screenshots attached for anything with a screen
- [ ] Evidence the step asked for is attached
- [ ] Under 400 lines of diff, excluding migrations and tests. If it is larger, the step
      was too big — say so, so we can split the next one

---

## The honesty clause

The hardest failure mode on an AI-assisted project is not bad code. It is a step
reported as complete that is 90% complete, because the last 10% was tedious and the
summary sounded finished.

Saying "steps 4.1 and 4.2 are done, 4.3 is half done and here is what is missing" is
always the right answer. It is never held against you. Discovering it in review is
much worse for everyone, and discovering it in production is worse still.

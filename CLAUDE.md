# CLAUDE.md — operating rules for AI assistance on People OS

This file governs every AI-assisted change in this repository. It is not advice.
If you are an AI assistant working here, these rules bind you. If you are a human,
read it anyway — it is also how we work.

**The short version: you implement exactly one roadmap step at a time, you write the
tests, and you never widen the scope on your own initiative.**

---

## 1. Before you write a single line

Read, in this order, and do not skip:

1. `docs/02-ROADMAP.md` — find the step you have been asked to do. Read the whole step.
2. `docs/01-ARCHITECTURE.md` — the data model. Never invent a model that is not in it.
3. `docs/03-DEFINITION-OF-DONE.md` — the gate you must pass.
4. The `DEVELOPMENT_GUIDELINES.md` sections relevant to what you are about to touch.

If the step you were given is not written in `docs/02-ROADMAP.md`, **stop and say so**.
Do not infer it. Do not do "the obvious next thing".

---

## 2. The prime directive

> One roadmap step. One branch. One pull request. Nothing else in that branch.

Concretely:

- You may only create or modify files the step's **Files you will touch** list allows.
- If you believe the step requires touching a file outside that list, stop and ask.
  Do not touch it and mention it afterwards.
- If you finish the step and notice something else that should be fixed, **write it
  down in the PR description under "Noticed, not done"**. Do not fix it.
- Never begin the next step in the same branch, even if it is small, even if it is
  related, even if it would be faster.

Scope creep is the single most common way AI-assisted work becomes unreviewable. A
400-line PR that does exactly one thing is reviewable. A 400-line PR that does one
thing plus four small improvements is not.

---

## 3. Hard rules

Each rule below is enforced by an automated check. The check is named so you know
you cannot talk your way past it — `make check` will fail and CI will fail.

### Models

- **Every business model inherits `ProjectBaseModel`** from `peopleos.lib.models`.
  Never `models.Model` directly.
  *Enforced by:* `scripts/guardrails.py::check_models_inherit_base`
- **Every field has an explicit `verbose_name`.** Every FK and M2M has `related_name`.
  *Enforced by:* `scripts/guardrails.py::check_field_conventions`
- **Never delete data.** Business records are deactivated or superseded, never removed.
  `can_be_deleted()` returns `False` unless the architecture document says otherwise.
- **Anything that changes over time is effective-dated**, not overwritten. See
  `docs/01-ARCHITECTURE.md` §3. Salary, cadre, role, entity and reporting line all
  change, and every one of them is evidence in a promotion, an audit or a tribunal.
- **Update `DBMODEL_CHANGES.md`** in the same commit as any migration.
  *Enforced by:* `scripts/guardrails.py::check_dbmodel_changes_updated`

### Views

- **Every class-based view has `LoginRequiredMixin` and `PermissionRequiredMixin`**
  and declares `permission_required`.
  *Enforced by:* `scripts/guardrails.py::check_view_mixins`
- **Do not set `raise_exception`.** Django already returns 403 to a signed-in user
  who lacks the permission. All `raise_exception` changes is what an *anonymous*
  visitor gets — a bare 403 instead of being sent to the sign-in page. If a view
  genuinely needs it, justify it with a `# raise-exception-approved: <reason>`
  comment inside the class.
  *Enforced by:* `scripts/guardrails.py::check_view_mixins`
- **Every view is entity-scoped.** Use `EntityScopedMixin`. A user must never see a
  record belonging to an entity they are not assigned to, including through a
  `pk` in the URL. This is the most likely security bug in this codebase.
  *Enforced by:* `scripts/guardrails.py::check_view_mixins` + security tests
- **Every list view's `get_queryset()` uses `select_related()` / `prefetch_related()`
  for everything the template touches.**
  *Enforced by:* `scripts/guardrails.py::check_list_view_queryset` and by
  `assertNumQueries` in the view tests. N+1 queries fail the build, they are not
  a code review opinion.
- **No business logic in views.** Views orchestrate; models and `services.py` decide.

### Tests

- **No step is complete without tests.** Coverage floor is 80% overall and 100% for
  `peopleos/lib/`. *Enforced by:* `.coveragerc` `fail_under` and CI.
- **Every view has an entry in the app's `view_security_tests.py`**, testing both the
  permitted role and at least one denied role.
  *Enforced by:* `scripts/guardrails.py::check_security_tests_exist`
- **Every list view has a query-count test.** Create at least 5 objects, assert the
  query count does not grow with the number of objects.
- Do not write a test that asserts the code does what the code does. Test the
  behaviour described in the step's acceptance criteria.

### Security and data

- **No secrets in the repository, ever.** No API keys, no passwords, no `.env` file,
  no real employee data in fixtures or factories.
  *Enforced by:* `detect-secrets` in pre-commit, plus
  `scripts/guardrails.py::check_no_real_person_data`
- **No raw SQL.** Use the ORM. If you genuinely need raw SQL, stop and ask Funso.
  *Enforced by:* `scripts/guardrails.py::check_no_raw_sql`
- **`DEBUG` and `SECRET_KEY` never have defaults in settings.** They come from the
  environment and the app refuses to start without them.
  *Enforced by:* `scripts/guardrails.py::check_settings_no_unsafe_defaults`
- **No `|safe` in templates** on anything a user can influence.
  *Enforced by:* `scripts/guardrails.py::check_no_unsafe_template_filter`
- **No CDN assets.** Bootstrap, fonts and every other vendor asset are committed to
  `peopleos/static/vendor/` and pinned. We run a strict Content-Security-Policy.
  *Enforced by:* `scripts/guardrails.py::check_no_cdn_references`
- Personal data is the whole point of this system. Read
  `docs/05-SECURITY-AND-DATA-PROTECTION.md` before touching anything that stores,
  exports or logs a field about a person. **Never log personal data.**

### Code style

- Line length 120. `black`, `isort`, `flake8`, `bandit` via pre-commit. Non-negotiable.
- Type hints on every function signature you write.
- `getLogger` from `peopleos.lib.log`, never `print()`.

---

## 4. The loop you follow for every step

```
1.  Read the step in docs/02-ROADMAP.md, in full.
2.  Restate the acceptance criteria back to the human, as a checklist,
    and confirm the files you intend to touch. Wait for confirmation.
3.  Write the failing test first, where practical.
4.  Implement the smallest thing that satisfies the acceptance criteria.
5.  Run `make check`. Fix everything it reports. Do not disable a check.
6.  Run the step's "Verify locally yourself" script by hand, in the browser.
7.  Open the PR using the template. Tick every acceptance criterion and
    paste the evidence the step asks for.
8.  Stop. Do not start the next step.
```

Step 2 is not a formality. Restating the criteria is how we catch a
misunderstanding before there is code to throw away.

---

## 5. Things you must never do

- Never disable, skip, `# noqa`, `# type: ignore`, `--no-verify`, or weaken a check
  to make a build pass. If a check is wrong, say so and leave it failing.
- Never mark a test `@pytest.mark.skip` or `xfail` to get green.
- Never lower `fail_under` in `.coveragerc`.
- Never edit `.github/workflows/ci.yml`, `.pre-commit-config.yaml`, or
  `scripts/guardrails.py` as part of a feature step. Changes to the guardrails are
  their own PR, reviewed by Funso, and never bundled with the work they would let through.
- Never invent an HR rule. Leave entitlements, probation lengths, notice periods,
  cadre criteria and approval chains are **facts about the business** that come from
  Phibi. If the roadmap does not state the rule, ask. Do not choose a sensible default.
- Never add a dependency without asking. New packages are an architecture decision.
- Never write a migration by hand. Generate it, read it, and commit it.
- Never seed the database with real staff names. Use factories.
- Never push to `main`. Never force-push a shared branch.

---

## 6. When the roadmap is wrong

It will be, somewhere. That is expected and it is useful information.

Do not silently work around it. Do not implement your own better idea. Say:

> "Step 4.2 says X. I think that is wrong because Y. I have not written any code.
> Do you want me to (a) do it as written, (b) do Z instead, or (c) wait?"

Then wait. A half day waiting for an answer costs less than a week of work built on
the wrong model.

---

## 7. Definition of done

A step is done when every box in `docs/03-DEFINITION-OF-DONE.md` is ticked, honestly.

If you cannot tick a box, the step is not done. Say which box and why. Reporting a
step as complete when a box is unticked is the one thing that will lose trust fastest,
and it is trivially detected — CI runs the same checks.

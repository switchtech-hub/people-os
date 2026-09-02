# 04 — Testing

`DEVELOPMENT_GUIDELINES.md` §11 is the house standard: pytest, pytest-django,
factory-boy, django-webtest, pytest-cov, a factory for every model, a
`view_security_tests.py` for every app, 80% coverage overall and 100% for `lib/`.

This document adds what is specific to People OS.

---

## The four tests that matter most here

Most bugs in a system like this fall into four shapes. Each has a required test.

### 1. Permission tests — every view, every role

An HR system that shows the wrong person's salary is a serious incident, not a bug.

```python
class TestPersonViewPermissions(WebTest):
    def test_employee_cannot_view_another_person(self):
        other = PersonFactory()
        user = UserFactory(role=EMPLOYEE)
        response = self.app.get(
            reverse("people.PersonDetailView", args=[other.pk]),
            user=user, expect_errors=True,
        )
        self.assertEqual(response.status_code, 404)   # 404, not 403

    def test_team_lead_cannot_see_salary(self):
        ...
    def test_finance_cannot_open_personal_file(self):
        ...
```

**404, not 403, for cross-entity access.** A 403 confirms the record exists. Denying
existence is the correct behaviour when the user has no business knowing.

Every view needs, at minimum: one role that may, one role that may not, and one
anonymous request.

### 2. Query-count tests — every list view

```python
def test_person_list_query_count_is_constant(self):
    PersonFactory.create_batch(5)
    with self.assertNumQueries(EXPECTED):
        self.app.get(reverse("people.PersonListView"), user=hr_user)

    PersonFactory.create_batch(15)          # 20 total
    with self.assertNumQueries(EXPECTED):   # the SAME number
        self.app.get(reverse("people.PersonListView"), user=hr_user)
```

Asserting a fixed number is not enough — it will pass an N+1 that happens to be 5.
**Assert the same number at two different row counts.** That is what catches it.

### 3. Effective-dating tests — every dated model

For every `EffectiveDatedModel`, test all five:

| Case | Expected |
|---|---|
| A date before the first period | 0 rows |
| The exact day a period opens | 1 row, that period |
| A date inside a period | 1 row |
| The exact day a period closes | 1 row — decide the convention and test it |
| A date in a gap between periods | 0 rows, and no crash |

Ambiguity here produces the worst class of bug in this system: a salary or cadre that
is silently right in the list and wrong in the report.

### 4. Working-day arithmetic — leave

Leave spanning a weekend, a gazetted public holiday, a half day at each end, and a
year boundary. Use real 2026 Nigerian holiday dates. Write these before the accrual
engine, not after.

---

## What not to test

- Do not test Django. `assertEqual(person.name, "x")` after setting it tests the ORM.
- Do not write a test whose assertions restate the implementation. If changing a
  correct implementation detail breaks the test, the test is wrong.
- Do not aim at the coverage number. 80% is a floor to catch untested code, not a
  target to game. A file at 100% with no meaningful assertion is worse than 70% honest.

---

## Factories

Every model gets a factory in `apps/{app}/factories.py`.

**Never use real employee names, emails, TINs, NINs or bank details in a factory or a
fixture.** Use `factory.Faker`. Real personal data in a test file is a data protection
breach that travels with the repository forever, including into every clone.

`scripts/guardrails.py::check_no_real_person_data` scans for the current roster's
surnames in test and fixture files. Do not work around it.

---

## Running things

```bash
make test              # the suite, excluding slow and transactional
make test-all          # everything
make coverage          # coverage report, HTML in htmlcov/
make check             # everything CI runs. Run before every push
pytest path/to/test.py::TestClass::test_name    # one test, while iterating
```

Markers, per house standard: `slow`, `transactional`.

---

## Before you ask for review

Run `make check`. Then run the step's **Verify locally yourself** script by hand in a
browser, logged in as at least two roles, with Django Debug Toolbar open.

The automated suite proves the code does what you told it to. The manual pass is the
only thing that tells you whether what you told it to do is any use.

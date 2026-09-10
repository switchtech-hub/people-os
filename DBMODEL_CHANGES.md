# Database model changes

Every migration gets an entry here, in the same commit as the migration.
Newest first. Enforced by `scripts/guardrails.py::check_dbmodel_changes_updated`.

Format:

```
## YYYY-MM-DD — Short description (Author)
- What changed, and why
- Backwards compatible: yes/no. If no, what the release order must be
```

---

_No migrations yet. The first entry lands with Step 1.1._

## 2026-09-02 — Initial user model (Funso Oyebami)
- `accounts.User`: UUID primary key, email as the identity, no username field.
  Created in Stage 0 because `AUTH_USER_MODEL` must be set before the first migration.
- `libsupport` test-support models (`Widget`, `DatedRate`, `ScopedThing`) exist only
  under `peopleos.settings.test` and are never installed elsewhere.
- Backwards compatible: yes — first migration.

## 2026-09-10 — `access_application` permission on `User` (Festus Oyebami)

- Adds a custom permission `accounts.access_application` via `User.Meta.permissions`.
  Every role will hold it; revoking it suspends a person's access without deleting the
  account their audit trail is anchored to.
- Migration `accounts/0002_alter_user_options.py` — Meta options only, no schema change.
- Also applies the django-axes migrations (`axes.0001`–`0010`), which add its own
  `AccessAttempt`, `AccessLog` and `AccessFailureLog` tables.
- Backwards compatible: yes. No columns added, altered or dropped on existing tables.

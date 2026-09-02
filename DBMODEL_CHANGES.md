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

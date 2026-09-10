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

## 2026-09-10 — `AccessLog` (Festus Oyebami)

- `accounts/0004_accesslog.py` — records who *read* a sensitive record, as distinct from the
  change audit every model already inherits, which records who *wrote*. Only the former can
  answer an employee asking who has been through their file.
- Columns: reader, content type, object id, view name, path, IP address. The timestamp is the
  inherited `created_date`. Two indexes: (content_type, object_id) for "who has seen this
  record", and descending created_date for the recent-first list.
- **Append-only.** `save()` refuses to update an existing row and `delete()` refuses outright,
  enforced on the model rather than only in the admin, so no code path can tidy the trail.
  The admin additionally declines add, change and delete.
- `SensitiveReadLogMixin` moved from `peopleos/lib/views.py` to
  `peopleos/apps/accounts/mixins.py`: it writes to an app model, and `lib` is shared
  infrastructure that apps depend on rather than the reverse.
- Backwards compatible: yes. One new table.

## 2026-09-10 — `EntityMembership`, and the role groups (Festus Oyebami)

- `accounts/0003_entitymembership.py` — one new table recording which entities a user may
  see, unique on (user, entity). Only meaningful for roles that are not group-wide: HR,
  Finance and the Executive Director see every entity by virtue of their role, so they
  hold no rows here.
- **No migration creates the role groups.** They are synced from
  `accounts/roles.py::ROLE_PERMISSIONS` by a `post_migrate` receiver, so a deploy, a fresh
  database and a test database all converge on whatever the table says. It sets rather
  than adds permissions, so deleting an entry from the table removes it from the group on
  the next migrate.
- Backwards compatible: yes. One new table, no changes to existing ones.

## 2026-09-10 — Reference data: `Entity`, `Department`, `Location` (Festus Oyebami)

- `core/0001_initial.py` — three new tables.
  - `Entity` carries `is_legal_employer`, plus `employer_tin`, `paye_state` and
    `pension_employer_code` which are only meaningful when that flag is true. `code` is a
    write-once field: it ends up in exports and filenames.
  - `Department` is group-wide, not scoped to an entity — Research & Data exists in more
    than one company and duplicating the name per entity would make "everyone in Research
    & Data" a join across rows meaning the same thing. The entity/department pairing
    belongs on `Assignment` in Step 2.3.
  - `Location` records where people work from.
- `core/0002_seed_reference_data.py` — data migration seeding four entities, eight
  departments and the Na-aka Hub. `is_legal_employer` is true for CISD, GX and Switch and
  false for Greenswitch Group, per the Executive Director's decision of 2 September 2026.
  Employer TIN and pension employer code are left blank: Finance holds the real values and
  a placeholder would look like an answer. Reversible, and idempotent on a second run.
- Backwards compatible: yes. New tables only.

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

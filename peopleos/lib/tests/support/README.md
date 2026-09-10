# Test support models

Concrete models that exist only to exercise `peopleos.lib`. Installed by
`peopleos/settings/test.py` and by nothing else.

**This app needs its `migrations/` directory — do not delete it.** The models
inherit `ProjectBaseModel`, which carries foreign keys to `accounts.User`. Django
creates tables for *unmigrated* apps with `run_syncdb`, which runs before
migrations, so without migrations here the `created_user_id` constraint is built
against an `accounts_user` table that does not exist yet and the whole test
database fails to build.

The cost of having them is that these models are frozen at whatever the last
migration describes. **If you change a support model, generate a migration for it:**

```bash
DJANGO_SETTINGS_MODULE=peopleos.settings.test python manage.py makemigrations libsupport
```

Forget to, and the field silently never reaches the test database — the failure
arrives later as an undefined-column error a long way from its cause.

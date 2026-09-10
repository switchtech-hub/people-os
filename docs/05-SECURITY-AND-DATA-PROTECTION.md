# 05 — Security and data protection

This application holds the most sensitive dataset the Group owns: names, dates of
birth, national identity numbers, bank accounts, salaries, medical-adjacent leave
records and disciplinary files, for every person who works here.

`DEVELOPMENT_GUIDELINES.md` §24 is the baseline. This adds what is specific to holding
personal data in Nigeria.

---

## 1. The rules that are non-negotiable

| Rule | Why | Enforced by |
|---|---|---|
| Every view has `LoginRequiredMixin` + `PermissionRequiredMixin` + `permission_required` | No accidental anonymous access | `guardrails.py::check_view_mixins` |
| No view sets `raise_exception` | It turns "please sign in" into a bare 403 for anonymous visitors, and changes nothing for signed-in ones | `guardrails.py::check_view_mixins` |
| Every view is entity-scoped including `get_object()` | Fetching by PK across an entity boundary is the likeliest bug here | `guardrails.py` + security tests |
| Cross-entity access returns 404 | A 403 confirms the record exists | Security tests |
| No personal data in logs, ever | Logs are copied, shipped, and read by people with no HR role | Code review + `guardrails.py::check_no_personal_data_in_logs` |
| No raw SQL | Injection | `guardrails.py::check_no_raw_sql` |
| No `\|safe` on user-influenced content | XSS | `guardrails.py::check_no_unsafe_template_filter` |
| No CDN assets | Strict CSP, and supply-chain risk | `guardrails.py::check_no_cdn_references` |
| No secrets in the repository | Irreversible once pushed | `detect-secrets` pre-commit hook |
| Documents served through a permission-checked view, never a public URL | A guessable media URL bypasses every permission check you wrote | Code review |
| No real personal data in tests or fixtures | It travels with every clone, forever | `guardrails.py::check_no_real_person_data` |

---

## 2. Nigeria Data Protection Act 2023

The Group is a data controller. This system is a regulated processing activity, not a
neutral tool.

**Threshold note.** "Data controller of major importance" starts at processing the
personal data of more than 200 data subjects in six months. Twenty-six staff do not
reach it alone — but CISD's research respondents and the citizen-facing grievance
platforms the Group builds for state governments almost certainly do, at group level.
Build as though the obligations apply, because at group level they do.

### What we must build, and when

| Obligation | Where it lands |
|---|---|
| Appropriate technical and organisational security measures | Throughout. This document |
| Lawful basis recorded per processing purpose | Stage 6 |
| Retention schedule per record type, and actual deletion | Stage 6.4 |
| Data subject access request — a complete export for one person | Stage 6.4 |
| Breach register | Stage 6.4 |
| Data protection impact assessment for high-risk processing | Before Stage 11 (Insight) |
| Encryption at rest for the document vault | Stage 3 |
| Annual compliance audit return | Not ours — HR/legal. Track it in the Stage 6.3 register |

**Retrofitting these costs roughly three times what building them in costs.** They are
scheduled, not optional.

---

## 3. Things that are easy to get wrong here

**Media files.** Django's `MEDIA_URL` serves files directly. A contract at
`/media/documents/47.pdf` is readable by anyone who guesses the number, regardless of
every permission class you wrote. Documents go to private storage and are served by a
view that checks permission and logs the read.

**Logging.** `logger.info(f"Updated {person}")` puts a real person's name in a log
aggregator. Log the primary key. `logger.info("Updated person id=%s", person.pk)`.

**Admin.** Django admin bypasses your view mixins entirely. Either restrict admin to
superusers on a locked-down path, or register models with admin classes that enforce
the same scoping. Do not leave a fully open admin over the salary table.

**Exports.** Every export is a copy of personal data leaving the system. Log who
generated it and when — HR asked for this explicitly for the payroll export, and the
same rule applies to every CSV.

**Error pages and Sentry.** Sentry captures request bodies by default. Scrub personal
fields before shipping errors, or you have built an unofficial second copy of the HR
database inside a third-party service.

---

## 4. If something goes wrong

If you believe personal data has been exposed — a misconfigured permission, a public
URL, a log with names in it, a repository push containing real data:

1. **Tell Funso immediately.** Same hour. Not tomorrow, not after you have fixed it.
2. Do not attempt to quietly clean it up first. What matters legally is when it was
   discovered and what was done, and a silent cleanup destroys that record.
3. Write down what happened, when, and what data was involved, while it is fresh.

Nobody is in trouble for reporting this. The only fireable version is the one that
gets hidden.

# Vendored assets

Third-party assets are committed here and pinned by version. **No CDN** — we run a
strict Content-Security-Policy, and a system holding personal data should not fetch
executable code from a host we do not control at page load.

Enforced by `scripts/guardrails.py::check_no_cdn_references`.

| Asset | Version | Source |
|---|---|---|
| Bootstrap CSS + JS bundle | 5.3.3 | `https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/` |

To upgrade: download the new version into a new `bootstrap-<version>/` directory,
update the references in `templates/base.html`, delete the old directory in the same
commit, and note the change in the pull request.

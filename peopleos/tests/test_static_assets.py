"""Vendored assets must survive `collectstatic` on the way to staging.

Nothing here runs in the browser. These tests exist because the manifest
storage used in production resolves every reference inside a static file and
refuses to finish when one is missing - and local development, which serves
static files unhashed, never notices.

A deployment that cannot build is indistinguishable from a deployment that was
never made.
"""

import re
from pathlib import Path

from django.conf import settings

SOURCE_MAP = re.compile(r"sourceMappingURL=(?P<target>[^\s*'\"]+)")

VENDOR = Path(settings.BASE_DIR) / "peopleos" / "static" / "vendor"


def _vendor_text_files():
    return [p for p in VENDOR.rglob("*") if p.suffix in {".css", ".js"}]


def test_there_are_vendored_assets_to_check():
    """Guards the two tests below against silently passing on an empty list."""
    assert _vendor_text_files()


def test_no_vendored_asset_points_at_a_file_we_did_not_ship():
    """A dangling source map fails collectstatic and the deploy never starts.

    Bootstrap ships `.map` files we deliberately do not commit, so the comment
    that references them is stripped. If an upgrade reintroduces one, this
    fails here rather than in the build logs of a container that will not boot.
    """
    dangling = []
    for path in _vendor_text_files():
        for match in SOURCE_MAP.finditer(path.read_text(encoding="utf-8", errors="ignore")):
            target = match.group("target")
            if target.startswith("data:"):
                continue
            if not (path.parent / target).exists():
                dangling.append(f"{path.relative_to(VENDOR)} -> {target}")

    assert not dangling, "Vendored assets reference files that are not committed: " + ", ".join(dangling)


def test_css_url_references_resolve():
    """The same failure mode, for fonts and images rather than source maps."""
    missing = []
    for path in [p for p in _vendor_text_files() if p.suffix == ".css"]:
        for raw in re.findall(
            r"url\(\s*['\"]?([^)'\"]+)['\"]?\s*\)", path.read_text(encoding="utf-8", errors="ignore")
        ):
            target = raw.split("?")[0].split("#")[0]
            if not target or target.startswith(("data:", "http:", "https:", "//", "/")):
                continue
            if not (path.parent / target).exists():
                missing.append(f"{path.relative_to(VENDOR)} -> {target}")

    assert not missing, "CSS references files that are not committed: " + ", ".join(missing)

#!/usr/bin/env python3
"""People OS project guardrails.

Checks that encode the rules in CLAUDE.md which flake8, black and bandit do not cover.
Run by pre-commit and by CI. Exits non-zero on any finding.

    python scripts/guardrails.py                # check the whole tree
    python scripts/guardrails.py path/to/file   # check specific files
    python scripts/guardrails.py --list         # list the checks

Never weaken a check to make a build pass. If a check is wrong, fix the check in its
own pull request, reviewed by the tech lead — never bundled with the work it would
otherwise have blocked.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT_PACKAGE = "peopleos"

# Paths never scanned: reference material, migrations, vendored assets, virtualenvs.
EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "htmlcov",
    "migrations",
    "vendor",
    "static",
    "reference",
    ".mypy_cache",
    ".pytest_cache",
}

AUTH_MIXIN = "LoginRequiredMixin"
PERM_MIXIN = "PermissionRequiredMixin"
BASE_MODEL = "ProjectBaseModel"

# Base classes a model may legitimately inherit instead of ProjectBaseModel.
ALLOWED_MODEL_BASES = {
    BASE_MODEL,
    "EffectiveDatedModel",
    "SecurityBaseModel",
    "AbstractUser",
    "AbstractBaseUser",
    "PermissionsMixin",
    "Group",
    "TextChoices",
    "IntegerChoices",
    "Choices",
}

# Views that legitimately have no permission requirement.
PUBLIC_VIEW_ALLOWLIST = {
    "LoginView",
    "LogoutView",
    "PasswordResetView",
    "PasswordResetDoneView",
    "PasswordResetConfirmView",
    "PasswordResetCompleteView",
    "HealthCheckView",
    "LockedOutView",
}

# Django's own auth views carry access control internally - its PasswordChangeView
# already subclasses LoginRequiredMixin. A thin subclass inherits that, and this
# check only sees direct bases, so it would otherwise demand mixins that are
# already present one level up.
FRAMEWORK_ACCESS_CONTROLLED_BASES = {
    "PasswordChangeView",
    "PasswordChangeDoneView",
    "LoginView",
    "LogoutView",
    "PasswordResetView",
    "PasswordResetDoneView",
    "PasswordResetConfirmView",
    "PasswordResetCompleteView",
}

VIEW_SUFFIXES = ("View", "ViewSet")
LIST_VIEW_BASES = {"ListView", "MultipleObjectMixin", "BaseListView"}

# Surnames on the current roster. Real personal data must never enter test files,
# factories or fixtures - it travels with every clone of this repository, forever.
ROSTER_SURNAMES = {
    "oyebami",
    "olaniran",
    "kinosi",
    "ezeuko",
    "kareem",
    "ozoemena",
    "yaradua",
    "salihu",
    "igboanua",
    "akpabot",
    "kaduna",
    "oladayo",
    "amedari",
    "adeboye",
    "mukhtar",
    "aluma",
    "elijah",
    "okoli",
    "adamu",
    "olaseinde",
    "emerhirhi",
    "taofeek",
    "haruna",
}


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    check: str
    message: str

    def __str__(self) -> str:
        try:
            rel = self.path.relative_to(ROOT)
        except ValueError:
            rel = self.path
        return f"{rel}:{self.line}: [{self.check}] {self.message}"


# --------------------------------------------------------------------------- helpers


def _is_excluded(path: Path) -> bool:
    return any(part in EXCLUDED_PARTS for part in path.parts)


def collect(paths: list[str], suffix: str) -> list[Path]:
    """Collect files with the given suffix, honouring the exclusion list."""
    found: list[Path] = []
    targets = [Path(p) for p in paths] if paths else [ROOT]
    for target in targets:
        if target.is_file():
            if target.suffix == suffix and not _is_excluded(target):
                found.append(target.resolve())
        elif target.is_dir():
            found.extend(p.resolve() for p in target.rglob(f"*{suffix}") if not _is_excluded(p))
    return sorted(set(found))


def parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return None


def base_names(node: ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for base in node.bases:
        if isinstance(base, ast.Name):
            names.add(base.id)
        elif isinstance(base, ast.Attribute):
            names.add(base.attr)
    return names


def classes_in(path: Path) -> list[ast.ClassDef]:
    tree = parse(path)
    if tree is None:
        return []
    return [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]


def is_abstract(node: ast.ClassDef) -> bool:
    """True if the class declares Meta.abstract = True."""
    for stmt in node.body:
        if isinstance(stmt, ast.ClassDef) and stmt.name == "Meta":
            for meta_stmt in stmt.body:
                if (
                    isinstance(meta_stmt, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "abstract" for t in meta_stmt.targets)
                    and isinstance(meta_stmt.value, ast.Constant)
                    and meta_stmt.value.value is True
                ):
                    return True
    return False


def is_model_module(path: Path) -> bool:
    return path.name == "models.py" or "models" in path.parts


def is_view_module(path: Path) -> bool:
    return path.name == "views.py" or "views" in path.parts


def app_root_for(path: Path) -> Path | None:
    """The app directory containing this file, if it sits under apps/."""
    parts = path.parts
    if "apps" not in parts:
        return None
    idx = parts.index("apps")
    if idx + 1 >= len(parts):
        return None
    return Path(*parts[: idx + 2])


# ---------------------------------------------------------------------------- checks


def check_models_inherit_base(paths: list[str]) -> list[Finding]:
    """Every business model inherits ProjectBaseModel, never models.Model directly."""
    findings = []
    for path in collect(paths, ".py"):
        if not is_model_module(path):
            continue
        for cls in classes_in(path):
            if is_abstract(cls):
                continue  # abstract bases legitimately inherit models.Model
            bases = base_names(cls)
            if "Model" in bases and not (bases & ALLOWED_MODEL_BASES):
                findings.append(
                    Finding(
                        path,
                        cls.lineno,
                        "check_models_inherit_base",
                        f"'{cls.name}' inherits models.Model directly. "
                        f"Business models must inherit {BASE_MODEL} "
                        f"(see DEVELOPMENT_GUIDELINES.md section 4).",
                    )
                )
    return findings


def check_field_conventions(paths: list[str]) -> list[Finding]:
    """Model fields declare verbose_name; FK and M2M declare related_name."""
    findings = []
    relational = {"ForeignKey", "OneToOneField", "ManyToManyField"}
    for path in collect(paths, ".py"):
        if not is_model_module(path):
            continue
        for cls in classes_in(path):
            if not (base_names(cls) & (ALLOWED_MODEL_BASES | {"Model"})):
                continue
            for stmt in cls.body:
                if not isinstance(stmt, ast.Assign) or not isinstance(stmt.value, ast.Call):
                    continue
                func = stmt.value.func
                field_type = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                if not field_type.endswith("Field") and field_type not in relational:
                    continue
                kwargs = {kw.arg for kw in stmt.value.keywords if kw.arg}
                name = stmt.targets[0].id if isinstance(stmt.targets[0], ast.Name) else "?"
                if "verbose_name" not in kwargs:
                    findings.append(
                        Finding(
                            path,
                            stmt.lineno,
                            "check_field_conventions",
                            f"field '{name}' has no verbose_name.",
                        )
                    )
                if field_type in relational and "related_name" not in kwargs:
                    findings.append(
                        Finding(
                            path,
                            stmt.lineno,
                            "check_field_conventions",
                            f"relational field '{name}' has no related_name.",
                        )
                    )
    return findings


def check_view_mixins(paths: list[str]) -> list[Finding]:
    """Every class-based view carries the auth mixins and declares its permission."""
    findings = []
    for path in collect(paths, ".py"):
        if not is_view_module(path):
            continue
        source_lines = path.read_text(encoding="utf-8").splitlines()
        for cls in classes_in(path):
            if not cls.name.endswith(VIEW_SUFFIXES) or cls.name in PUBLIC_VIEW_ALLOWLIST:
                continue
            bases = base_names(cls)
            if not bases:
                continue
            if bases & FRAMEWORK_ACCESS_CONTROLLED_BASES:
                continue
            class_source = "\n".join(source_lines[cls.lineno - 1 : (cls.end_lineno or cls.lineno)])
            assigned = {
                t.id
                for stmt in cls.body
                if isinstance(stmt, ast.Assign)
                for t in stmt.targets
                if isinstance(t, ast.Name)
            }
            if AUTH_MIXIN not in bases:
                findings.append(
                    Finding(
                        path,
                        cls.lineno,
                        "check_view_mixins",
                        f"'{cls.name}' is missing {AUTH_MIXIN}.",
                    )
                )
            if PERM_MIXIN not in bases:
                findings.append(
                    Finding(
                        path,
                        cls.lineno,
                        "check_view_mixins",
                        f"'{cls.name}' is missing {PERM_MIXIN}.",
                    )
                )
            elif "permission_required" not in assigned:
                findings.append(
                    Finding(
                        path,
                        cls.lineno,
                        "check_view_mixins",
                        f"'{cls.name}' has {PERM_MIXIN} but does not declare permission_required.",
                    )
                )
            if "raise_exception" in assigned and "raise-exception-approved" not in class_source:
                findings.append(
                    Finding(
                        path,
                        cls.lineno,
                        "check_view_mixins",
                        f"'{cls.name}' sets raise_exception. Django already returns 403 to a "
                        f"signed-in user who lacks the permission. All raise_exception changes "
                        f"is what an ANONYMOUS visitor gets: a bare 403 instead of being sent "
                        f"to the sign-in page. Remove it, or justify it with a "
                        f"'# raise-exception-approved: <reason>' comment inside the class.",
                    )
                )
    return findings


def check_list_view_queryset(paths: list[str]) -> list[Finding]:
    """List views optimise their queryset. N+1 queries fail the build."""
    findings = []
    for path in collect(paths, ".py"):
        if not is_view_module(path):
            continue
        for cls in classes_in(path):
            if not (base_names(cls) & LIST_VIEW_BASES):
                continue
            method = next(
                (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "get_queryset"),
                None,
            )
            if method is None:
                findings.append(
                    Finding(
                        path,
                        cls.lineno,
                        "check_list_view_queryset",
                        f"list view '{cls.name}' does not define get_queryset(). It must, and it "
                        f"must use select_related()/prefetch_related() for everything the "
                        f"template touches.",
                    )
                )
                continue
            source = ast.dump(method)
            if "select_related" not in source and "prefetch_related" not in source:
                findings.append(
                    Finding(
                        path,
                        method.lineno,
                        "check_list_view_queryset",
                        f"'{cls.name}.get_queryset()' uses neither select_related() nor " f"prefetch_related().",
                    )
                )
    return findings


def check_security_tests_exist(paths: list[str]) -> list[Finding]:
    """Every app with views has view_security_tests.py naming every view."""
    findings = []
    seen_apps: set[Path] = set()
    for path in collect(paths, ".py"):
        if not is_view_module(path):
            continue
        app = app_root_for(path)
        if app is None or app in seen_apps:
            continue
        seen_apps.add(app)

        view_names = {
            c.name
            for p in app.rglob("views*.py")
            if not _is_excluded(p)
            for c in classes_in(p)
            if c.name.endswith(VIEW_SUFFIXES) and c.name not in PUBLIC_VIEW_ALLOWLIST
        }
        if not view_names:
            continue

        sec = app / "tests" / "view_security_tests.py"
        if not sec.exists():
            findings.append(
                Finding(
                    sec,
                    1,
                    "check_security_tests_exist",
                    f"app '{app.name}' defines views but has no tests/view_security_tests.py "
                    f"(mandatory - DEVELOPMENT_GUIDELINES.md section 11).",
                )
            )
            continue
        body = sec.read_text(encoding="utf-8")
        for name in sorted(view_names - {n for n in view_names if n in body}):
            findings.append(
                Finding(
                    sec,
                    1,
                    "check_security_tests_exist",
                    f"view '{name}' has no security test. Every view needs one permitted "
                    f"role and at least one denied role.",
                )
            )
    return findings


def check_no_raw_sql(paths: list[str]) -> list[Finding]:
    """No raw SQL. Use the ORM."""
    pattern = re.compile(r"(cursor\(\)|\.raw\(|RawSQL|cursor\.execute)")
    findings = []
    for path in collect(paths, ".py"):
        if path.name == "guardrails.py":
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line) and "noqa: raw-sql-approved" not in line:
                findings.append(
                    Finding(
                        path,
                        i,
                        "check_no_raw_sql",
                        "raw SQL is not permitted. Use the ORM, or ask the tech lead.",
                    )
                )
    return findings


def check_settings_no_unsafe_defaults(paths: list[str]) -> list[Finding]:
    """SECRET_KEY and DEBUG come from the environment with no fallback."""
    findings = []
    for path in collect(paths, ".py"):
        if "settings" not in path.parts:
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("SECRET_KEY") and "=" in stripped:
                rhs = stripped.split("=", 1)[1].strip()
                has_literal = bool(re.search(r"""['"]""", rhs))
                # os.environ["SECRET_KEY"] raises when unset, which is what we want.
                reads_env_strictly = "environ[" in rhs
                has_fallback = bool(re.search(r"getenv\s*\([^)]*,", rhs))
                if (has_literal and not reads_env_strictly) or has_fallback:
                    findings.append(
                        Finding(
                            path,
                            i,
                            "check_settings_no_unsafe_defaults",
                            "SECRET_KEY must come from os.environ with no default. The app "
                            "should refuse to start without it.",
                        )
                    )
            if stripped.startswith("DEBUG") and re.search(r"=\s*True", line):
                if "local" not in path.name and "test" not in path.name:
                    findings.append(
                        Finding(
                            path,
                            i,
                            "check_settings_no_unsafe_defaults",
                            "DEBUG must not default to True outside local/test settings.",
                        )
                    )
    return findings


def check_no_unsafe_template_filter(paths: list[str]) -> list[Finding]:
    """No |safe on anything a user can influence."""
    findings = []
    for path in collect(paths, ".html"):
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"\|\s*safe", line) and "safe-approved" not in line:
                findings.append(
                    Finding(
                        path,
                        i,
                        "check_no_unsafe_template_filter",
                        "|safe disables escaping. Remove it, or justify it with a "
                        "'{# safe-approved: reason #}' comment on the same line.",
                    )
                )
    return findings


def check_no_cdn_references(paths: list[str]) -> list[Finding]:
    """Vendor assets are committed and pinned. No CDN, per a strict CSP."""
    pattern = re.compile(r"""(src|href)\s*=\s*["']https?://""", re.IGNORECASE)
    findings = []
    for path in collect(paths, ".html"):
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if pattern.search(line):
                findings.append(
                    Finding(
                        path,
                        i,
                        "check_no_cdn_references",
                        "external asset reference. Vendor it into static/vendor/ and pin it "
                        "(DEVELOPMENT_GUIDELINES.md section 8).",
                    )
                )
    return findings


def check_no_real_person_data(paths: list[str]) -> list[Finding]:
    """No real staff data in tests, factories or fixtures."""
    findings = []
    candidates = [
        p
        for p in collect(paths, ".py") + collect(paths, ".json")
        if "test" in p.name or "factor" in p.name or "fixture" in p.parts
    ]
    for path in candidates:
        if path.name == "guardrails.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            lowered = line.lower()
            for surname in ROSTER_SURNAMES:
                if surname in lowered:
                    findings.append(
                        Finding(
                            path,
                            i,
                            "check_no_real_person_data",
                            f"'{surname}' looks like real staff data. Use factory.Faker. "
                            f"Real personal data in a test file travels with every clone.",
                        )
                    )
                    break
    return findings


def check_no_personal_data_in_logs(paths: list[str]) -> list[Finding]:
    """Log primary keys, never people."""
    log_methods = {"debug", "info", "warning", "error", "critical", "exception"}
    findings = []
    for path in collect(paths, ".py"):
        if path.name == "guardrails.py":
            continue
        tree = parse(path)
        if tree is None:
            continue
        # AST rather than regex: a regex also matches the examples in docstrings.
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in log_methods:
                continue
            receiver = node.func.value
            receiver_name = receiver.id if isinstance(receiver, ast.Name) else getattr(receiver, "attr", "")
            if "log" not in receiver_name.lower():
                continue
            if node.args and isinstance(node.args[0], ast.JoinedStr):
                findings.append(
                    Finding(
                        path,
                        node.lineno,
                        "check_no_personal_data_in_logs",
                        "f-string in a log call. Use lazy %s formatting and log ids, not "
                        "people: logger.info('updated person id=%s', person.pk).",
                    )
                )
    return findings


def check_dbmodel_changes_updated(paths: list[str]) -> list[Finding]:
    """A migration in the staged diff requires a DBMODEL_CHANGES.md entry."""
    try:
        staged = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return []
    if not staged:
        return []
    has_migration = any("/migrations/" in f and f.endswith(".py") for f in staged)
    if has_migration and "DBMODEL_CHANGES.md" not in staged:
        return [
            Finding(
                ROOT / "DBMODEL_CHANGES.md",
                1,
                "check_dbmodel_changes_updated",
                "this commit adds a migration but does not update DBMODEL_CHANGES.md "
                "(DEVELOPMENT_GUIDELINES.md section 17).",
            )
        ]
    return []


CHECKS = [
    check_models_inherit_base,
    check_field_conventions,
    check_view_mixins,
    check_list_view_queryset,
    check_security_tests_exist,
    check_no_raw_sql,
    check_settings_no_unsafe_defaults,
    check_no_unsafe_template_filter,
    check_no_cdn_references,
    check_no_real_person_data,
    check_no_personal_data_in_logs,
    check_dbmodel_changes_updated,
]


def main(argv: list[str]) -> int:
    if "--list" in argv:
        for check in CHECKS:
            print(f"{check.__name__:40s} {(check.__doc__ or '').strip().splitlines()[0]}")
        return 0

    paths = [a for a in argv if not a.startswith("-")]
    findings: list[Finding] = []
    for check in CHECKS:
        findings.extend(check(paths))

    if not findings:
        print(f"guardrails: {len(CHECKS)} checks passed")
        return 0

    print(f"guardrails: {len(findings)} finding(s)\n", file=sys.stderr)
    for finding in findings:
        print(finding, file=sys.stderr)
    print(
        "\nDo not weaken a check to get past it. Fix the code, or raise the check "
        "with the tech lead in its own pull request.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

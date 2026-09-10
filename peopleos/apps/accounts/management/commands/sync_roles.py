"""Bring the role groups into line with the table in accounts/roles.py."""

from typing import Any

from django.core.management.base import BaseCommand

from peopleos.apps.accounts.roles import sync_roles


class Command(BaseCommand):
    help = "Create or update the role groups from ROLE_PERMISSIONS. Idempotent."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "--allow-missing",
            action="store_true",
            help=(
                "Skip roles naming a permission that does not exist yet, instead of "
                "failing. Only for a transitional state; a missing permission is "
                "normally a typo."
            ),
        )

    def handle(self, *args: Any, **options: Any) -> None:
        report = sync_roles(allow_missing=options["allow_missing"])
        for role, count in sorted(report.items()):
            self.stdout.write(f"  {role:20} {count} permissions")
        self.stdout.write(self.style.SUCCESS(f"{len(report)} roles synced."))

"""Create the statutory filings for the current period and the next.

Idempotent, so it is safe on a scheduler and safe run by hand as well when
somebody is not sure the scheduler ran - which is what actually happens. See
ADR-0010 for what runs the scheduled work.
"""

from django.core.management.base import BaseCommand

from peopleos.apps.compliance import register


class Command(BaseCommand):
    help = "Generate statutory filings for every legal employer. Safe to run repeatedly."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument("--ahead", type=int, default=2, help="How many periods to create. Default 2.")

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        made = register.generate(ahead=options["ahead"])
        if not made:
            self.stdout.write("Nothing to create; the register is already up to date.")
            return
        self.stdout.write(self.style.SUCCESS(f"Created {len(made)} filings."))
        for instance in made:
            self.stdout.write(f"  {instance.entity.code:5} {instance.obligation.name:32} due {instance.due_on}")

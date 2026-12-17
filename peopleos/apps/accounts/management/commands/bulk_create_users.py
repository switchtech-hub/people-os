"""Create user accounts in bulk from a list of staff members.

Each user gets the EMPLOYEE role and must_change_password=True so they are
forced to set their own password on first sign-in.
"""

from __future__ import annotations

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from peopleos.apps.accounts.models import User

STAFF = [
    ("Adedoyin", "Adeeko", "adedoyin.adeeko@cisdnigeria.org"),
    ("Benjamin", "Olayiwola", "benjamin.olayiwola@madebygx.com"),
    ("Bola", "Olowonisi", "bola.olowonisi@cisdnigeria.org"),
    ("Chinonso", "Aluma", "chinonso.aluma@switchadvisory.ng"),
    ("Chisom", "Okoli", "chisom.okoli@switchadvisory.ng"),
    ("Covenant", "Adogwu", "adogwu.covenant@madebygx.com"),
    ("Dr Marcus", "Marcus", "marcus@switchadvisory.ng"),
    ("Ebunoluwa", "Johnson", "ebunoluwa.johnson@switchadvisory.ng"),
    ("Festus", "Oyebami", "festus@cisdnigeria.org"),
    ("Folahan", "Johnson", "folahan@switchadvisory.ng"),
    ("George", "Kaduna", "george.kaduna@cisdnigeria.org"),
    ("Godsfavour", "Amedari", "godsfavour.amedari@cisdnigeria.org"),
    ("Hope", "Elijah", "hope.elijah@switchadvisory.ng"),
    ("HR", "Admin", "hr.admin@cisdnigeria.org"),
    ("Idoko", "Salihu", "idoko.salihu@switchadvisory.ng"),
    ("Israel", "Taiwo", "israel.taiwo@cisdnigeria.org"),
    ("Job", "Olaniran", "job.olaniran@switchadvisory.ng"),
    ("Job", "Olaniran", "job.olaniran@cisdnigeria.org"),
    ("Jonathan", "Oladayo", "jonathan.oladayo@cisdnigeria.org"),
    ("Joseph", "Igboanua", "joseph.igboanua@switchadvisory.ng"),
    ("Juliana", "Ali", "juliana.ali@cisdnigeria.org"),
    ("Marcus", "Ogunfolaju", "marcus.ogunfolaju@cisdnigeria.org"),
    ("Michael", "Pabiekun", "michael.pabiekun@cisdnigeria.org"),
    ("Obianuju", "Ozoemena", "obianuju@cisdnigeria.org"),
    ("Omotoyosi", "Adebayo", "omotoyosi.adebayo@cisdnigeria.org"),
    ("Peace", "Okeke", "peace.okeke@switchadvisory.ng"),
    ("Phibi", "Yaradua", "phibi.yaradua@cisdnigeria.org"),
    ("Praise", "Emerhirhi", "praise.emerhirhi@switchadvisory.ng"),
    ("Rasaq", "Kareem", "rasaq.kareem@cisdnigeria.org"),
    ("Sadiya", "Mukhtar", "sadiya.mukhtar@cisdnigeria.org"),
    ("Shamsu", "Adamu", "shamsu.adamu@switchadvisory.ng"),
    ("Tobechukwu", "Ezeuko", "tobechukwu@cisdnigeria.org"),
    ("Tolulope", "Adeboye", "tolulope.adeboye@cisdnigeria.org"),
    ("Tosin", "Onemola", "tosin.onemola@cisdnigeria.org"),
    ("Victory", "Kinosi", "victory.kinosi@cisdnigeria.org"),
]


def _default_password(surname: str) -> str:
    """PeopleOS@ + title-cased surname. Always >= 12 characters."""
    return f"PeopleOS@{surname.title()}"


class Command(BaseCommand):
    help = "Create user accounts for all staff members with a default password they must change on first login."

    def handle(self, *args, **options):
        employee_group = Group.objects.filter(name="EMPLOYEE").first()
        if not employee_group:
            self.stderr.write(self.style.ERROR("EMPLOYEE group not found. Run sync_roles first."))
            return

        created = 0
        skipped = 0

        for first_name, surname, email in STAFF:
            email_lower = email.lower().strip()
            if User.objects.filter(email__iexact=email_lower).exists():
                self.stdout.write(f"  SKIP  {email_lower} (already exists)")
                skipped += 1
                continue

            full_name = f"{first_name} {surname}".strip()
            password = _default_password(surname)

            user = User.objects.create_user(
                email=email_lower,
                password=password,
                full_name=full_name,
            )
            user.must_change_password = True
            user.save(update_fields=["must_change_password"])

            # Assign EMPLOYEE role unless they already have one
            if not user.groups.exists():
                user.groups.add(employee_group)

            self.stdout.write(f"  OK    {email_lower} ({full_name}) — password: {password}")
            created += 1

        self.stdout.write(self.style.SUCCESS(f"\nDone. Created {created}, skipped {skipped}."))

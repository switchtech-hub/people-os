"""The breach register.

Small, and almost entirely unused, which is the point: a register built after
the first breach is one written under pressure by somebody guessing what should
have been recorded, in the week a regulator is asking.

The two things worth reading closely are the clock, which runs from discovery
and not from when it happened, and the fact that nobody affected is ever named.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.compliance import breaches
from peopleos.apps.compliance.choices import BreachCategory
from peopleos.apps.compliance.factories import BreachFactory
from peopleos.apps.compliance.models import Breach, BreachNote
from peopleos.apps.people.factories import PersonFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

DISCOVERED = dt.datetime(2026, 9, 1, 9, 0, tzinfo=dt.UTC)
NOW = dt.datetime(2026, 9, 10, 9, 0, tzinfo=dt.UTC)


def _recorded(**kwargs):
    kwargs.setdefault("reference", "BR-2026-001")
    kwargs.setdefault("discovered_at", DISCOVERED)
    kwargs.setdefault("what_happened", "A spreadsheet went to the wrong address.")
    kwargs.setdefault("categories", [BreachCategory.CONTACT])
    return breaches.record(**kwargs)


class TestTheClockRunsFromDiscovery:
    def test_seventy_two_hours_from_when_somebody_here_first_knew(self):
        """Not from when it happened. Nobody knows when a breach occurred until
        they have looked, and a clock starting then has often already run out."""
        breach = _recorded()

        assert breach.notify_by == dt.datetime(2026, 9, 4, 9, 0, tzinfo=dt.UTC)

    def test_a_breach_that_happened_months_earlier_still_gets_its_full_window(self):
        breach = _recorded(occurred_on=dt.date(2026, 3, 2))

        assert breach.notify_by == dt.datetime(2026, 9, 4, 9, 0, tzinfo=dt.UTC)

    def test_the_deadline_is_stored_rather_than_worked_out_each_time(self):
        """A change to the law later must not silently re-date every breach
        already recorded, and somebody reading this in a year needs the
        deadline that applied at the time."""
        breach = _recorded()

        assert "notify_by" in [f.name for f in Breach._meta.concrete_fields]
        assert Breach.objects.get(pk=breach.pk).notify_by == breach.notify_by

    def test_it_cannot_have_happened_after_it_was_discovered(self):
        with pytest.raises(ValidationError) as refusal:
            _recorded(occurred_on=dt.date(2026, 9, 2))

        assert refusal.value.code == "after_discovery"

    def test_nor_have_been_discovered_in_the_future(self):
        with pytest.raises(ValidationError) as refusal:
            _recorded(discovered_at=dt.datetime(2030, 1, 1, tzinfo=dt.UTC))

        assert refusal.value.code == "in_the_future"

    def test_when_it_happened_may_be_left_unknown(self):
        """Often nobody knows, and a guess entered here is worse than a blank."""
        breach = _recorded()

        assert breach.occurred_on is None

    def test_a_breach_past_its_deadline_with_nothing_recorded_is_late(self):
        breach = _recorded()

        assert breach.notification_is_late(NOW) is True

    def test_one_still_inside_the_window_is_not(self):
        breach = _recorded()

        assert breach.notification_is_late(dt.datetime(2026, 9, 2, tzinfo=dt.UTC)) is False

    def test_and_one_where_the_regulator_was_told_is_not_late_however_late_it_was(self):
        breach = _recorded()
        breaches.notified_regulator(breach=breach, at=NOW)

        assert breach.notification_is_late(NOW) is False


class TestTellingTheRegulator:
    def test_recording_that_they_were_told(self):
        breach = _recorded()

        breaches.notified_regulator(breach=breach, at=NOW, reference="NDPC/2026/44")

        breach.refresh_from_db()
        assert breach.regulator_notified_at == NOW
        assert breach.regulator_reference == "NDPC/2026/44"

    def test_recording_that_they_were_deliberately_not_told(self):
        """The Act allows it where there is no real risk. What it does not allow
        is the decision going unrecorded, which from outside is
        indistinguishable from nobody having thought about it."""
        breach = _recorded()

        breaches.decided_not_to_notify(
            breach=breach, reason="The file held only work email addresses, already public on the website."
        )

        breach.refresh_from_db()
        assert breach.regulator_is_settled is True

    def test_not_telling_them_without_saying_why_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            breaches.decided_not_to_notify(breach=_recorded(), reason="   ")

        assert refusal.value.code == "no_reason"

    def test_telling_them_twice_is_refused(self):
        breach = _recorded()
        breaches.notified_regulator(breach=breach, at=NOW)

        with pytest.raises(ValidationError) as refusal:
            breaches.notified_regulator(breach=breach, at=NOW)

        assert refusal.value.code == "already_notified"

    def test_and_so_is_deciding_not_to_after_having_told_them(self):
        breach = _recorded()
        breaches.notified_regulator(breach=breach, at=NOW)

        with pytest.raises(ValidationError) as refusal:
            breaches.decided_not_to_notify(breach=breach, reason="On reflection.")

        assert refusal.value.code == "already_notified"

    def test_a_breach_with_neither_recorded_is_the_state_that_matters(self):
        _recorded()

        assert Breach.objects.awaiting_notification().count() == 1

    def test_and_either_one_settles_it(self):
        told = _recorded(reference="BR-1")
        not_told = _recorded(reference="BR-2")
        breaches.notified_regulator(breach=told, at=NOW)
        breaches.decided_not_to_notify(breach=not_told, reason="No real risk.")

        assert Breach.objects.awaiting_notification().count() == 0


class TestClosingOne:
    def test_it_cannot_be_closed_without_saying_what_was_done(self):
        """A breach closed with nothing recorded is not closed."""
        breach = _recorded()
        breaches.decided_not_to_notify(breach=breach, reason="No real risk.")

        with pytest.raises(ValidationError) as refusal:
            breaches.close(breach=breach, action_taken="   ")

        assert refusal.value.code == "no_action"

    def test_the_model_refuses_it_too(self):
        """The layer a data migration or a shell would go round."""
        breach = _recorded()
        breach.closed_at = NOW

        with pytest.raises(ValidationError, match="what was done"):
            breach.clean()

    def test_nor_before_the_regulator_question_is_settled(self):
        """Closing with that unanswered would file away the one decision the
        Act is most interested in."""
        with pytest.raises(ValidationError) as refusal:
            breaches.close(breach=_recorded(), action_taken="Recalled the email.")

        assert refusal.value.code == "regulator_unsettled"

    def test_closing_it_records_who_and_when(self):
        breach = _recorded()
        closer = PersonFactory()
        breaches.decided_not_to_notify(breach=breach, reason="No real risk.")

        breaches.close(breach=breach, action_taken="Recalled the email.", by=closer, at=NOW)

        breach.refresh_from_db()
        assert breach.is_closed is True
        assert breach.closed_by == closer
        assert breach.closed_at == NOW

    def test_closing_it_twice_is_refused(self):
        breach = _recorded()
        breaches.decided_not_to_notify(breach=breach, reason="No real risk.")
        breaches.close(breach=breach, action_taken="Recalled the email.")

        with pytest.raises(ValidationError) as refusal:
            breaches.close(breach=breach, action_taken="Again.")

        assert refusal.value.code == "already_closed"


class TestTheTrailIsAppendedToRatherThanEdited:
    def test_a_note_records_what_was_learned_and_when(self):
        breach = _recorded()
        person = PersonFactory()

        note = breaches.add_note(breach=breach, note="Forty people, not four.", by=person, at=NOW)

        assert note.note == "Forty people, not four."
        assert note.noted_by == person

    def test_an_empty_note_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            breaches.add_note(breach=_recorded(), note="   ")

        assert refusal.value.code == "empty_note"

    def test_a_note_cannot_be_edited(self):
        """Editing the record as facts arrive would rewrite the history of the
        investigation, which is what a regulator is reading it for."""
        breach = _recorded()
        breaches.add_note(breach=breach, note="Forty people, not four.")
        note = BreachNote.objects.get()
        note.note = "Four after all."

        with pytest.raises(ImmutableFieldError):
            note.save()

    def test_nor_deleted(self):
        breach = _recorded()
        note = breaches.add_note(breach=breach, note="Forty people, not four.")

        assert note.can_be_deleted() is False

    def test_the_breach_itself_cannot_be_deleted_or_re_dated(self):
        breach = _recorded()
        stored = Breach.objects.get(pk=breach.pk)
        stored.discovered_at = dt.datetime(2026, 9, 3, tzinfo=dt.UTC)

        with pytest.raises(ImmutableFieldError):
            stored.save()
        assert Breach.objects.get(pk=breach.pk).can_be_deleted() is False

    def test_the_notes_come_in_the_order_they_were_written(self):
        breach = _recorded()
        breaches.add_note(breach=breach, note="Second", at=dt.datetime(2026, 9, 3, tzinfo=dt.UTC))
        breaches.add_note(breach=breach, note="First", at=dt.datetime(2026, 9, 2, tzinfo=dt.UTC))

        assert [n.note for n in breach.notes.all()] == ["First", "Second"]


class TestNobodyAffectedIsNamed:
    def test_a_breach_records_a_count_and_no_people(self):
        """A register listing the individuals whose data leaked is itself a
        concentration of exactly that data.

        The only person a breach names is whoever closed it. The audit columns
        point at an account rather than at a person, so they do not appear here
        at all - which is the answer being asserted.
        """
        from django.db.models import ForeignKey

        from peopleos.apps.people.models import Person

        breach = _recorded(people_affected=40)
        assert breach.people_affected == 40

        links = {
            model_field.name
            for model_field in Breach._meta.get_fields()
            if isinstance(model_field, ForeignKey) and model_field.related_model is Person
        }
        assert links == {"closed_by"}

    def test_the_count_may_be_unknown_at_first(self):
        breach = _recorded()

        assert breach.people_affected is None

    def test_a_breach_reads_as_its_reference_and_nothing_else(self):
        """This reaches logs, and what leaked is not a log line's business."""
        breach = _recorded(reference="BR-2026-001")

        assert str(breach) == "BR-2026-001"
        assert "spreadsheet" not in str(breach)

    def test_two_breaches_cannot_share_a_reference(self):
        from django.db import IntegrityError, transaction

        _recorded(reference="BR-2026-001")

        with pytest.raises(IntegrityError), transaction.atomic():
            BreachFactory(reference="BR-2026-001")

    def test_it_cannot_be_recorded_without_a_reference_or_a_description(self):
        with pytest.raises(ValidationError) as no_reference:
            _recorded(reference="  ")
        assert no_reference.value.code == "no_reference"

        with pytest.raises(ValidationError) as no_description:
            _recorded(what_happened="  ")
        assert no_description.value.code == "no_description"


class TestTheRegister:
    def test_what_is_still_owed_to_the_regulator_leads(self):
        late = _recorded(reference="BR-1")
        settled = _recorded(reference="BR-2")
        breaches.notified_regulator(breach=settled, at=NOW)

        page = breaches.register(now=NOW)

        assert [b.reference for b in page["late"]] == [late.reference]
        assert [b.reference for b in page["open"]] == [settled.reference]

    def test_a_closed_one_is_neither_late_nor_open(self):
        breach = _recorded()
        breaches.decided_not_to_notify(breach=breach, reason="No real risk.")
        breaches.close(breach=breach, action_taken="Recalled the email.")

        page = breaches.register(now=NOW)

        assert page["late"] == []
        assert page["open"] == []
        assert [b.reference for b in page["closed"]] == [breach.reference]

    def test_the_register_is_on_the_retention_schedule(self):
        """It holds who closed a breach and who wrote each note, so it is
        personal data and the schedule has to know about it."""
        from peopleos.apps.compliance.retention import RECORD_TYPE_OF

        assert "compliance.Breach" in RECORD_TYPE_OF
        assert "compliance.BreachNote" in RECORD_TYPE_OF

    def test_and_in_the_subject_access_export_as_an_activity(self):
        """Closing a breach is something somebody did, not a record about
        them - so it is counted, like every other actor link."""
        from peopleos.apps.compliance import subject_access

        person = PersonFactory()
        breach = _recorded()
        breaches.decided_not_to_notify(breach=breach, reason="No real risk.")
        breaches.close(breach=breach, action_taken="Recalled the email.", by=person)

        export = subject_access.export_for(person)

        section = next(s for s in export["sections"] if s["model"] == "compliance.Breach")
        assert section["rows"] == []
        assert section["acted_on_others"] == 1


class TestThroughTheScreens:
    def _hr(self, client):
        from peopleos.apps.accounts import roles
        from peopleos.apps.accounts.factories import UserFactory

        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        return user

    def test_recording_one_and_walking_it_to_closed(self, client):
        from django.urls import reverse

        self._hr(client)

        client.post(
            reverse("compliance.RecordBreachView"),
            {
                "reference": "BR-2026-007",
                "discovered_at": "2026-09-01T09:00",
                "what_happened": "A spreadsheet went to the wrong address.",
                "categories": [BreachCategory.CONTACT, BreachCategory.IDENTITY],
                "people_affected": "",
            },
        )
        breach = Breach.objects.get(reference="BR-2026-007")
        assert breach.people_affected is None

        client.post(reverse("compliance.AddBreachNoteView", args=[breach.pk]), {"note": "Forty people, not four."})
        client.post(
            reverse("compliance.NotifyRegulatorView", args=[breach.pk]),
            {"notified_at": "2026-09-02T14:00", "reference": "NDPC/2026/44"},
        )
        client.post(reverse("compliance.CloseBreachView", args=[breach.pk]), {"action_taken": "Recalled the email."})

        breach.refresh_from_db()
        assert breach.is_closed is True
        assert breach.notes.count() == 1

    def test_the_deadline_is_shown_as_a_date_and_not_a_countdown(self, client):
        """ "Eighteen hours left" is ambiguous about when it was worked out. A
        date is not."""
        from django.urls import reverse

        self._hr(client)
        breach = _recorded()

        body = client.get(reverse("compliance.BreachDetailView", args=[breach.pk])).content.decode()

        # Lagos, not UTC. The deadline somebody acts on is the one on the clock
        # in front of them, and 09:00 UTC is 10:00 here.
        assert "4 Sep 2026, 10:00" in body

    def test_closing_it_without_saying_what_was_done_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        breach = _recorded()
        breaches.decided_not_to_notify(breach=breach, reason="No real risk.")

        response = client.post(reverse("compliance.CloseBreachView", args=[breach.pk]), {"action_taken": ""})

        assert response.status_code == 200
        breach.refresh_from_db()
        assert breach.is_closed is False

    def test_closing_it_before_the_regulator_question_is_settled_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        breach = _recorded()

        response = client.post(
            reverse("compliance.CloseBreachView", args=[breach.pk]), {"action_taken": "Recalled the email."}
        )

        assert response.status_code == 200
        assert "whether the regulator was told" in response.content.decode()

    def test_a_late_one_leads_the_register(self, client):
        from django.urls import reverse

        self._hr(client)
        _recorded()

        response = client.get(reverse("compliance.BreachRegisterView"))

        assert len(response.context["late"]) == 1
        assert "The regulator has not been told" in response.content.decode()

    def test_an_empty_register_says_so(self, client):
        from django.urls import reverse

        self._hr(client)

        assert "Nothing open" in client.get(reverse("compliance.BreachRegisterView")).content.decode()

    def test_the_page_says_the_clock_runs_from_discovery(self, client):
        """Somebody entering a breach at two in the morning needs to know which
        date matters before they type one."""
        from django.urls import reverse

        self._hr(client)

        assert "Not from when it happened" in client.get(reverse("compliance.BreachRegisterView")).content.decode()

    def test_a_duplicate_reference_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        _recorded(reference="BR-2026-001")

        response = client.post(
            reverse("compliance.RecordBreachView"),
            {
                "reference": "BR-2026-001",
                "discovered_at": "2026-09-01T09:00",
                "what_happened": "Something else.",
                "categories": [BreachCategory.CONTACT],
                "people_affected": "",
            },
        )

        assert response.status_code == 200
        assert "already a breach with reference" in response.content.decode()
        assert Breach.objects.count() == 1

    def test_telling_the_regulator_twice_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        breach = _recorded()
        breaches.notified_regulator(breach=breach, at=NOW)

        response = client.post(
            reverse("compliance.NotifyRegulatorView", args=[breach.pk]),
            {"notified_at": "2026-09-11T09:00", "reference": ""},
        )

        assert response.status_code == 200
        assert "already recorded as told" in response.content.decode()

    def test_deciding_not_to_after_telling_them_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        breach = _recorded()
        breaches.notified_regulator(breach=breach, at=NOW)

        response = client.post(reverse("compliance.NotNotifyingView", args=[breach.pk]), {"reason": "On reflection."})

        assert response.status_code == 200
        assert "already been told" in response.content.decode()

    def test_recording_not_telling_them_goes_through_and_shows_the_reasoning(self, client):
        from django.urls import reverse

        self._hr(client)
        breach = _recorded()

        client.post(
            reverse("compliance.NotNotifyingView", args=[breach.pk]),
            {"reason": "Only work email addresses, already public on the website."},
        )

        body = client.get(reverse("compliance.BreachDetailView", args=[breach.pk])).content.decode()
        assert "already public on the website" in body


class TestTheModelChecksNobodyGoesRound:
    def test_a_breach_that_happened_after_discovery_is_refused_by_the_model(self):
        """The service refuses it too. This is the layer a data migration or a
        shell would go round."""
        breach = BreachFactory()
        breach.occurred_on = dt.date(2026, 9, 5)

        with pytest.raises(ValidationError, match="after it was discovered"):
            breach.clean()

    def test_a_note_reads_as_the_day_it_was_written(self):
        breach = _recorded()
        note = breaches.add_note(breach=breach, note="Forty people.", at=NOW)

        assert str(note) == "note 2026-09-10"

    def test_a_coherent_breach_passes_the_model_check(self):
        breach = _recorded(occurred_on=dt.date(2026, 8, 30))
        breach.action_taken = "Recalled the email."
        breach.closed_at = NOW

        breach.clean()  # does not raise

        assert breach.occurred_on == dt.date(2026, 8, 30)

    def test_a_duplicate_reference_is_a_refusal_rather_than_a_database_error(self):
        """The unique constraint would catch it, but as a 500 rather than as a
        sentence somebody can act on."""
        _recorded(reference="BR-2026-001")

        with pytest.raises(ValidationError) as refusal:
            _recorded(reference="BR-2026-001")

        assert refusal.value.code == "reference_already_used"

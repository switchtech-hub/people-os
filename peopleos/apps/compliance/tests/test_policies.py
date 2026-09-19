"""Policies, and what they said at the time.

The question this module exists to answer is **what the policy said in March**.
Almost everything pinned here is a way of making sure that question has exactly
one answer for every date, including dates in the past and dates nobody thought
about.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.compliance import services
from peopleos.apps.compliance.factories import PolicyFactory, PolicyVersionFactory
from peopleos.apps.compliance.models import Policy, PolicyVersion
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

#: A real PDF header. The vault's validator reads the first bytes rather than
#: believing the name, and policies go through the same check.
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"

MARCH = dt.date(2026, 3, 2)
SEPTEMBER = dt.date(2026, 9, 1)


def _upload(name="handbook.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


def _publish(policy, version, on, **kwargs):
    return services.publish_version(policy=policy, version=version, upload=_upload(), effective_from=on, **kwargs)


class TestWhatThePolicySaidAtTheTime:
    def test_a_policy_keeps_its_history_when_a_new_version_is_published(self):
        policy = PolicyFactory(name="Disciplinary procedure")
        _publish(policy, "1.0", MARCH)

        _publish(policy, "2.0", SEPTEMBER)

        assert [v.label for v in policy.versions.order_by("effective_from")] == ["1.0", "2.0"]

    def test_what_was_in_force_in_march_is_answerable_in_september(self):
        policy = PolicyFactory(name="Disciplinary procedure")
        _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)

        assert services.in_force_on(policy, dt.date(2026, 5, 1)).label == "1.0"
        assert services.in_force_on(policy, dt.date(2026, 10, 1)).label == "2.0"

    def test_the_outgoing_version_closes_the_day_before_the_new_one_starts(self):
        """Inclusive, like everywhere else in this codebase. No date falls in
        both and none falls in neither."""
        policy = PolicyFactory()
        first = _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)

        first.refresh_from_db()
        assert first.effective_to == dt.date(2026, 8, 31)

    def test_and_there_is_an_answer_for_the_join_between_them(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)

        assert services.in_force_on(policy, dt.date(2026, 8, 31)).label == "1.0"
        assert services.in_force_on(policy, SEPTEMBER).label == "2.0"

    def test_before_the_first_version_there_was_nothing(self):
        """Which is the honest answer, and better than the current version -
        somebody cannot have breached a rule that did not exist yet."""
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)

        assert services.in_force_on(policy, dt.date(2026, 1, 1)) is None

    def test_the_outgoing_version_points_at_the_one_that_replaced_it(self):
        policy = PolicyFactory()
        first = _publish(policy, "1.0", MARCH)
        second = _publish(policy, "2.0", SEPTEMBER)

        first.refresh_from_db()
        assert first.superseded_by == second

    def test_the_current_version_is_a_query_not_a_flag(self):
        """A boolean gets out of step the first time somebody publishes a
        version dated last month, which is the one situation the model is for."""
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)

        assert policy.current_version(dt.date(2026, 5, 1)).label == "1.0"
        assert policy.current_version(dt.date(2026, 12, 1)).label == "2.0"

    def test_three_versions_chain_without_a_gap(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", dt.date(2026, 1, 5))
        _publish(policy, "2.0", MARCH)
        _publish(policy, "3.0", SEPTEMBER)

        for day, expected in [
            (dt.date(2026, 2, 1), "1.0"),
            (dt.date(2026, 3, 1), "1.0"),
            (MARCH, "2.0"),
            (dt.date(2026, 8, 31), "2.0"),
            (SEPTEMBER, "3.0"),
        ]:
            assert services.in_force_on(policy, day).label == expected, day


class TestTwoVersionsCannotBeInForceAtOnce:
    def test_a_new_version_starting_on_the_same_day_is_refused(self):
        """Two versions sharing a start date leaves the question the model
        exists to answer with two answers."""
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)

        with pytest.raises(ValidationError) as refusal:
            _publish(policy, "2.0", MARCH)

        assert refusal.value.code == "not_after_the_current_one"

    def test_and_one_starting_before_it_is_refused_too(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", SEPTEMBER)

        with pytest.raises(ValidationError) as refusal:
            _publish(policy, "2.0", MARCH)

        assert refusal.value.code == "not_after_the_current_one"

    def test_exactly_one_version_is_open_at_any_time(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)
        _publish(policy, "3.0", dt.date(2026, 11, 2))

        assert policy.versions.current().count() == 1

    def test_two_versions_cannot_share_a_label(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)

        with pytest.raises(IntegrityError), transaction.atomic():
            PolicyVersionFactory(policy=policy, label="1.0", effective_from=SEPTEMBER)

    def test_but_two_policies_can(self):
        one, other = PolicyFactory(name="Disciplinary"), PolicyFactory(name="Travel")
        _publish(one, "1.0", MARCH)
        _publish(other, "1.0", MARCH)

        assert PolicyVersion.objects.filter(label="1.0").count() == 2


class TestAVersionHasToBePlaceableInTime:
    def test_a_version_with_no_label_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            services.publish_version(policy=PolicyFactory(), version="   ", upload=_upload(), effective_from=MARCH)

        assert refusal.value.code == "no_version"

    def test_a_date_years_away_is_refused_as_a_typo(self):
        """2206 for 2026. The refusal is cheap and the alternative is a policy
        that silently never comes into force."""
        with pytest.raises(ValidationError) as refusal:
            services.publish_version(
                policy=PolicyFactory(), version="1.0", upload=_upload(), effective_from=dt.date(2206, 3, 2)
            )

        assert refusal.value.code == "implausibly_future"

    def test_a_version_dated_in_the_future_is_allowed(self):
        """Publishing next month's handbook this month is ordinary, and until it
        starts the old one is still the one in force."""
        from django.utils import timezone

        policy = PolicyFactory()
        _publish(policy, "1.0", timezone.localdate() - dt.timedelta(days=30))
        later = timezone.localdate() + dt.timedelta(days=30)

        _publish(policy, "2.0", later)

        assert policy.current_version().label == "1.0"
        assert policy.current_version(later).label == "2.0"

    def test_something_that_is_not_a_pdf_is_refused_whatever_it_is_called(self):
        with pytest.raises(ValidationError):
            services.publish_version(
                policy=PolicyFactory(),
                version="1.0",
                upload=_upload(data=b"<html>not a pdf"),
                effective_from=MARCH,
            )

    def test_the_checksum_is_taken_at_publication(self):
        """How a version is shown to be the file that was published rather than
        a file that is in the right place."""
        version = _publish(PolicyFactory(), "1.0", MARCH)

        assert len(version.checksum) == 64
        assert version.checksum != "0" * 64

    def test_the_stored_content_type_is_the_one_we_worked_out(self):
        """Never the one the browser declared."""
        version = services.publish_version(
            policy=PolicyFactory(),
            version="1.0",
            upload=SimpleUploadedFile("handbook.pdf", PDF, content_type="text/html"),
            effective_from=MARCH,
        )

        assert version.content_type == "application/pdf"

    def test_the_uploaded_filename_is_kept_for_display_and_not_used_as_a_path(self):
        version = _publish(PolicyFactory(), "1.0", MARCH)

        assert version.original_filename == "handbook.pdf"
        assert "handbook" not in version.file.name


class TestNothingIsReplacedOrRemoved:
    def test_a_published_version_cannot_be_edited(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        version = PolicyVersion.objects.get()
        version.label = "1.1"

        with pytest.raises(ImmutableFieldError):
            version.save()

    def test_nor_its_start_date(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        version = PolicyVersion.objects.get()
        version.effective_from = SEPTEMBER

        with pytest.raises(ImmutableFieldError):
            version.save()

    def test_neither_a_policy_nor_a_version_can_be_deleted(self):
        """Somebody was disciplined under it. That does not stop being true."""
        policy = PolicyFactory()
        version = _publish(policy, "1.0", MARCH)

        assert policy.can_be_deleted() is False
        assert version.can_be_deleted() is False

    def test_a_version_cannot_supersede_itself(self):
        policy = PolicyFactory()
        version = _publish(policy, "1.0", MARCH)
        version.superseded_by = version

        with pytest.raises(ValidationError, match="supersede itself"):
            version.clean()

    def test_a_retired_policy_keeps_its_versions_readable(self):
        policy = PolicyFactory(name="Old travel policy")
        _publish(policy, "1.0", MARCH)
        policy.is_active = False
        policy.save()

        assert services.in_force_on(policy, dt.date(2026, 5, 1)).label == "1.0"


class TestTheLibrary:
    def test_it_pairs_each_policy_with_what_is_in_force(self):
        one = PolicyFactory(name="Disciplinary")
        _publish(one, "2.0", MARCH)
        PolicyFactory(name="Travel")

        rows = services.library(on=dt.date(2026, 5, 1))

        assert [(r["policy"].name, r["version"].label if r["version"] else None) for r in rows] == [
            ("Disciplinary", "2.0"),
            ("Travel", None),
        ]

    def test_a_policy_with_nothing_published_is_listed_rather_than_hidden(self):
        """It is a gap, and a gap that is invisible is one nobody fills."""
        PolicyFactory(name="Travel")

        assert services.library()[0]["version"] is None

    def test_a_retired_policy_is_not_in_the_library(self):
        PolicyFactory(name="Old travel policy", is_active=False)

        assert services.library() == []

    def test_it_asks_the_database_twice_however_many_policies_there_are(self, django_assert_num_queries):
        """The obvious implementation asks for the current version per policy,
        which is fine for three and is twenty queries for twenty."""
        for n in range(6):
            _publish(PolicyFactory(name=f"Policy {n}"), "1.0", MARCH)

        with django_assert_num_queries(2):
            services.library(on=dt.date(2026, 5, 1))

    def test_published_finds_policies_with_a_version_and_not_the_others(self):
        """Exists, not a LEFT JOIN. The join version matches policies with no
        versions at all, which is the opposite of what it says."""
        with_version = PolicyFactory(name="Disciplinary")
        _publish(with_version, "1.0", MARCH)
        PolicyFactory(name="Travel")

        assert [p.name for p in Policy.objects.published()] == ["Disciplinary"]

    def test_a_policy_reads_as_its_name(self):
        assert str(PolicyFactory(name="Disciplinary procedure")) == "Disciplinary procedure"

    def test_a_version_reads_as_the_policy_and_the_label_and_names_no_file(self):
        """A filename is a display string, not an identifier, and this reaches
        the admin and the logs."""
        version = _publish(PolicyFactory(name="Disciplinary procedure"), "2.0", MARCH)

        assert str(version) == "Disciplinary procedure 2.0"
        assert "handbook.pdf" not in str(version)

    def test_a_duplicate_label_is_a_refusal_rather_than_a_database_error(self):
        """The unique constraint would catch it, but as a 500 rather than as a
        sentence somebody can act on."""
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)

        with pytest.raises(ValidationError) as refusal:
            _publish(policy, "1.0", SEPTEMBER)

        assert refusal.value.code == "label_already_used"

    def test_a_version_superseded_by_another_passes_the_model_check(self):
        policy = PolicyFactory()
        first = _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)
        first.refresh_from_db()

        first.clean()  # does not raise

        assert first.superseded_by is not None

"""Statutory identifier formats.

Checked at entry because a malformed TIN is not discovered until a return is
rejected, and by then it is a filing problem rather than a typo.
"""

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.people.validators import validate_nin, validate_phone, validate_rsa_pin, validate_tin


class TestNin:
    def test_eleven_digits_is_valid(self):
        validate_nin("12345678901")

    @pytest.mark.parametrize("value", ["", "1234567890", "123456789012", "1234567890x", "12345 67890"])
    def test_anything_else_is_not(self, value):
        with pytest.raises(ValidationError) as exc:
            validate_nin(value)
        assert exc.value.code == "invalid_nin"


class TestTin:
    @pytest.mark.parametrize("value", ["1234567890", "12345678901234", "12345678-0001"])
    def test_both_formats_still_in_circulation_are_accepted(self, value):
        validate_tin(value)

    @pytest.mark.parametrize("value", ["", "123", "1234567-001", "abcdefghij"])
    def test_a_malformed_tin_is_refused(self, value):
        with pytest.raises(ValidationError) as exc:
            validate_tin(value)
        assert exc.value.code == "invalid_tin"


class TestRsaPin:
    def test_pen_and_twelve_digits(self):
        validate_rsa_pin("PEN123456789012")

    @pytest.mark.parametrize("value", ["", "PEN12345678901", "123456789012", "pen123456789012"])
    def test_anything_else_is_refused(self, value):
        with pytest.raises(ValidationError) as exc:
            validate_rsa_pin(value)
        assert exc.value.code == "invalid_rsa_pin"


class TestPhone:
    @pytest.mark.parametrize("value", ["08031234567", "0803 123 4567", "+234 803 123 4567", "+2348031234567"])
    def test_numbers_arrive_in_several_shapes_and_all_of_them_work(self, value):
        validate_phone(value)

    @pytest.mark.parametrize("value", ["", "12345", "not a number"])
    def test_a_non_number_is_refused(self, value):
        with pytest.raises(ValidationError) as exc:
            validate_phone(value)
        assert exc.value.code == "invalid_phone"

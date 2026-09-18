"""Constants the leave module is built on.

The statutory floor is here rather than in a model so that it is one line to
find when somebody asks where the number comes from, and one line to change if
the law does.
"""

from decimal import Decimal

#: Paid annual leave the Labour Act requires, in working days, after twelve
#: months' continuous service.
#:
#: This is a floor and not the policy. The Group grants more, and what it grants
#: is Phibi's to state - see the Stage 4 preamble in docs/02-ROADMAP.md. What
#: this constant is for is refusing a configuration that goes *under* the law,
#: which is a mistake nobody would make deliberately and which nothing else would
#: catch.
STATUTORY_ANNUAL_LEAVE_DAYS = Decimal("6.0")

#: Leave is counted in working days to one decimal place. Not an integer,
#: because a half-day is a real unit and somebody taking a morning for a clinic
#: appointment should not spend a whole day; not a float, because money-shaped
#: quantities that people argue about should not be stored in binary fractions.
DAYS_DECIMAL_PLACES = 1
DAYS_MAX_DIGITS = 5

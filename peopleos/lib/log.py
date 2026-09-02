"""Logging helper.

Never log personal data. Log identifiers:

    logger.info("updated person id=%s", person.pk)     # correct
    logger.info(f"updated {person.legal_name}")        # never

Lazy %s formatting is required - ``scripts/guardrails.py`` rejects f-strings in log
calls, because they are how names end up in a log aggregator.
"""

import logging


def getLogger(name: str) -> logging.Logger:  # noqa: N802 - matches the house helper
    """Return the project logger for ``name``, conventionally ``__name__``."""
    return logging.getLogger(name)

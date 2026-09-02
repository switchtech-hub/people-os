import logging

from peopleos.lib.log import getLogger


def test_returns_a_logger_named_for_the_module():
    logger = getLogger("peopleos.lib.tests")
    assert isinstance(logger, logging.Logger)
    assert logger.name == "peopleos.lib.tests"

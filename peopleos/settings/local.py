"""Local development. Never used in staging or production."""

from peopleos.settings.common import *  # noqa: F401,F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

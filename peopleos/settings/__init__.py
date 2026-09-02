"""Environment-based settings loading.

``DJANGO_ENV`` selects the module: local (default), test, or production.
Point ``DJANGO_SETTINGS_MODULE`` either at this package, or directly at one of the
concrete modules — both work.
"""

import importlib
import os

_ENV = os.environ.get("DJANGO_ENV", "local")

try:
    _module = importlib.import_module(f"peopleos.settings.{_ENV}")
except ModuleNotFoundError as exc:  # pragma: no cover - configuration error
    raise ImportError(
        f"DJANGO_ENV={_ENV!r} does not match a settings module. " f"Expected one of: local, test, production."
    ) from exc

globals().update({key: value for key, value in vars(_module).items() if key.isupper()})

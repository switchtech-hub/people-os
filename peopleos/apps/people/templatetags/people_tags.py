"""Template helpers for the people screens."""

from typing import Any

from django import template

register = template.Library()


@register.filter
def dict_get(mapping: dict, key: Any) -> Any:
    """Look a key up in a dict from a template.

    The org chart is built as {supervisor id -> rows} in one pass so the whole
    tree costs a fixed number of queries. Rendering it needs a lookup by key,
    which Django's template language cannot do on its own.
    """
    if not isinstance(mapping, dict):
        return None
    return mapping.get(key)

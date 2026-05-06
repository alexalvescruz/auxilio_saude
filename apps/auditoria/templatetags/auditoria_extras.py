from __future__ import annotations

import json

from django import template

register = template.Library()


@register.filter
def get_item(mapping, key):
    if isinstance(mapping, dict):
        return mapping.get(key)
    return None


@register.filter
def has_item(mapping, key):
    return isinstance(mapping, dict) and key in mapping


@register.filter
def pretty_json(value):
    if value in (None, ""):
        return ""
    try:
        formatted = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    except TypeError:
        formatted = str(value)
    return formatted

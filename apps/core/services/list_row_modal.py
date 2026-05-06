from __future__ import annotations

import base64
import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db.models import Model
from django.utils import timezone

EMPTY_VALUE = "--"


def format_modal_value(value: Any) -> str:
    if value is None:
        return EMPTY_VALUE

    if isinstance(value, str):
        clean = value.strip()
        return clean if clean else EMPTY_VALUE

    if isinstance(value, bool):
        return "Sim" if value else "Não"

    if isinstance(value, datetime):
        resolved = timezone.localtime(value) if timezone.is_aware(value) else value
        return resolved.strftime("%d/%m/%Y %H:%M:%S")

    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, Model):
        return format_modal_value(str(value))

    if isinstance(value, (list, tuple, set)):
        values = [format_modal_value(item) for item in value]
        values = [item for item in values if item and item != EMPTY_VALUE]
        return ", ".join(values) if values else EMPTY_VALUE

    return str(value)


def build_modal_field(
    *,
    label: str,
    value: Any,
    full_width: bool = False,
    multiline: bool = False,
    render_html: bool = False,
) -> dict[str, Any]:
    display_value = format_modal_value(value)
    is_multiline = multiline or ("\n" in display_value) or len(display_value) > 140
    return {
        "label": label,
        "value": display_value,
        "full_width": full_width or is_multiline,
        "multiline": is_multiline,
        "render_html": bool(render_html),
    }


def build_modal_section(title: str, fields: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "title": title,
        "fields": [field for field in fields if field and field.get("label")],
    }


def encode_modal_payload(*, title: str, sections: list[dict[str, Any]]) -> str:
    payload = {
        "title": title,
        "sections": [section for section in sections if section.get("fields")],
    }
    raw_json = json.dumps(payload, ensure_ascii=False)
    return base64.b64encode(raw_json.encode("utf-8")).decode("ascii")

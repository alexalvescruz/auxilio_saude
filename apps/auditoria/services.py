from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from django.core.files.base import File
from django.db import models

from .context import get_current_request
from .models import AuditEvent


def _normalize_value(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, File):
        return value.name or ""
    if isinstance(value, models.Model):
        return value.pk
    if isinstance(value, dict):
        return {str(k): _normalize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_normalize_value(v) for v in value]
    return value


def snapshot_instance(instance: models.Model, fields: list[str]) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for field_name in fields:
        raw_value = getattr(instance, field_name, None)
        snapshot[field_name] = _normalize_value(raw_value)
    return snapshot


def compute_changed_fields(before: dict[str, Any], after: dict[str, Any]) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    changed = []
    before_changed: dict[str, Any] = {}
    after_changed: dict[str, Any] = {}
    for field_name, after_value in after.items():
        before_value = before.get(field_name)
        if before_value != after_value:
            changed.append(field_name)
            before_changed[field_name] = before_value
            after_changed[field_name] = after_value
    return changed, before_changed, after_changed


def _resolve_modulo_tela(request, fallback_modulo: str) -> tuple[str, str]:
    if not request:
        return fallback_modulo, ""

    resolver_match = getattr(request, "resolver_match", None)
    if not resolver_match:
        return fallback_modulo, ""

    modulo = resolver_match.namespace or fallback_modulo
    tela = resolver_match.url_name or ""
    return modulo, tela


def _request_common_context(request) -> dict[str, Any]:
    if not request:
        return {
            "request_id": "",
            "method": "",
            "path": "",
            "query_string": "",
            "ip_address": None,
            "user_agent": "",
        }

    query_string = request.META.get("QUERY_STRING", "")
    user_agent = request.META.get("HTTP_USER_AGENT", "")[:255]
    ip_address = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR")
    return {
        "request_id": (getattr(request, "audit_request_id", "") or ""),
        "method": (getattr(request, "method", "") or ""),
        "path": ((getattr(request, "path", "") or "")[:255]),
        "query_string": query_string[:255],
        "ip_address": ip_address or None,
        "user_agent": user_agent,
    }


def log_event(
    *,
    modulo: str,
    acao: str,
    status: str = cast(str, AuditEvent.StatusChoices.SUCCESS),
    tela: str = "",
    entidade_tipo: str = "",
    entidade_id: str = "",
    entidade_label: str = "",
    changed_fields: list[str] | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    observacao: str = "",
    request=None,
    actor=None,
    actor_login: str = "",
    actor_nome: str = "",
) -> None:
    req = request or get_current_request()
    context = _request_common_context(req)

    if actor is None and req and getattr(req, "user", None) and req.user.is_authenticated:
        actor = req.user

    resolved_modulo, resolved_tela = _resolve_modulo_tela(req, fallback_modulo=modulo)
    if tela:
        resolved_tela = tela

    login = actor_login
    nome = actor_nome
    if actor is not None:
        login = login or getattr(actor, "username", "")
        nome = nome or (actor.get_full_name().strip() if hasattr(actor, "get_full_name") else "")

    try:
        AuditEvent.objects.create(
            request_id=context["request_id"],
            actor=actor,
            actor_login=(login or "")[:150],
            actor_nome=(nome or "")[:255],
            modulo=(resolved_modulo or "sistema")[:80],
            tela=(resolved_tela or "")[:120],
            acao=acao,
            status=status,
            entidade_tipo=(entidade_tipo or "")[:120],
            entidade_id=str(entidade_id or "")[:64],
            entidade_label=(entidade_label or "")[:255],
            changed_fields=changed_fields or [],
            before_data=_normalize_value(before_data or {}),
            after_data=_normalize_value(after_data or {}),
            observacao=observacao or "",
            method=context["method"],
            path=context["path"],
            query_string=context["query_string"],
            ip_address=context["ip_address"],
            user_agent=context["user_agent"],
        )
    except Exception:
        # Auditoria não deve quebrar o fluxo principal da aplicação.
        return

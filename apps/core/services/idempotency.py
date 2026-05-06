from __future__ import annotations

from hashlib import sha256

from django.core.cache import cache

DEFAULT_IDEMPOTENCY_TTL_SECONDS = 120


def get_request_idempotency_key(request, *, fallback_to_request_id: bool = False) -> str:
    if not request:
        return ""
    header_key = (request.headers.get("X-Idempotency-Key", "") or "").strip()
    body_key = (request.POST.get("_idempotency_key", "") or "").strip()
    key = body_key or header_key
    if key:
        return key
    if fallback_to_request_id:
        return (getattr(request, "audit_request_id", "") or "").strip()
    return ""


def _build_cache_key(*, scope: str, actor_id: int | str, resource_id: int | str, key: str) -> str:
    digest = sha256((key or "").encode("utf-8")).hexdigest()
    return f"idempotency:{scope}:{actor_id}:{resource_id}:{digest}"


def reserve_idempotency_key(
    *,
    scope: str,
    actor_id: int | str,
    resource_id: int | str,
    key: str,
    ttl_seconds: int = DEFAULT_IDEMPOTENCY_TTL_SECONDS,
) -> bool:
    normalized_key = (key or "").strip()
    if not normalized_key:
        return True
    timeout = max(int(ttl_seconds), 1)
    cache_key = _build_cache_key(
        scope=scope,
        actor_id=actor_id,
        resource_id=resource_id,
        key=normalized_key,
    )
    return bool(cache.add(cache_key, "1", timeout=timeout))


def release_idempotency_key(
    *,
    scope: str,
    actor_id: int | str,
    resource_id: int | str,
    key: str,
) -> None:
    normalized_key = (key or "").strip()
    if not normalized_key:
        return
    cache_key = _build_cache_key(
        scope=scope,
        actor_id=actor_id,
        resource_id=resource_id,
        key=normalized_key,
    )
    cache.delete(cache_key)

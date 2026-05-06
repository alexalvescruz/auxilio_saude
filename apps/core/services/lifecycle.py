from __future__ import annotations

from typing import Any, Protocol

from django.core.exceptions import ValidationError
from django.utils import timezone


class LifecycleEntity(Protocol):
    ativo: bool
    criado_por: Any
    alterado_por: Any
    encerrado_por: Any
    encerrado_em: Any
    vigencia_inicio: Any
    vigencia_fim: Any


def aplicar_auditoria_e_vigencia(
    entidade: LifecycleEntity,
    *,
    usuario: Any,
    previous_entidade: LifecycleEntity | None = None,
) -> None:
    now = timezone.now()
    today = timezone.localdate()

    if previous_entidade is None:
        entidade.criado_por = usuario
        entidade.vigencia_inicio = today

    entidade.alterado_por = usuario

    if entidade.ativo:
        entidade.encerrado_por = None
        entidade.encerrado_em = None
        entidade.vigencia_fim = None
    elif previous_entidade is None or previous_entidade.ativo or entidade.encerrado_em is None:
        entidade.encerrado_por = usuario
        entidade.encerrado_em = now
        entidade.vigencia_fim = today

    validar_consistencia_vigencia(entidade)


def validar_consistencia_vigencia(entidade: LifecycleEntity) -> None:
    errors: dict[str, str] = {}

    if entidade.ativo:
        if entidade.vigencia_fim is not None:
            errors["vigencia_fim"] = (
                "Entidade ativa não pode ter vigencia_fim preenchida."
            )
        if entidade.encerrado_por is not None:
            errors["encerrado_por"] = (
                "Entidade ativa não pode ter encerrado_por preenchido."
            )
        if entidade.encerrado_em is not None:
            errors["encerrado_em"] = (
                "Entidade ativa não pode ter encerrado_em preenchido."
            )
    else:
        if entidade.vigencia_fim is None:
            errors["vigencia_fim"] = (
                "Entidade inativa deve ter vigencia_fim preenchida."
            )
        if entidade.encerrado_por is None:
            errors["encerrado_por"] = (
                "Entidade inativa deve ter encerrado_por preenchido."
            )
        if entidade.encerrado_em is None:
            errors["encerrado_em"] = (
                "Entidade inativa deve ter encerrado_em preenchido."
            )

    if errors:
        raise ValidationError(errors)


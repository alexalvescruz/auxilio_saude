from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from django.core.exceptions import ValidationError
from django.db.models import Model


def validar_vinculo_unico_funcionario(
    *,
    funcionarios: Any,
    vinculo_model: type[Model],
    entity_field: str,
    entity_label_attr: str = "descricao",
    instance: Model | None = None,
    conflito_prefix: str,
    conflito_suffix: str,
) -> Any:
    if not funcionarios:
        return funcionarios

    conflitos = vinculo_model.objects.select_related(entity_field, "funcionario").filter(
        funcionario__in=funcionarios
    )
    if instance is not None and instance.pk:
        conflitos = conflitos.exclude(**{entity_field: instance})

    if conflitos.exists():
        detalhes: list[str] = []
        for vinculo in conflitos:
            funcionario_username = vinculo.funcionario.username
            entidade = getattr(vinculo, entity_field)
            entidade_label = getattr(entidade, entity_label_attr, str(entidade))
            detalhes.append(f"{funcionario_username} ({entidade_label})")

        raise ValidationError(f"{conflito_prefix}: {', '.join(detalhes)}. {conflito_suffix}")

    return funcionarios


def sincronizar_vinculos_funcionarios(
    *,
    entity: Model,
    funcionarios: Any,
    vinculo_model: type[Model],
    entity_field: str,
) -> None:
    selected_ids = _extract_selected_ids(funcionarios)
    current_qs = vinculo_model.objects.filter(**{entity_field: entity})
    current_ids = set(current_qs.values_list("funcionario_id", flat=True))

    current_qs.exclude(funcionario_id__in=selected_ids).delete()

    for funcionario_id in selected_ids - current_ids:
        vinculo_model.objects.create(**{entity_field: entity, "funcionario_id": funcionario_id})


def _extract_selected_ids(funcionarios: Any) -> set[int]:
    if hasattr(funcionarios, "values_list"):
        return set(funcionarios.values_list("id", flat=True))

    if isinstance(funcionarios, Iterable):
        ids: set[int] = set()
        for item in funcionarios:
            if isinstance(item, int):
                ids.add(item)
                continue
            item_id = getattr(item, "id", None)
            if isinstance(item_id, int):
                ids.add(item_id)
        return ids

    return set()


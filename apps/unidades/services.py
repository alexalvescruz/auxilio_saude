from __future__ import annotations

from datetime import date

from apps.unidades.models import UnidadeFuncionario


def _cargo_prioridade(cargo) -> tuple[int, int, str]:
    if cargo is None:
        return 3, 9999, ""

    descricao = (cargo.descricao or "").casefold()
    if cargo.is_comissionado and cargo.is_comando:
        return 0, cargo.profundidade_hierarquia(), descricao
    if cargo.is_comissionado:
        return 1, 9999, descricao
    return 2, 9999, descricao


def _data_nascimento(usuario) -> date:
    perfil = getattr(usuario, "perfil", None)
    if perfil and getattr(perfil, "data_nascimento", None):
        return perfil.data_nascimento
    return date.max


def resolver_gestor_unidade(unidade):
    if unidade is None:
        return None

    vinculos = list(
        UnidadeFuncionario.objects.filter(
            unidade=unidade,
            funcionario__is_active=True,
        )
        .select_related(
            "funcionario",
            "funcionario__perfil",
            "funcionario__vinculo_cargo__cargo",
        )
        .order_by("id")
    )
    if not vinculos:
        return None

    vinculos_comissionados = []
    for vinculo in vinculos:
        cargo = getattr(getattr(vinculo.funcionario, "vinculo_cargo", None), "cargo", None)
        if cargo and cargo.is_comissionado:
            vinculos_comissionados.append(vinculo)

    candidatos = vinculos_comissionados or vinculos
    candidatos.sort(
        key=lambda vinculo: (
            *_cargo_prioridade(getattr(getattr(vinculo.funcionario, "vinculo_cargo", None), "cargo", None)),
            _data_nascimento(vinculo.funcionario),
            vinculo.criado_em,
            vinculo.funcionario.username,
            vinculo.funcionario.pk,
        )
    )
    return candidatos[0].funcionario


def resolver_gestor_unidade_superior(*, unidade=None, usuario=None):
    unidade_base = unidade or getattr(getattr(usuario, "vinculo_unidade", None), "unidade", None)
    unidade_superior = getattr(unidade_base, "unidade_vinculada", None)
    return unidade_superior, resolver_gestor_unidade(unidade_superior)


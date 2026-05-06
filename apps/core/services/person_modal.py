"""
Utilitário para construir os dados de um usuário destinados à modal de resumo de pessoa.
Reutilizável em qualquer tela do sistema que exiba links de pessoas.
"""
from __future__ import annotations

from typing import Any

from apps.core.user_display import format_cargo_display_name


def build_person_modal_data(user) -> dict[str, Any] | None:
    """
    Retorna um dict com os dados do usuário formatados para a modal sgp-person-modal.
    Retorna None se user for None.
    """
    if not user:
        return None

    perfil = getattr(user, "perfil", None)

    foto_url = ""
    if perfil and getattr(perfil, "foto_perfil", None):
        try:
            foto_url = perfil.foto_perfil.url
        except (ValueError, AttributeError):
            foto_url = ""

    vinculo_unidade = getattr(user, "vinculo_unidade", None)
    unidade_obj = getattr(vinculo_unidade, "unidade", None) if vinculo_unidade else None
    unidade_sigla = (getattr(unidade_obj, "sigla", "") or "").strip()
    unidade_nome = (getattr(unidade_obj, "descricao", "") or getattr(unidade_obj, "nome", "") or "").strip()

    vinculo_cargo = getattr(user, "vinculo_cargo", None)
    cargo_obj = getattr(vinculo_cargo, "cargo", None) if vinculo_cargo else None
    cargo = format_cargo_display_name(
        getattr(cargo_obj, "descricao", "") or getattr(cargo_obj, "nome", "") or ""
    )

    login_ad = (getattr(perfil, "login_ad", "") or "").strip() or user.username
    matricula = (getattr(perfil, "matricula", "") or "").strip()
    email = (getattr(user, "email", "") or "").strip()

    nome = (user.get_full_name() or "").strip() or user.username

    return {
        "id": user.pk,
        "nome": nome or "--",
        "matricula": matricula or "--",
        "login_ad": login_ad or "--",
        "email_corporativo": email or "--",
        "cargo": cargo or "--",
        "unidade": unidade_nome or unidade_sigla or "--",
        "unidade_sigla": unidade_sigla or unidade_nome or "--",
        "unidade_nome_completo": unidade_nome or unidade_sigla or "--",
        "foto_url": foto_url,
    }

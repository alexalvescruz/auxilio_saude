from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from difflib import get_close_matches
from threading import Thread
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from apps.cargos.models import Cargo, CargoFuncionario
from apps.core.services.lifecycle import aplicar_auditoria_e_vigencia
from apps.core.services.system_parameters import get_usuarios_sgp_sync_horario_execucao_diaria
from apps.unidades.models import UnidadeAdministrativa, UnidadeFuncionario

from .models import UsuarioPerfil
from .puma_automation import (
    ProjetoPumaPlaywrightService,
    ProjetoPumaUnidadesAdministrativasPlaywrightService,
)
from .sgp_sync_models import (
    UsuarioSGPSyncExecucao,
    UsuarioSGPSyncLinha,
    UsuarioSGPSyncMudanca,
    UsuarioSGPSyncSnapshot,
)
from .sgp_sync_parser import (
    ParsedSgpRow,
    ParsedSgpSnapshot,
    ParsedSgpUnidadeAdministrativaRow,
    parse_sgp_unidades_administrativas_excel,
    parse_sgp_usuario_excel,
)

_SGP_UNIDADE_GRUPOS = tuple(choice for choice, _ in UnidadeAdministrativa.GrupoChoices.choices)
_SIGLA_HIERARCHY_RE = re.compile(r"^SGP\s*[- ]?\s*(\d+(?:\.\d+)*)", flags=re.IGNORECASE)


class UsuariosSGPSyncBusyError(RuntimeError):
    pass


def _append_log(execucao: UsuarioSGPSyncExecucao, message: str) -> None:
    logs = list(execucao.log_linhas or [])
    logs.append(f"{timezone.localtime().strftime('%d/%m/%Y %H:%M:%S')} - {message}")
    execucao.log_linhas = logs[-200:]


def _append_log_persisted(execucao_id: int, message: str) -> None:
    with transaction.atomic():
        execucao = UsuarioSGPSyncExecucao.objects.select_for_update().get(pk=execucao_id)
        _append_log(execucao, message)
        execucao.save(update_fields=["log_linhas", "alterado_em"])


def _append_logs_persisted(execucao_id: int, messages: list[str]) -> None:
    for message in messages:
        _append_log_persisted(execucao_id, message)


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_single_spaces(value: Any) -> str:
    return " ".join(_normalize_text(value).split())


def _normalize_lookup_key(value: Any) -> str:
    normalized = unicodedata.normalize("NFKD", _normalize_text(value))
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.replace("–", "-").replace("—", "-").replace("\xa0", " ")
    cleaned = "".join(ch if ch.isalnum() or ch in {" ", "-"} else " " for ch in normalized.casefold())
    return " ".join(cleaned.split())


def _split_full_name(full_name: str) -> tuple[str, str]:
    normalized = _normalize_text(full_name)
    if not normalized:
        return "", ""
    parts = normalized.split()
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _serialize_user_state(user) -> dict[str, str]:
    perfil = getattr(user, "perfil", None)
    vinculo_cargo = getattr(user, "vinculo_cargo", None)
    vinculo_unidade = getattr(user, "vinculo_unidade", None)
    data_nascimento = getattr(perfil, "data_nascimento", None)
    data_ingresso_tjsp = getattr(perfil, "data_ingresso_tjsp", None)
    data_desligamento_tjsp = getattr(perfil, "data_desligamento_tjsp", None)
    return {
        "username": _normalize_text(user.username),
        "login_ad": _normalize_text(getattr(perfil, "login_ad", "")),
        "matricula": _normalize_text(getattr(perfil, "matricula", "")),
        "nome_completo": _normalize_text(user.get_full_name()),
        "email_corporativo": _normalize_text(user.email),
        "data_nascimento": data_nascimento.strftime("%Y-%m-%d") if data_nascimento else "",
        "data_ingresso_tjsp": data_ingresso_tjsp.strftime("%Y-%m-%d") if data_ingresso_tjsp else "",
        "endereco": _normalize_text(getattr(perfil, "endereco", "")),
        "telefone": _normalize_text(getattr(perfil, "telefone", "")),
        "cargo": _normalize_text(getattr(getattr(vinculo_cargo, "cargo", None), "descricao", "")),
        "unidade": _normalize_text(getattr(getattr(vinculo_unidade, "unidade", None), "descricao", "")),
        "is_active": "Sim" if user.is_active else "Não",
        "data_desligamento_tjsp": (
            data_desligamento_tjsp.strftime("%Y-%m-%d") if data_desligamento_tjsp else ""
        ),
    }


def _serialize_unidade_state(unidade: UnidadeAdministrativa) -> dict[str, str]:
    return {
        "descricao": _normalize_text(unidade.descricao),
        "sigla": _normalize_text(unidade.sigla),
        "grupo": _normalize_text(unidade.grupo),
        "codigo_integracao": _normalize_text(unidade.codigo_integracao),
        "lotacao_data_inicial": (
            unidade.lotacao_data_inicial.strftime("%Y-%m-%d") if unidade.lotacao_data_inicial else ""
        ),
        "lotacao_data_final": unidade.lotacao_data_final.strftime("%Y-%m-%d") if unidade.lotacao_data_final else "",
        "unidade_vinculada": _normalize_text(getattr(unidade.unidade_vinculada, "descricao", "")),
        "telefone": _normalize_text(unidade.telefone),
        "ramal": _normalize_text(unidade.ramal),
        "is_active": "Sim" if unidade.ativo else "Não",
    }


def _extract_sigla_from_descricao(descricao: str) -> str:
    normalized = _normalize_text(descricao).replace("–", "-").replace("—", "-")
    if " - " in normalized:
        return normalized.split(" - ", 1)[0].strip()
    if normalized.upper().startswith("SGP"):
        return "SGP"
    return ""


def _normalize_unidade_sigla(sigla: str, descricao: str) -> str:
    candidate = _normalize_text(sigla) or _extract_sigla_from_descricao(descricao)
    candidate = candidate.replace("–", "-").replace("—", "-").replace("\xa0", " ")
    candidate = " ".join(candidate.split()).upper()
    candidate = re.sub(r"^SGP\s*-\s*(?=\d)", "SGP ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"^SGP-(?=\d)", "SGP ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"^SGP\s+-\s+", "SGP ", candidate, flags=re.IGNORECASE)
    return candidate.strip(" -")


def _with_sigla_suffix(base_sigla: str, suffix: str) -> str:
    suffix = _normalize_text(suffix).upper() or "UA"
    max_base_length = max(1, 30 - len(suffix) - 1)
    trimmed_base = (base_sigla or "SGP")[:max_base_length].rstrip(" -")
    return f"{trimmed_base}-{suffix}"


def _build_unique_unidade_sigla(
    *,
    desired_sigla: str,
    codigo_integracao: str,
    unidade_atual: UnidadeAdministrativa | None,
) -> str:
    candidate = desired_sigla or "SGP"
    suffixes = [
        _normalize_text(codigo_integracao)[-6:],
        _normalize_text(codigo_integracao)[-4:],
        "UA",
    ]
    attempts = [candidate]
    attempts.extend(_with_sigla_suffix(candidate, suffix) for suffix in suffixes if suffix)
    seen: set[str] = set()
    for current_candidate in attempts:
        normalized_candidate = _normalize_text(current_candidate).upper()
        if not normalized_candidate or normalized_candidate in seen:
            continue
        seen.add(normalized_candidate)
        conflict = UnidadeAdministrativa.objects.exclude(
            pk=getattr(unidade_atual, "pk", None)
        ).filter(sigla__iexact=normalized_candidate).exists()
        if not conflict:
            return normalized_candidate
    raise RuntimeError(
        "Não foi possível gerar uma sigla única para a unidade "
        f"{_normalize_text(desired_sigla) or _normalize_text(codigo_integracao) or '--'}."
    )


def _derive_unidade_grupo(row: ParsedSgpUnidadeAdministrativaRow) -> str:
    source = _normalize_text(row.sigla) or _extract_sigla_from_descricao(row.descricao)
    match = _SIGLA_HIERARCHY_RE.match(source)
    if not match:
        return str(UnidadeAdministrativa.GrupoChoices.SGP)
    nivel = match.group(1).split(".", 1)[0]
    mapping = {
        "1": str(UnidadeAdministrativa.GrupoChoices.SGP_1),
        "2": str(UnidadeAdministrativa.GrupoChoices.SGP_2),
        "3": str(UnidadeAdministrativa.GrupoChoices.SGP_3),
        "4": str(UnidadeAdministrativa.GrupoChoices.SGP_4),
        "5": str(UnidadeAdministrativa.GrupoChoices.SGP_5),
        "6": str(UnidadeAdministrativa.GrupoChoices.SGP_6),
    }
    return mapping.get(nivel, str(UnidadeAdministrativa.GrupoChoices.SGP))


def _get_unidade_depth(row: ParsedSgpUnidadeAdministrativaRow) -> int:
    source = _normalize_text(row.sigla) or _extract_sigla_from_descricao(row.descricao)
    match = _SIGLA_HIERARCHY_RE.match(source)
    if not match:
        return 0
    return len(match.group(1).split("."))


def _resolve_existing_unidade(row: ParsedSgpUnidadeAdministrativaRow) -> UnidadeAdministrativa | None:
    if row.codigo_integracao:
        unidade = UnidadeAdministrativa.objects.filter(codigo_integracao=row.codigo_integracao).order_by("-ativo", "id").first()
        if unidade is not None:
            return unidade
    if row.descricao:
        unidade = UnidadeAdministrativa.objects.filter(descricao__iexact=row.descricao).first()
        if unidade is not None:
            return unidade
    sigla_normalizada = _normalize_unidade_sigla(row.sigla, row.descricao)
    if sigla_normalizada:
        return UnidadeAdministrativa.objects.filter(sigla__iexact=sigla_normalizada).first()
    return None


def _resolve_parent_unidade(row: ParsedSgpUnidadeAdministrativaRow) -> UnidadeAdministrativa | None:
    parent_name = _normalize_text(row.unidade_vinculada_nome)
    if not parent_name or _normalize_lookup_key(parent_name) == "grupo sgp":
        return None
    return UnidadeAdministrativa.objects.filter(descricao__iexact=parent_name).first()


def _get_unidade_source_key(unidade: UnidadeAdministrativa) -> str:
    codigo_integracao = _normalize_text(unidade.codigo_integracao)
    if codigo_integracao:
        return f"codigo:{codigo_integracao}"
    descricao = _normalize_lookup_key(unidade.descricao)
    if descricao:
        return f"descricao:{descricao}"
    return ""


def _diff_fields(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return [field for field in after.keys() if _normalize_text(before.get(field)) != _normalize_text(after.get(field))]


def _build_catalog_map(queryset, *, attr: str = "descricao") -> dict[str, Any]:
    catalog: dict[str, Any] = {}
    for item in queryset:
        label = _normalize_text(getattr(item, attr, ""))
        if not label:
            continue
        catalog.setdefault(_normalize_lookup_key(label), item)
    return catalog


_NAO_CONSTA_KEY = _normalize_lookup_key("Não Consta")


def _is_valor_vazio(value: str) -> bool:
    """Retorna True se o valor é vazio ou equivalente a 'Não Consta'."""
    normalized = _normalize_lookup_key(value)
    return not normalized or normalized == _NAO_CONSTA_KEY


def _normalize_cargo_descricao(value: str) -> str:
    return _normalize_single_spaces(value).upper()


def _sync_cargos_from_planilha(
    parsed: ParsedSgpSnapshot,
    *,
    logger: Callable[[str], None] | None = None,
) -> None:
    """Sincroniza cargos efetivos e comissionados a partir do snapshot parsed.

    Primeiro processa os cargos efetivos (cargo_nome), depois os comissionados
    (cargo_comissionado), marcando is_comissionado=True para estes últimos.
    """
    cargos_efetivos: set[str] = set()
    for row in parsed.rows:
        if not _is_valor_vazio(row.cargo_nome):
            cargos_efetivos.add(_normalize_cargo_descricao(row.cargo_nome))

    if logger and cargos_efetivos:
        logger(f"Sincronizando {len(cargos_efetivos)} cargo(s) efetivo(s) a partir da planilha.")

    with transaction.atomic():
        for descricao in sorted(cargos_efetivos):
            try:
                cargo = Cargo.objects.filter(descricao__iexact=descricao).first()
                if cargo is None:
                    novo_cargo = Cargo(descricao=descricao, is_comissionado=False, ativo=True)
                    aplicar_auditoria_e_vigencia(novo_cargo, usuario=None, previous_entidade=None)
                    novo_cargo.save()
                    if logger:
                        logger(f"Cargo efetivo incluído: {descricao}")
                else:
                    previous = Cargo.objects.get(pk=cargo.pk)
                    cargo.ativo = True
                    aplicar_auditoria_e_vigencia(cargo, usuario=None, previous_entidade=previous)
                    cargo.save()
                    if logger:
                        logger(f"Cargo efetivo atualizado: {descricao}")
            except Exception as exc:
                if logger:
                    logger(f"Erro ao sincronizar cargo efetivo '{descricao}': {exc}")

    cargos_comissionados: set[str] = set()
    for row in parsed.rows:
        if not _is_valor_vazio(row.cargo_comissionado):
            cargos_comissionados.add(_normalize_cargo_descricao(row.cargo_comissionado))

    if logger and cargos_comissionados:
        logger(f"Sincronizando {len(cargos_comissionados)} cargo(s) comissionado(s) a partir da planilha.")

    with transaction.atomic():
        for descricao in sorted(cargos_comissionados):
            try:
                cargo = Cargo.objects.filter(descricao__iexact=descricao).first()
                if cargo is None:
                    novo_cargo = Cargo(descricao=descricao, is_comissionado=True, ativo=True)
                    aplicar_auditoria_e_vigencia(novo_cargo, usuario=None, previous_entidade=None)
                    novo_cargo.save()
                    if logger:
                        logger(f"Cargo comissionado incluído: {descricao}")
                else:
                    previous = Cargo.objects.get(pk=cargo.pk)
                    cargo.is_comissionado = True
                    cargo.ativo = True
                    aplicar_auditoria_e_vigencia(cargo, usuario=None, previous_entidade=previous)
                    cargo.save()
                    if logger:
                        logger(f"Cargo comissionado atualizado: {descricao}")
            except Exception as exc:
                if logger:
                    logger(f"Erro ao sincronizar cargo comissionado '{descricao}': {exc}")


def _resolve_unidade_for_user(
    unidade_nome: str,
    unidade_sigla: str,
    unidade_catalog: dict[str, Any],
    unidade_sigla_ativa_catalog: dict[str, Any],
) -> UnidadeAdministrativa:
    """Resolve a unidade para o usuário pelo nome, com fallback por sigla vigente.

    Quando a unidade referenciada está encerrada (ativo=False) ou não é encontrada
    pelo nome, busca a unidade ativa com a mesma sigla da coluna sigla da planilha.
    """
    unidade = None
    try:
        unidade = _resolve_catalog_item(unidade_nome, unidade_catalog, entity_name="Unidade")
        if unidade.ativo:
            return unidade
    except RuntimeError:
        pass

    sigla_key = _normalize_lookup_key(_normalize_unidade_sigla(unidade_sigla, unidade_nome))
    if sigla_key and sigla_key in unidade_sigla_ativa_catalog:
        return unidade_sigla_ativa_catalog[sigla_key]

    if unidade is not None:
        raise RuntimeError(
            f"Unidade não localizado (encerrada sem substituta vigente com a mesma sigla): {unidade_nome}"
        )
    raise RuntimeError(f"Unidade não localizado: {unidade_nome}")


def _resolve_catalog_item(label: str, catalog: dict[str, Any], *, entity_name: str) -> Any:
    normalized = _normalize_lookup_key(label)
    if normalized in catalog:
        return catalog[normalized]
    candidates = get_close_matches(normalized, list(catalog.keys()), n=2, cutoff=0.88)
    if len(candidates) == 1:
        return catalog[candidates[0]]
    raise RuntimeError(f"{entity_name} não localizado: {label}")


def _get_latest_success_snapshot() -> UsuarioSGPSyncSnapshot | None:
    return (
        UsuarioSGPSyncSnapshot.objects.select_related("execucao")
        .filter(execucao__status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO)
        .order_by("-referencia_data", "-id")
        .first()
    )


def _ensure_no_active_execution() -> None:
    stale_timeout_minutes = max(
        int(getattr(settings, "USUARIOS_SGP_SYNC_STALE_TIMEOUT_MINUTES", 120) or 120),
        1,
    )
    stale_timeout = timedelta(minutes=stale_timeout_minutes)
    now = timezone.localtime(timezone.now())

    with transaction.atomic():
        active_execution = (
            UsuarioSGPSyncExecucao.objects.select_for_update()
            .filter(
                status__in=[
                    UsuarioSGPSyncExecucao.StatusChoices.ENFILEIRADO,
                    UsuarioSGPSyncExecucao.StatusChoices.PROCESSANDO,
                ]
            )
            .order_by("-criado_em", "-id")
            .first()
        )
        if active_execution is None:
            return

        heartbeat = active_execution.alterado_em or active_execution.iniciado_em or active_execution.criado_em
        if heartbeat and (now - timezone.localtime(heartbeat)) >= stale_timeout:
            active_execution.status = UsuarioSGPSyncExecucao.StatusChoices.ERRO
            active_execution.finalizado_em = now
            active_execution.mensagem = (
                "Execução marcada automaticamente como erro após timeout de inatividade "
                f"({stale_timeout_minutes} minuto(s))."
            )
            _append_log(
                active_execution,
                "Execução órfã detectada e encerrada automaticamente por timeout de inatividade.",
            )
            active_execution.save(
                update_fields=["status", "finalizado_em", "mensagem", "log_linhas", "alterado_em"]
            )
            return

        raise UsuariosSGPSyncBusyError(
            f"Já existe uma sincronização SGP em andamento (ID {active_execution.pk}). Aguarde a conclusão."
        )


def _normalize_existing_logins_to_lowercase(*, logger: Callable[[str], None] | None = None) -> None:
    user_model = get_user_model()
    updated_usernames = 0
    updated_logins_ad = 0
    skipped_conflicts = 0

    for user in user_model.objects.exclude(username="").only("id", "username").order_by("id").iterator():
        lowered_username = _normalize_text(user.username).lower()
        if not lowered_username or user.username == lowered_username:
            continue
        conflict = user_model.objects.exclude(pk=user.pk).filter(username__iexact=lowered_username).exists()
        if conflict:
            skipped_conflicts += 1
            if logger:
                logger(
                    f"Conflito ao normalizar username para minúsculas ({user.username} -> {lowered_username}); "
                    "registro ignorado."
                )
            continue
        user.username = lowered_username
        user.save(update_fields=["username"])
        updated_usernames += 1

    perfil_qs = UsuarioPerfil.objects.exclude(login_ad__isnull=True).exclude(login_ad="")
    for perfil in perfil_qs.only("id", "login_ad").order_by("id").iterator():
        lowered_login_ad = _normalize_text(perfil.login_ad).lower()
        if not lowered_login_ad or perfil.login_ad == lowered_login_ad:
            continue
        conflict = UsuarioPerfil.objects.exclude(pk=perfil.pk).filter(login_ad__iexact=lowered_login_ad).exists()
        if conflict:
            skipped_conflicts += 1
            if logger:
                logger(
                    f"Conflito ao normalizar login AD para minúsculas ({perfil.login_ad} -> {lowered_login_ad}); "
                    "registro ignorado."
                )
            continue
        perfil.login_ad = lowered_login_ad
        perfil.save(update_fields=["login_ad"])
        updated_logins_ad += 1

    if logger and (updated_usernames or updated_logins_ad or skipped_conflicts):
        logger(
            "Normalização de logins concluída: "
            f"usernames={updated_usernames}, login_ad={updated_logins_ad}, conflitos={skipped_conflicts}."
        )


def _normalize_existing_enderecos_whitespace(*, logger: Callable[[str], None] | None = None) -> None:
    updated_enderecos = 0
    for perfil in UsuarioPerfil.objects.exclude(endereco="").only("id", "endereco").order_by("id").iterator():
        normalized_endereco = _normalize_single_spaces(perfil.endereco)
        if not normalized_endereco or normalized_endereco == perfil.endereco:
            continue
        perfil.endereco = normalized_endereco
        perfil.save(update_fields=["endereco"])
        updated_enderecos += 1
    if logger and updated_enderecos:
        logger(f"Normalização de endereços concluída: endereços_atualizados={updated_enderecos}.")


def _mark_execution_processing(*, execucao_id: int, start_message: str) -> UsuarioSGPSyncExecucao:
    current_time = timezone.localtime(timezone.now())
    with transaction.atomic():
        execucao = UsuarioSGPSyncExecucao.objects.select_for_update().get(pk=execucao_id)
        if execucao.status == UsuarioSGPSyncExecucao.StatusChoices.ENFILEIRADO:
            execucao.status = UsuarioSGPSyncExecucao.StatusChoices.PROCESSANDO
            if execucao.iniciado_em is None:
                execucao.iniciado_em = current_time
            _append_log(execucao, start_message)
            execucao.save(update_fields=["status", "iniciado_em", "log_linhas", "alterado_em"])
        return execucao


def _mark_execution_error(*, execucao_id: int, message: str) -> UsuarioSGPSyncExecucao:
    with transaction.atomic():
        execucao = UsuarioSGPSyncExecucao.objects.select_for_update().get(pk=execucao_id)
        if execucao.status != UsuarioSGPSyncExecucao.StatusChoices.ERRO:
            execucao.status = UsuarioSGPSyncExecucao.StatusChoices.ERRO
            execucao.finalizado_em = timezone.localtime(timezone.now())
            execucao.mensagem = message
            _append_log(execucao, f"Falha na sincronização: {message}")
            execucao.save(update_fields=["status", "finalizado_em", "mensagem", "log_linhas", "alterado_em"])
        return execucao


def get_usuarios_sgp_schedule_info(*, now=None) -> dict[str, Any]:
    current_time = timezone.localtime(now or timezone.now())
    horario = get_usuarios_sgp_sync_horario_execucao_diaria()
    ja_executado_hoje = UsuarioSGPSyncExecucao.objects.filter(
        origem=UsuarioSGPSyncExecucao.OrigemChoices.AGENDADA,
        referencia_data=current_time.date(),
        status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
    ).exists()
    due_now = current_time.time().replace(second=0, microsecond=0) >= horario and not ja_executado_hoje
    return {
        "horario": horario,
        "ja_executado_hoje": ja_executado_hoje,
        "due_now": due_now,
        "agora": current_time,
    }


def _validate_execution_window(*, origem: str, force: bool, current_time) -> None:
    schedule_info = get_usuarios_sgp_schedule_info(now=current_time)
    if origem == UsuarioSGPSyncExecucao.OrigemChoices.AGENDADA and not force:
        if schedule_info["ja_executado_hoje"]:
            raise RuntimeError("A sincronização agendada da SGP já foi executada hoje.")
        if not schedule_info["due_now"]:
            horario = schedule_info["horario"].strftime("%H:%M")
            raise RuntimeError(f"O horário agendado da sincronização SGP ainda não foi alcançado. Programado para {horario}.")


def _create_execution(
    *,
    solicitado_por=None,
    origem: str,
    referencia_data,
    force: bool = False,
    now=None,
) -> UsuarioSGPSyncExecucao:
    current_time = timezone.localtime(now or timezone.now())
    _validate_execution_window(origem=origem, force=force, current_time=current_time)
    _ensure_no_active_execution()
    return UsuarioSGPSyncExecucao.objects.create(
        solicitado_por=solicitado_por if getattr(solicitado_por, "is_authenticated", False) else None,
        origem=origem,
        referencia_data=referencia_data,
        status=UsuarioSGPSyncExecucao.StatusChoices.ENFILEIRADO,
    )


def _resolve_existing_user(row: ParsedSgpRow):
    user_model = get_user_model()
    filters = Q()
    if row.matricula:
        filters |= Q(perfil__matricula=row.matricula)
    if row.login_ad:
        filters |= Q(perfil__login_ad__iexact=row.login_ad) | Q(username__iexact=row.login_ad)
    if not filters:
        return None
    matches = list(
        user_model.objects.select_related("perfil", "vinculo_cargo__cargo", "vinculo_unidade__unidade")
        .filter(filters)
        .distinct()
    )
    if len(matches) > 1:
        raise RuntimeError(
            "Mais de um usuário local corresponde à linha "
            f"(login={row.login_ad or '--'}, matrícula={row.matricula or '--'})."
        )
    return matches[0] if matches else None


def _ensure_profile_uniqueness(*, user, row: ParsedSgpRow) -> None:
    perfil_qs = UsuarioPerfil.objects.exclude(user=user)
    normalized_login_ad = _normalize_text(row.login_ad).lower()
    if normalized_login_ad and perfil_qs.filter(login_ad__iexact=normalized_login_ad).exists():
        raise RuntimeError(f"Já existe outro perfil com o login AD {normalized_login_ad}.")
    if row.matricula and perfil_qs.filter(matricula=row.matricula).exists():
        raise RuntimeError(f"Já existe outro perfil com a matrícula {row.matricula}.")


def _ensure_username_available(*, user, username: str) -> None:
    if not username:
        return
    user_model = get_user_model()
    exists = user_model.objects.exclude(pk=user.pk).filter(username__iexact=username).exists()
    if exists:
        raise RuntimeError(f"Já existe outro usuário com username {username}.")


def _sync_vinculos(user, *, cargo: Cargo, unidade: UnidadeAdministrativa) -> None:
    CargoFuncionario.objects.update_or_create(funcionario=user, defaults={"cargo": cargo})
    UnidadeFuncionario.objects.update_or_create(funcionario=user, defaults={"unidade": unidade})


def _apply_row_to_user(
    *,
    row: ParsedSgpRow,
    cargo: Cargo,
    unidade: UnidadeAdministrativa,
    referencia_data,
) -> tuple[str, Any, list[str], dict[str, str], dict[str, str]]:
    user = _resolve_existing_user(row)
    created = user is None
    user_model = get_user_model()
    normalized_login_ad = _normalize_text(row.login_ad).lower()
    if created:
        username = normalized_login_ad or f"sgp.{_normalize_text(row.matricula)}"
        username = username.lower()
        if not username:
            raise RuntimeError("A linha não possui login AD nem matrícula para criação do usuário.")
        if user_model.objects.filter(username__iexact=username).exists():
            raise RuntimeError(f"Já existe outro usuário com username {username}.")
        first_name, last_name = _split_full_name(row.nome_completo)
        user = user_model(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=_normalize_text(row.email_corporativo),
            is_active=True,
        )
        user.set_password(username)
        before_state: dict[str, str] = {}
        user.save()
        perfil = UsuarioPerfil.objects.get(user=user)
        perfil.deve_trocar_senha = True
    else:
        before_state = _serialize_user_state(user)
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)

    _ensure_profile_uniqueness(user=user, row=row)
    target_username = (normalized_login_ad or user.username).lower()
    _ensure_username_available(user=user, username=target_username)
    first_name, last_name = _split_full_name(row.nome_completo or before_state.get("nome_completo", ""))
    if target_username:
        user.username = target_username
    user.first_name = first_name
    user.last_name = last_name
    if row.email_corporativo:
        user.email = row.email_corporativo
    user.is_active = True
    user.save()

    perfil.login_ad = normalized_login_ad or None
    perfil.matricula = _normalize_text(row.matricula) or None
    if row.data_nascimento is not None:
        perfil.data_nascimento = row.data_nascimento
    if row.data_ingresso_tjsp is not None:
        perfil.data_ingresso_tjsp = row.data_ingresso_tjsp
    if row.endereco:
        perfil.endereco = _normalize_single_spaces(row.endereco)
    if row.telefone:
        perfil.telefone = _normalize_text(row.telefone)
    perfil.data_desligamento_tjsp = None
    perfil.save()
    _sync_vinculos(user, cargo=cargo, unidade=unidade)

    user.refresh_from_db()
    after_state = _serialize_user_state(user)
    changed_fields = _diff_fields(before_state, after_state)
    if created:
        return "inclusao", user, changed_fields or list(after_state.keys()), before_state, after_state
    if changed_fields:
        return "atualizacao", user, changed_fields, before_state, after_state
    return "inalterado", user, [], before_state, after_state


@dataclass(slots=True)
class _ProcessedUnidadeSyncResult:
    total_linhas_arquivo: int
    total_linhas_sgp: int
    total_linhas_ativas: int
    incluidos: int
    atualizados: int
    encerrados: int
    inalterados: int
    erros: int
    arquivo_nome: str
    arquivo_sha256: str
    planilhas_processadas: list[str]


@dataclass(slots=True)
class _ProcessedSyncResult:
    total_linhas_arquivo: int
    total_linhas_sgp: int
    incluidos: int
    atualizados: int
    encerrados: int
    inalterados: int
    erros: int
    arquivo_nome: str
    arquivo_sha256: str
    planilhas_processadas: list[str]


def _process_unidades_administrativas_file(
    *,
    referencia_data,
    arquivo_nome: str,
    arquivo_conteudo: bytes,
    solicitado_por=None,
    logger: Callable[[str], None] | None = None,
) -> _ProcessedUnidadeSyncResult:
    parsed = parse_sgp_unidades_administrativas_excel(
        arquivo_conteudo,
        filename=arquivo_nome,
        grupo_uadescr="SGP",
        grau_ua="Unidade de Apoio",
        atividade_ua="Meio",
    )
    if logger:
        logger(
            "Arquivo de Unidades Administrativas lido com "
            f"{parsed.total_linhas_arquivo} linha(s); {parsed.total_linhas_sgp} pertencem ao escopo SGP e "
            f"{parsed.total_linhas_ativas} estão ativas."
        )

    rows_by_key: dict[str, ParsedSgpUnidadeAdministrativaRow] = {}
    included = updated = encerrados = inalterados = erros = 0

    for row in parsed.rows:
        if not row.chave_origem:
            erros += 1
            if logger:
                logger(f"Linha de Unidade Administrativa {row.linha_origem} ignorada por falta de chave de origem.")
            continue
        if row.chave_origem in rows_by_key:
            erros += 1
            if logger:
                logger(
                    "Linha de Unidade Administrativa duplicada na base atual "
                    f"para a mesma chave {row.chave_origem}."
                )
            continue
        rows_by_key[row.chave_origem] = row

    with transaction.atomic():
        ordered_rows = sorted(rows_by_key.values(), key=lambda item: (_get_unidade_depth(item), item.descricao))
        for row in ordered_rows:
            try:
                unidade_existente = _resolve_existing_unidade(row)
                previous_unidade = (
                    UnidadeAdministrativa.objects.get(pk=unidade_existente.pk)
                    if unidade_existente is not None
                    else None
                )
                unidade = unidade_existente or UnidadeAdministrativa()
                before_state = {} if previous_unidade is None else _serialize_unidade_state(previous_unidade)

                unidade.descricao = _normalize_text(row.descricao)
                unidade.sigla = _build_unique_unidade_sigla(
                    desired_sigla=_normalize_unidade_sigla(row.sigla, row.descricao),
                    codigo_integracao=row.codigo_integracao,
                    unidade_atual=unidade_existente,
                )
                unidade.grupo = _derive_unidade_grupo(row)
                unidade.lotacao_data_inicial = row.lotacao_data_inicial or referencia_data
                unidade.lotacao_data_final = row.lotacao_data_final
                unidade.telefone = _normalize_text(row.telefone)
                unidade.ramal = _normalize_text(row.ramal)
                unidade.codigo_integracao = _normalize_text(row.codigo_integracao) or None
                unidade.ativo = True
                parent_unidade = _resolve_parent_unidade(row)
                unidade.unidade_vinculada = None if parent_unidade == unidade else parent_unidade
                aplicar_auditoria_e_vigencia(
                    unidade,
                    usuario=solicitado_por,
                    previous_entidade=previous_unidade,
                )
                unidade.save()

                after_state = _serialize_unidade_state(unidade)
                changed_fields = _diff_fields(before_state, after_state)
                if previous_unidade is None:
                    included += 1
                elif changed_fields:
                    updated += 1
                else:
                    inalterados += 1
            except Exception as exc:
                erros += 1
                if logger:
                    logger(f"Erro ao atualizar a unidade {row.descricao or row.codigo_integracao}: {exc}")

        current_keys = set(rows_by_key.keys())
        unidades_ativas = UnidadeAdministrativa.objects.filter(grupo__in=_SGP_UNIDADE_GRUPOS, ativo=True)
        for unidade in unidades_ativas:
            source_key = _get_unidade_source_key(unidade)
            if not source_key or source_key in current_keys:
                continue
            previous_unidade = UnidadeAdministrativa.objects.get(pk=unidade.pk)
            unidade.ativo = False
            if unidade.lotacao_data_final is None:
                unidade.lotacao_data_final = referencia_data
            aplicar_auditoria_e_vigencia(
                unidade,
                usuario=solicitado_por,
                previous_entidade=previous_unidade,
            )
            unidade.save()
            encerrados += 1

    return _ProcessedUnidadeSyncResult(
        total_linhas_arquivo=parsed.total_linhas_arquivo,
        total_linhas_sgp=parsed.total_linhas_sgp,
        total_linhas_ativas=parsed.total_linhas_ativas,
        incluidos=included,
        atualizados=updated,
        encerrados=encerrados,
        inalterados=inalterados,
        erros=erros,
        arquivo_nome=arquivo_nome,
        arquivo_sha256=hashlib.sha256(arquivo_conteudo).hexdigest(),
        planilhas_processadas=parsed.planilhas_processadas,
    )


def _process_sync_file(
    *,
    execucao_id: int,
    referencia_data,
    arquivo_nome: str,
    arquivo_conteudo: bytes,
    logger: Callable[[str], None] | None = None,
) -> _ProcessedSyncResult:
    parsed = parse_sgp_usuario_excel(
        arquivo_conteudo,
        filename=arquivo_nome,
        unidade_prefixo="SGP",
    )
    if logger:
        logger(f"Arquivo lido com {parsed.total_linhas_arquivo} linha(s); {parsed.total_linhas_sgp} pertencem à SGP.")

    _normalize_existing_logins_to_lowercase(logger=logger)
    _normalize_existing_enderecos_whitespace(logger=logger)
    _sync_cargos_from_planilha(parsed, logger=logger)

    previous_snapshot = _get_latest_success_snapshot()
    snapshot = UsuarioSGPSyncSnapshot.objects.create(
        execucao_id=execucao_id,
        snapshot_anterior=previous_snapshot,
        referencia_data=referencia_data,
        arquivo_nome=arquivo_nome,
        arquivo_sha256=hashlib.sha256(arquivo_conteudo).hexdigest(),
        planilhas_processadas=parsed.planilhas_processadas,
        total_linhas_arquivo=parsed.total_linhas_arquivo,
        total_linhas_sgp=parsed.total_linhas_sgp,
        unidade_prefixo="SGP",
    )

    cargo_catalog = _build_catalog_map(Cargo.objects.all())
    unidade_catalog = _build_catalog_map(UnidadeAdministrativa.objects.all())
    unidade_sigla_ativa_catalog = _build_catalog_map(
        UnidadeAdministrativa.objects.filter(ativo=True).order_by("id"),
        attr="sigla",
    )

    rows_by_key: dict[str, ParsedSgpRow] = {}
    snapshot_lines: list[UsuarioSGPSyncLinha] = []
    mudancas: list[UsuarioSGPSyncMudanca] = []
    incluidos = atualizados = encerrados = inalterados = erros = 0

    for row in parsed.rows:
        if not row.chave_origem:
            erros += 1
            mudancas.append(
                UsuarioSGPSyncMudanca(
                    execucao_id=execucao_id,
                    tipo=UsuarioSGPSyncMudanca.TipoChoices.ERRO,
                    linha_origem=row.linha_origem,
                    login_ad=row.login_ad,
                    matricula=row.matricula,
                    nome_completo=row.nome_completo,
                    cargo_nome=row.cargo_nome,
                    unidade_nome=row.unidade_nome,
                    after_data=row.dados_linha,
                    detalhe="Linha sem matrícula ou login AD suficientes para identificação.",
                )
            )
            continue
        if row.chave_origem in rows_by_key:
            erros += 1
            mudancas.append(
                UsuarioSGPSyncMudanca(
                    execucao_id=execucao_id,
                    tipo=UsuarioSGPSyncMudanca.TipoChoices.ERRO,
                    linha_origem=row.linha_origem,
                    chave_origem=row.chave_origem,
                    login_ad=row.login_ad,
                    matricula=row.matricula,
                    nome_completo=row.nome_completo,
                    cargo_nome=row.cargo_nome,
                    unidade_nome=row.unidade_nome,
                    after_data=row.dados_linha,
                    detalhe="Linha duplicada na base atual para a mesma matrícula/login.",
                )
            )
            continue
        rows_by_key[row.chave_origem] = row
        snapshot_lines.append(
            UsuarioSGPSyncLinha(
                snapshot=snapshot,
                linha_origem=row.linha_origem,
                chave_origem=row.chave_origem,
                login_ad=row.login_ad,
                matricula=row.matricula,
                nome_completo=row.nome_completo,
                email_corporativo=row.email_corporativo,
                cargo_nome=row.cargo_nome,
                unidade_nome=row.unidade_nome,
                dados_linha=row.dados_linha,
            )
        )

    if snapshot_lines:
        UsuarioSGPSyncLinha.objects.bulk_create(snapshot_lines)

    previous_rows_by_key: dict[str, UsuarioSGPSyncLinha] = {}
    if previous_snapshot is not None:
        for previous_line in previous_snapshot.linhas.all():
            if previous_line.chave_origem:
                previous_rows_by_key[previous_line.chave_origem] = previous_line

    for current_key, row in rows_by_key.items():
        try:
            cargo_descricao = (
                row.cargo_comissionado
                if not _is_valor_vazio(row.cargo_comissionado)
                else row.cargo_nome
            )
            cargo_descricao = _normalize_cargo_descricao(cargo_descricao)
            cargo = _resolve_catalog_item(cargo_descricao, cargo_catalog, entity_name="Cargo")
            unidade = _resolve_unidade_for_user(row.unidade_nome, row.unidade_sigla, unidade_catalog, unidade_sigla_ativa_catalog)
            action, user, changed_fields, before_state, after_state = _apply_row_to_user(
                row=row,
                cargo=cargo,
                unidade=unidade,
                referencia_data=referencia_data,
            )
        except Exception as exc:
            erros += 1
            mudancas.append(
                UsuarioSGPSyncMudanca(
                    execucao_id=execucao_id,
                    tipo=UsuarioSGPSyncMudanca.TipoChoices.ERRO,
                    linha_origem=row.linha_origem,
                    chave_origem=current_key,
                    login_ad=row.login_ad,
                    matricula=row.matricula,
                    nome_completo=row.nome_completo,
                    cargo_nome=row.cargo_nome,
                    unidade_nome=row.unidade_nome,
                    after_data=row.dados_linha,
                    detalhe=str(exc),
                )
            )
            if logger:
                logger(f"Erro na linha {row.linha_origem}: {exc}")
            continue

        if action == "inclusao":
            incluidos += 1
            tipo = UsuarioSGPSyncMudanca.TipoChoices.INCLUSAO
        elif action == "atualizacao":
            atualizados += 1
            tipo = UsuarioSGPSyncMudanca.TipoChoices.ATUALIZACAO
        else:
            inalterados += 1
            continue

        mudancas.append(
            UsuarioSGPSyncMudanca(
                execucao_id=execucao_id,
                user=user,
                tipo=tipo,
                linha_origem=row.linha_origem,
                chave_origem=current_key,
                login_ad=row.login_ad,
                matricula=row.matricula,
                nome_completo=row.nome_completo,
                cargo_nome=row.cargo_nome,
                unidade_nome=row.unidade_nome,
                changed_fields=changed_fields,
                before_data=before_state,
                after_data=after_state,
                detalhe=", ".join(changed_fields) if changed_fields else "",
            )
        )
        if logger:
            logger(
                f"Usuário {row.login_ad or row.matricula} "
                f"{'incluído' if tipo == UsuarioSGPSyncMudanca.TipoChoices.INCLUSAO else 'atualizado'}."
            )

    encerramento_keys = sorted(set(previous_rows_by_key.keys()) - set(rows_by_key.keys()))
    for source_key in encerramento_keys:
        previous_line = previous_rows_by_key[source_key]
        row = ParsedSgpRow(
            linha_origem=previous_line.linha_origem,
            login_ad=previous_line.login_ad,
            matricula=previous_line.matricula,
            nome_completo=previous_line.nome_completo,
            email_corporativo=previous_line.email_corporativo,
            cargo_nome=previous_line.cargo_nome,
            cargo_comissionado="",
            unidade_nome=previous_line.unidade_nome,
            unidade_sigla="",
            telefone="",
            endereco="",
            data_nascimento=None,
            data_ingresso_tjsp=None,
            dados_linha=previous_line.dados_linha,
        )
        try:
            user = _resolve_existing_user(row)
            if user is None:
                raise RuntimeError("Usuário local não encontrado para encerramento.")
            before_state = _serialize_user_state(user)
            perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)
            perfil.data_desligamento_tjsp = referencia_data
            perfil.save()
            user.is_active = False
            user.save(update_fields=["is_active"])
            user.refresh_from_db()
            after_state = _serialize_user_state(user)
            changed_fields = _diff_fields(before_state, after_state)
            encerrados += 1
            mudancas.append(
                UsuarioSGPSyncMudanca(
                    execucao_id=execucao_id,
                    user=user,
                    tipo=UsuarioSGPSyncMudanca.TipoChoices.ENCERRAMENTO,
                    linha_origem=previous_line.linha_origem,
                    chave_origem=source_key,
                    login_ad=previous_line.login_ad,
                    matricula=previous_line.matricula,
                    nome_completo=previous_line.nome_completo,
                    cargo_nome=previous_line.cargo_nome,
                    unidade_nome=previous_line.unidade_nome,
                    changed_fields=changed_fields,
                    before_data=before_state,
                    after_data=after_state,
                    detalhe="Usuário não consta mais na base atual da SGP.",
                )
            )
            if logger:
                logger(f"Usuário {previous_line.login_ad or previous_line.matricula} encerrado por ausência na base atual.")
        except Exception as exc:
            erros += 1
            mudancas.append(
                UsuarioSGPSyncMudanca(
                    execucao_id=execucao_id,
                    tipo=UsuarioSGPSyncMudanca.TipoChoices.ERRO,
                    linha_origem=previous_line.linha_origem,
                    chave_origem=source_key,
                    login_ad=previous_line.login_ad,
                    matricula=previous_line.matricula,
                    nome_completo=previous_line.nome_completo,
                    cargo_nome=previous_line.cargo_nome,
                    unidade_nome=previous_line.unidade_nome,
                    before_data=previous_line.dados_linha,
                    detalhe=str(exc),
                )
            )

    if mudancas:
        UsuarioSGPSyncMudanca.objects.bulk_create(mudancas)

    return _ProcessedSyncResult(
        total_linhas_arquivo=parsed.total_linhas_arquivo,
        total_linhas_sgp=parsed.total_linhas_sgp,
        incluidos=incluidos,
        atualizados=atualizados,
        encerrados=encerrados,
        inalterados=inalterados,
        erros=erros,
        arquivo_nome=arquivo_nome,
        arquivo_sha256=snapshot.arquivo_sha256,
        planilhas_processadas=parsed.planilhas_processadas,
    )


def _execute_sync_execution_with_file(
    *,
    execucao_id: int,
    referencia_data,
    arquivo_nome: str,
    arquivo_conteudo: bytes,
) -> UsuarioSGPSyncExecucao:
    execucao = _mark_execution_processing(
        execucao_id=execucao_id,
        start_message="Iniciando sincronização dos usuários SGP.",
    )
    if execucao.status != UsuarioSGPSyncExecucao.StatusChoices.PROCESSANDO:
        return execucao

    try:
        result = _process_sync_file(
            execucao_id=execucao_id,
            referencia_data=referencia_data,
            arquivo_nome=arquivo_nome,
            arquivo_conteudo=arquivo_conteudo,
            logger=lambda message: _append_log_persisted(execucao_id, message),
        )
        with transaction.atomic():
            execucao = UsuarioSGPSyncExecucao.objects.select_for_update().get(pk=execucao_id)
            execucao.status = UsuarioSGPSyncExecucao.StatusChoices.SUCESSO
            execucao.total_linhas_arquivo = result.total_linhas_arquivo
            execucao.total_linhas_sgp = result.total_linhas_sgp
            execucao.usuarios_incluidos = result.incluidos
            execucao.usuarios_atualizados = result.atualizados
            execucao.usuarios_encerrados = result.encerrados
            execucao.usuarios_inalterados = result.inalterados
            execucao.erros_encontrados = result.erros
            execucao.finalizado_em = timezone.localtime(timezone.now())
            execucao.mensagem = (
                f"Sincronização concluída: incluídos={result.incluidos}, atualizados={result.atualizados}, "
                f"encerrados={result.encerrados}, inalterados={result.inalterados}, erros={result.erros}."
            )
            execucao.metadados = {
                **(execucao.metadados or {}),
                "arquivo_nome": result.arquivo_nome,
                "arquivo_sha256": result.arquivo_sha256,
                "planilhas_processadas": result.planilhas_processadas,
            }
            _append_log(execucao, execucao.mensagem)
            execucao.save(
                update_fields=[
                    "status",
                    "total_linhas_arquivo",
                    "total_linhas_sgp",
                    "usuarios_incluidos",
                    "usuarios_atualizados",
                    "usuarios_encerrados",
                    "usuarios_inalterados",
                    "erros_encontrados",
                    "finalizado_em",
                    "mensagem",
                    "metadados",
                    "log_linhas",
                    "alterado_em",
                ]
            )
        return execucao
    except Exception as exc:
        return _mark_execution_error(execucao_id=execucao_id, message=str(exc))


def sincronizar_usuarios_sgp_arquivo(
    *,
    referencia_data,
    arquivo_nome: str,
    arquivo_conteudo: bytes,
    solicitado_por=None,
) -> UsuarioSGPSyncExecucao:
    execucao = _create_execution(
        solicitado_por=solicitado_por,
        origem=str(UsuarioSGPSyncExecucao.OrigemChoices.ARQUIVO),
        referencia_data=referencia_data,
        force=False,
    )
    return _execute_sync_execution_with_file(
        execucao_id=execucao.pk,
        referencia_data=referencia_data,
        arquivo_nome=arquivo_nome,
        arquivo_conteudo=arquivo_conteudo,
    )


def sincronizar_usuarios_sgp_portal(
    *,
    solicitado_por=None,
    visual_mode: bool = False,
    origem: str = str(UsuarioSGPSyncExecucao.OrigemChoices.PORTAL),
    force: bool = False,
    now=None,
) -> UsuarioSGPSyncExecucao:
    current_time = timezone.localtime(now or timezone.now())
    referencia_data = current_time.date()
    execucao = _create_execution(
        solicitado_por=solicitado_por,
        origem=origem,
        referencia_data=referencia_data,
        force=force,
        now=current_time,
    )
    return _execute_sync_execution_from_portal(execucao_id=execucao.pk, visual_mode=visual_mode)


def _execute_sync_execution_from_portal(*, execucao_id: int, visual_mode: bool = False) -> UsuarioSGPSyncExecucao:
    execucao = _mark_execution_processing(
        execucao_id=execucao_id,
        start_message="Iniciando automação do Portal Puma para sincronização SGP.",
    )
    if execucao.status != UsuarioSGPSyncExecucao.StatusChoices.PROCESSANDO:
        return execucao

    try:
        portal_logs: list[str] = []
        _append_log_persisted(
            execucao_id,
            "Atualizando Unidades Administrativas SGP antes da sincronização de usuários.",
        )
        unidades_download = ProjetoPumaUnidadesAdministrativasPlaywrightService(
            logger=portal_logs.append,
            headless_override=False if visual_mode else None,
            keep_open_on_error_seconds=120 if visual_mode else 0,
        ).baixar_relatorio_excel(referencia=execucao.referencia_data)
        _append_logs_persisted(execucao_id, portal_logs)
        portal_logs = []
        unidades_result = _process_unidades_administrativas_file(
            referencia_data=execucao.referencia_data,
            arquivo_nome=unidades_download.filename,
            arquivo_conteudo=unidades_download.content,
            solicitado_por=execucao.solicitado_por,
            logger=lambda message: _append_log_persisted(execucao_id, message),
        )
        _append_log_persisted(
            execucao_id,
            "Unidades Administrativas atualizadas: "
            f"incluídas={unidades_result.incluidos}, atualizadas={unidades_result.atualizados}, "
            f"encerradas={unidades_result.encerrados}, inalteradas={unidades_result.inalterados}, "
            f"erros={unidades_result.erros}.",
        )
        with transaction.atomic():
            execucao_locked = UsuarioSGPSyncExecucao.objects.select_for_update().get(pk=execucao_id)
            execucao_locked.metadados = {
                **(execucao_locked.metadados or {}),
                "unidades_administrativas": {
                    "arquivo_nome": unidades_result.arquivo_nome,
                    "arquivo_sha256": unidades_result.arquivo_sha256,
                    "planilhas_processadas": unidades_result.planilhas_processadas,
                    "total_linhas_arquivo": unidades_result.total_linhas_arquivo,
                    "total_linhas_sgp": unidades_result.total_linhas_sgp,
                    "total_linhas_ativas": unidades_result.total_linhas_ativas,
                    "incluidos": unidades_result.incluidos,
                    "atualizados": unidades_result.atualizados,
                    "encerrados": unidades_result.encerrados,
                    "inalterados": unidades_result.inalterados,
                    "erros": unidades_result.erros,
                    **(unidades_download.metadados or {}),
                },
            }
            execucao_locked.save(update_fields=["metadados", "alterado_em"])

        download = ProjetoPumaPlaywrightService(
            logger=portal_logs.append,
            headless_override=False if visual_mode else None,
            keep_open_on_error_seconds=120 if visual_mode else 0,
        ).baixar_relatorio_excel(referencia=execucao.referencia_data)
        _append_logs_persisted(execucao_id, portal_logs)
        with transaction.atomic():
            execucao_locked = UsuarioSGPSyncExecucao.objects.select_for_update().get(pk=execucao_id)
            execucao_locked.metadados = {
                **(execucao_locked.metadados or {}),
                **(download.metadados or {}),
            }
            execucao_locked.save(update_fields=["metadados", "alterado_em"])
        return _execute_sync_execution_with_file(
            execucao_id=execucao_id,
            referencia_data=download.referencia_data,
            arquivo_nome=download.filename,
            arquivo_conteudo=download.content,
        )
    except Exception as exc:
        if "portal_logs" in locals() and portal_logs:
            _append_logs_persisted(execucao_id, portal_logs)
        return _mark_execution_error(execucao_id=execucao_id, message=str(exc))


def _run_async_target(*, target: Callable[..., UsuarioSGPSyncExecucao], kwargs: dict[str, Any]) -> None:
    close_old_connections()
    try:
        target(**kwargs)
    finally:
        close_old_connections()


def sincronizar_usuarios_sgp_arquivo_async(
    *,
    referencia_data,
    arquivo_nome: str,
    arquivo_conteudo: bytes,
    solicitado_por=None,
) -> UsuarioSGPSyncExecucao:
    execucao = _create_execution(
        solicitado_por=solicitado_por,
        origem=str(UsuarioSGPSyncExecucao.OrigemChoices.ARQUIVO),
        referencia_data=referencia_data,
        force=False,
    )
    worker = Thread(
        target=_run_async_target,
        kwargs={
            "target": _execute_sync_execution_with_file,
            "kwargs": {
                "execucao_id": execucao.pk,
                "referencia_data": referencia_data,
                "arquivo_nome": arquivo_nome,
                "arquivo_conteudo": arquivo_conteudo,
            },
        },
        name=f"usuarios-sgp-sync-arquivo-{execucao.pk}",
        daemon=True,
    )
    worker.start()
    return execucao


def sincronizar_usuarios_sgp_portal_async(
    *,
    solicitado_por=None,
    visual_mode: bool = False,
    origem: str = str(UsuarioSGPSyncExecucao.OrigemChoices.PORTAL),
    force: bool = False,
    now=None,
) -> UsuarioSGPSyncExecucao:
    current_time = timezone.localtime(now or timezone.now())
    execucao = _create_execution(
        solicitado_por=solicitado_por,
        origem=origem,
        referencia_data=current_time.date(),
        force=force,
        now=current_time,
    )
    worker = Thread(
        target=_run_async_target,
        kwargs={
            "target": _execute_sync_execution_from_portal,
            "kwargs": {
                "execucao_id": execucao.pk,
                "visual_mode": visual_mode,
            },
        },
        name=f"usuarios-sgp-sync-portal-{execucao.pk}",
        daemon=True,
    )
    worker.start()
    return execucao


def get_usuarios_sgp_sync_dashboard_context() -> dict[str, Any]:
    recent_execucoes = list(
        UsuarioSGPSyncExecucao.objects.select_related("solicitado_por").order_by("-criado_em", "-id")[:10]
    )
    latest_execucao = recent_execucoes[0] if recent_execucoes else None
    latest_success = (
        UsuarioSGPSyncExecucao.objects.filter(status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO)
        .order_by("-finalizado_em", "-id")
        .first()
    )
    latest_mudancas = list(
        UsuarioSGPSyncMudanca.objects.select_related("execucao", "user")
        .exclude(tipo=UsuarioSGPSyncMudanca.TipoChoices.ERRO)
        .order_by("-execucao__criado_em", "-id")[:12]
    )
    return {
        "recent_execucoes": recent_execucoes,
        "latest_execucao": latest_execucao,
        "latest_success_execucao": latest_success,
        "latest_mudancas": latest_mudancas,
        "schedule_info": get_usuarios_sgp_schedule_info(),
    }


def run_scheduled_usuarios_sgp_sync(*, force: bool = False, now=None) -> dict[str, Any]:
    schedule_info = get_usuarios_sgp_schedule_info(now=now)
    if not force:
        if schedule_info["ja_executado_hoje"]:
            return {"status": "ja_executado_hoje", "horario": schedule_info["horario"]}
        if not schedule_info["due_now"]:
            return {"status": "fora_da_janela", "horario": schedule_info["horario"]}

    execucao = sincronizar_usuarios_sgp_portal(
        solicitado_por=None,
        visual_mode=False,
        origem=str(UsuarioSGPSyncExecucao.OrigemChoices.AGENDADA),
        force=force,
        now=now,
    )
    return {"status": "executado", "execucao_id": execucao.pk}

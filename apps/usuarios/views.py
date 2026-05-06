from collections.abc import Callable
from hashlib import md5
from typing import Any
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.views import PasswordResetView
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
)

from apps.cargos.models import Cargo
from apps.core.services.list_row_modal import (
    build_modal_field,
    build_modal_section,
    encode_modal_payload,
)
from apps.core.services.system_parameters import (
    get_listagens_linhas_por_pagina,
    get_usuarios_historico_alteracoes_senha_limite,
)
from apps.unidades.models import UnidadeAdministrativa

from .forms import (
    MeuPerfilForm,
    MinhaSenhaAlteracaoForm,
    PrimeiroAcessoSenhaForm,
    RecuperacaoSenhaCorporativaForm,
    UsuarioAdminCreateForm,
    UsuarioAdminUpdateForm,
    UsuarioResetSenhaForm,
)
from .models import UsuarioPerfil

USUARIOS_DASHBOARD_CACHE_TTL_SECONDS = 60
USUARIOS_LIST_CACHE_TTL_SECONDS = 60

AuditEventModel: Any | None
audit_log_event: Callable[..., None] | None
try:
    from apps.auditoria.models import AuditEvent as _AuditEventModel
    from apps.auditoria.services import log_event as _audit_log_event
except Exception:  # pragma: no cover - fallback defensivo
    AuditEventModel = None
    audit_log_event = None
else:
    AuditEventModel = _AuditEventModel
    audit_log_event = _audit_log_event


def _must_change_password(user):
    if not user.is_authenticated:
        return False
    perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)
    return bool(perfil.deve_trocar_senha)


def _register_password_audit_event(*, request, target_user, observacao, force_change=False):
    if audit_log_event is None or AuditEventModel is None:
        return
    changed_fields = ["password"]
    if force_change:
        changed_fields.append("deve_trocar_senha")
    audit_log_event(
        modulo="usuarios",
        tela="seguranca-senha",
        acao=str(AuditEventModel.AcaoChoices.UPDATE),
        status=str(AuditEventModel.StatusChoices.SUCCESS),
        entidade_tipo="auth.user",
        entidade_id=str(target_user.pk),
        entidade_label=target_user.username,
        changed_fields=changed_fields,
        before_data={},
        after_data={"password": "***"},
        observacao=observacao,
        request=request,
    )


def _get_password_change_history_for_user(user, limit=10):
    if AuditEventModel is None:
        return []

    base_qs = (
        AuditEventModel.objects.filter(
            modulo="usuarios",
            tela="seguranca-senha",
            acao=str(AuditEventModel.AcaoChoices.UPDATE),
            status=str(AuditEventModel.StatusChoices.SUCCESS),
            entidade_tipo="auth.user",
            entidade_id=str(user.pk),
        )
        .order_by("-created_at")[: max(limit * 5, 20)]
    )

    rows = []
    for event in base_qs:
        changed_fields = event.changed_fields or []
        if "password" not in changed_fields:
            continue
        observacao = event.observacao or "Alteração de senha registrada."
        observacao_lower = observacao.lower()
        if "primeiro acesso" in observacao_lower:
            tipo_evento = "Primeiro acesso"
            tipo_evento_badge = "info"
        elif "deve_trocar_senha" in changed_fields or "resetada por administrador" in observacao_lower:
            tipo_evento = "Senha provisória (admin)"
            tipo_evento_badge = "warning"
        else:
            tipo_evento = "Alteração de senha"
            tipo_evento_badge = "success"
        rows.append(
            {
                "created_at": event.created_at,
                "ip_address": event.ip_address or "--",
                "request_id": event.request_id or "--",
                "observacao": observacao,
                "tipo_evento": tipo_evento,
                "tipo_evento_badge": tipo_evento_badge,
                "executor": event.actor_display,
            }
        )
        if len(rows) >= limit:
            break
    return rows


def _build_usuario_resumo_context(*, actor=None):
    user_model = get_user_model()
    users_qs = user_model.objects.select_related(
        "perfil",
        "vinculo_cargo__cargo",
        "vinculo_unidade__unidade",
    )
    total_usuarios = users_qs.count()
    active_usuarios = users_qs.filter(is_active=True).count()
    usuarios_com_cargo = users_qs.filter(vinculo_cargo__isnull=False).count()
    usuarios_com_unidade = users_qs.filter(vinculo_unidade__isnull=False).count()
    usuarios_com_vinculos_completos = users_qs.filter(
        vinculo_cargo__isnull=False,
        vinculo_unidade__isnull=False,
    ).count()
    usuarios_primeiro_acesso_pendente = users_qs.filter(perfil__deve_trocar_senha=True).count()
    usuarios_sem_email_corporativo = users_qs.filter(Q(email__isnull=True) | Q(email="")).count()

    def _percent(partial, total):
        if not total:
            return 0
        return int(round((partial / total) * 100))

    can_view_usuario = False
    can_view_cargo = False
    can_view_unidade = False
    if actor and getattr(actor, "is_authenticated", False):
        can_view_usuario = actor.has_perm("auth.view_user")
        can_view_cargo = actor.has_perm("cargos.view_cargo")
        can_view_unidade = actor.has_perm("unidades.view_unidade")

    summary_active_rows = _build_usuario_summary_modal_rows(
        users_qs.filter(is_active=True).order_by("username"),
        can_view=can_view_usuario,
    )
    summary_inactive_rows = _build_usuario_summary_modal_rows(
        users_qs.filter(is_active=False).order_by("username"),
        can_view=can_view_usuario,
    )
    summary_complete_rows = _build_usuario_summary_modal_rows(
        users_qs.filter(vinculo_cargo__isnull=False, vinculo_unidade__isnull=False).order_by("username"),
        can_view=can_view_usuario,
    )
    summary_without_cargo_rows = _build_usuario_summary_modal_rows(
        users_qs.filter(vinculo_cargo__isnull=True).order_by("username"),
        can_view=can_view_usuario,
    )
    summary_without_unidade_rows = _build_usuario_summary_modal_rows(
        users_qs.filter(vinculo_unidade__isnull=True).order_by("username"),
        can_view=can_view_usuario,
    )
    summary_without_email_rows = _build_usuario_summary_modal_rows(
        users_qs.filter(Q(email__isnull=True) | Q(email="")).order_by("username"),
        can_view=can_view_usuario,
    )
    summary_cargos_ativos_rows = _build_cargo_summary_modal_rows(
        Cargo.objects.filter(ativo=True).order_by("descricao"),
        can_view=can_view_cargo,
    )
    summary_unidades_ativas_rows = _build_unidade_summary_modal_rows(
        UnidadeAdministrativa.objects.filter(ativo=True).order_by("descricao"),
        can_view=can_view_unidade,
    )

    resumo_institucional_items = [
        {
            "label": "Usuários ativos",
            "total": active_usuarios,
            "button_class": "btn-success",
            "modal_id": "usuariosSummaryActiveModal",
            "modal_title": "Usuários ativos",
            "modal_empty_message": "Nenhum usuário ativo encontrado.",
            "trigger_title": "Exibir lista de usuários ativos",
            "rows": summary_active_rows,
        },
        {
            "label": "Usuários inativos",
            "total": total_usuarios - active_usuarios,
            "button_class": "btn-danger",
            "modal_id": "usuariosSummaryInactiveModal",
            "modal_title": "Usuários inativos",
            "modal_empty_message": "Nenhum usuário inativo encontrado.",
            "trigger_title": "Exibir lista de usuários inativos",
            "rows": summary_inactive_rows,
        },
        {
            "label": "Cargos ativos",
            "total": Cargo.objects.filter(ativo=True).count(),
            "button_class": "btn-info",
            "modal_id": "usuariosSummaryCargosAtivosModal",
            "modal_title": "Cargos ativos",
            "modal_empty_message": "Nenhum cargo ativo encontrado.",
            "trigger_title": "Exibir lista de cargos ativos",
            "rows": summary_cargos_ativos_rows,
        },
        {
            "label": "Unidades ativas",
            "total": UnidadeAdministrativa.objects.filter(ativo=True).count(),
            "button_class": "btn-primary",
            "modal_id": "usuariosSummaryUnidadesAtivasModal",
            "modal_title": "Unidades ativas",
            "modal_empty_message": "Nenhuma unidade ativa encontrada.",
            "trigger_title": "Exibir lista de unidades ativas",
            "rows": summary_unidades_ativas_rows,
        },
        {
            "label": "Vínculos completos",
            "total": usuarios_com_vinculos_completos,
            "button_class": "btn-secondary",
            "modal_id": "usuariosSummaryVinculosCompletosModal",
            "modal_title": "Usuários com vínculos completos",
            "modal_empty_message": "Nenhum usuário com vínculos completos encontrado.",
            "trigger_title": "Exibir lista de usuários com vínculos completos",
            "rows": summary_complete_rows,
        },
        {
            "label": "Sem cargo",
            "total": total_usuarios - usuarios_com_cargo,
            "button_class": "btn-warning",
            "modal_id": "usuariosSummarySemCargoModal",
            "modal_title": "Usuários sem cargo",
            "modal_empty_message": "Nenhum usuário sem cargo encontrado.",
            "trigger_title": "Exibir lista de usuários sem cargo",
            "rows": summary_without_cargo_rows,
        },
        {
            "label": "Sem unidade",
            "total": total_usuarios - usuarios_com_unidade,
            "button_class": "btn-warning",
            "modal_id": "usuariosSummarySemUnidadeModal",
            "modal_title": "Usuários sem unidade",
            "modal_empty_message": "Nenhum usuário sem unidade encontrado.",
            "trigger_title": "Exibir lista de usuários sem unidade",
            "rows": summary_without_unidade_rows,
        },
        {
            "label": "Sem e-mail corporativo",
            "total": usuarios_sem_email_corporativo,
            "button_class": "btn-dark",
            "modal_id": "usuariosSummarySemEmailModal",
            "modal_title": "Usuários sem e-mail corporativo",
            "modal_empty_message": "Nenhum usuário sem e-mail corporativo encontrado.",
            "trigger_title": "Exibir lista de usuários sem e-mail corporativo",
            "rows": summary_without_email_rows,
        },
    ]

    return {
        "total_usuarios": total_usuarios,
        "active_usuarios": active_usuarios,
        "inactive_usuarios": total_usuarios - active_usuarios,
        "staff_usuarios": users_qs.filter(is_staff=True).count(),
        "usuarios_com_cargo": usuarios_com_cargo,
        "usuarios_sem_cargo": total_usuarios - usuarios_com_cargo,
        "usuarios_com_unidade": usuarios_com_unidade,
        "usuarios_sem_unidade": total_usuarios - usuarios_com_unidade,
        "usuarios_com_vinculos_completos": usuarios_com_vinculos_completos,
        "usuarios_primeiro_acesso_pendente": usuarios_primeiro_acesso_pendente,
        "usuarios_sem_email_corporativo": usuarios_sem_email_corporativo,
        "taxa_usuarios_ativos": _percent(active_usuarios, total_usuarios),
        "taxa_vinculos_completos": _percent(usuarios_com_vinculos_completos, total_usuarios),
        "taxa_primeiro_acesso_pendente": _percent(usuarios_primeiro_acesso_pendente, total_usuarios),
        "taxa_sem_email_corporativo": _percent(usuarios_sem_email_corporativo, total_usuarios),
        "cargos_ativos": Cargo.objects.filter(ativo=True).count(),
        "unidades_ativas": UnidadeAdministrativa.objects.filter(ativo=True).count(),
        "resumo_institucional_items": resumo_institucional_items,
    }


def _get_nome_completo(usuario) -> str:
    nome_completo = usuario.get_full_name().strip()
    return nome_completo or usuario.username


def _build_usuario_row_modal_payload(usuario) -> str:
    perfil = getattr(usuario, "perfil", None)
    vinculo_cargo = getattr(usuario, "vinculo_cargo", None)
    vinculo_unidade = getattr(usuario, "vinculo_unidade", None)
    cargo = vinculo_cargo.cargo if vinculo_cargo and getattr(vinculo_cargo, "cargo", None) else None
    unidade = (
        vinculo_unidade.unidade
        if vinculo_unidade and getattr(vinculo_unidade, "unidade", None)
        else None
    )

    foto_perfil_nome = ""
    if perfil and getattr(perfil, "foto_perfil", None):
        foto_perfil_nome = perfil.foto_perfil.name.rsplit("/", 1)[-1]

    return encode_modal_payload(
        title="Detalhes completos do usuário",
        sections=[
            build_modal_section(
                "Identificação",
                [
                    build_modal_field(label="Login do sistema", value=usuario.username),
                    build_modal_field(label="Primeiro nome", value=usuario.first_name),
                    build_modal_field(label="Sobrenome", value=usuario.last_name),
                    build_modal_field(label="Nome completo", value=_get_nome_completo(usuario), full_width=True),
                    build_modal_field(label="E-mail corporativo", value=usuario.email, full_width=True),
                    build_modal_field(label="Matrícula", value=perfil.matricula if perfil else None),
                    build_modal_field(label="Login do AD", value=perfil.login_ad if perfil else None),
                ],
            ),
            build_modal_section(
                "Vínculos funcionais",
                [
                    build_modal_field(label="Cargo", value=cargo.descricao if cargo else None),
                    build_modal_field(label="Unidade", value=unidade.descricao if unidade else None),
                    build_modal_field(label="Usuário ativo", value=usuario.is_active),
                    build_modal_field(label="Acesso administrativo", value=usuario.is_staff),
                ],
            ),
            build_modal_section(
                "Dados pessoais e contato",
                [
                    build_modal_field(label="E-mail pessoal", value=perfil.email_pessoal if perfil else None),
                    build_modal_field(label="Data de nascimento", value=perfil.data_nascimento if perfil else None),
                    build_modal_field(label="Telefone", value=perfil.telefone if perfil else None),
                    build_modal_field(
                        label="Endereço",
                        value=perfil.endereco if perfil else None,
                        full_width=True,
                        multiline=True,
                    ),
                ],
            ),
            build_modal_section(
                "Vida funcional",
                [
                    build_modal_field(
                        label="Data de ingresso no TJSP",
                        value=perfil.data_ingresso_tjsp if perfil else None,
                    ),
                    build_modal_field(
                        label="Data de desligamento do TJSP",
                        value=perfil.data_desligamento_tjsp if perfil else None,
                    ),
                    build_modal_field(label="Foto de perfil", value=foto_perfil_nome, full_width=True),
                ],
            ),
        ],
    )


def _build_cargo_row_modal_payload(cargo) -> str:
    return encode_modal_payload(
        title="Detalhes completos do cargo",
        sections=[
            build_modal_section(
                "Identificação",
                [
                    build_modal_field(label="Descrição", value=cargo.descricao, full_width=True),
                    build_modal_field(label="Código de integração", value=cargo.codigo_integracao),
                    build_modal_field(label="Comissionado", value=cargo.is_comissionado),
                    build_modal_field(label="Ativo", value=cargo.ativo),
                ],
            ),
            build_modal_section(
                "Vigência e auditoria",
                [
                    build_modal_field(label="Vigência inicial", value=cargo.vigencia_inicio),
                    build_modal_field(label="Vigência final", value=cargo.vigencia_fim),
                    build_modal_field(label="Criado em", value=cargo.criado_em),
                    build_modal_field(label="Alterado em", value=cargo.alterado_em),
                ],
            ),
        ],
    )


def _build_unidade_row_modal_payload(unidade) -> str:
    unidade_vinculada = unidade.unidade_vinculada.descricao if unidade.unidade_vinculada_id else None
    return encode_modal_payload(
        title="Detalhes completos da unidade",
        sections=[
            build_modal_section(
                "Identificação",
                [
                    build_modal_field(label="Sigla", value=unidade.sigla),
                    build_modal_field(label="Descrição", value=unidade.descricao, full_width=True),
                    build_modal_field(label="Grupo", value=unidade.grupo),
                    build_modal_field(label="Ativa", value=unidade.ativo),
                ],
            ),
            build_modal_section(
                "Vínculos e contato",
                [
                    build_modal_field(label="Unidade vinculada", value=unidade_vinculada, full_width=True),
                    build_modal_field(label="Telefone", value=unidade.telefone),
                    build_modal_field(label="Ramal", value=unidade.ramal),
                    build_modal_field(label="E-mail da unidade", value=unidade.email_unidade, full_width=True),
                ],
            ),
            build_modal_section(
                "Vigência",
                [
                    build_modal_field(label="Lotação inicial", value=unidade.lotacao_data_inicial),
                    build_modal_field(label="Lotação final", value=unidade.lotacao_data_final),
                    build_modal_field(label="Vigência inicial", value=unidade.vigencia_inicio),
                    build_modal_field(label="Vigência final", value=unidade.vigencia_fim),
                ],
            ),
        ],
    )


def _build_usuario_summary_modal_rows(queryset, *, can_view=False, payload_url_resolver=None):
    rows = []
    for usuario in queryset:
        vinculo_cargo = getattr(usuario, "vinculo_cargo", None)
        vinculo_unidade = getattr(usuario, "vinculo_unidade", None)
        cargo_nome = (
            vinculo_cargo.cargo.descricao
            if vinculo_cargo and getattr(vinculo_cargo, "cargo", None)
            else "Sem cargo"
        )
        unidade_nome = (
            vinculo_unidade.unidade.descricao
            if vinculo_unidade and getattr(vinculo_unidade, "unidade", None)
            else "Sem unidade"
        )
        row = {
            "id": usuario.pk,
            "code": usuario.username,
            "name": _get_nome_completo(usuario),
            "complemento": f"{cargo_nome} | {unidade_nome}",
            "situacao": "Ativo" if usuario.is_active else "Inativo",
            "situacao_badge": "success" if usuario.is_active else "danger",
            "detail_url": reverse("usuarios:usuario-detail", kwargs={"pk": usuario.pk}) if can_view else "",
        }
        if payload_url_resolver:
            row["row_modal_payload_url"] = payload_url_resolver(usuario.pk)
        else:
            row["row_modal_payload_b64"] = _build_usuario_row_modal_payload(usuario)
        rows.append(row)
    return rows


def _build_cargo_summary_modal_rows(queryset, *, can_view=False):
    rows = []
    for cargo in queryset:
        rows.append(
            {
                "id": cargo.pk,
                "code": str(cargo.pk),
                "name": cargo.descricao,
                "complemento": f"Comissionado: {'Sim' if cargo.is_comissionado else 'Não'}",
                "situacao": "Ativo" if cargo.ativo else "Inativo",
                "situacao_badge": "success" if cargo.ativo else "danger",
                "detail_url": reverse("cargos:cargo-detail", kwargs={"pk": cargo.pk}) if can_view else "",
                "row_modal_payload_b64": _build_cargo_row_modal_payload(cargo),
            }
        )
    return rows


def _build_unidade_summary_modal_rows(queryset, *, can_view=False):
    rows = []
    for unidade in queryset:
        rows.append(
            {
                "id": unidade.pk,
                "code": unidade.sigla,
                "name": unidade.descricao,
                "complemento": f"Grupo: {unidade.grupo}",
                "situacao": "Ativa" if unidade.ativo else "Inativa",
                "situacao_badge": "success" if unidade.ativo else "danger",
                "detail_url": reverse("unidades:unidade-detail", kwargs={"pk": unidade.pk}) if can_view else "",
                "row_modal_payload_b64": _build_unidade_row_modal_payload(unidade),
            }
        )
    return rows


def _build_usuario_form_auditoria_context(*, actor):
    empty_context = {
        "auditoria_usuarios_usuario_titulo": "Usuários cadastrados por você",
        "auditoria_usuarios_usuario_data_label": "Cadastrado em",
        "auditoria_usuarios_usuario_rows": [],
        "auditoria_usuarios_usuario_empty_message": "Nenhum cadastro de usuário realizado por você até o momento.",
    }
    if AuditEventModel is None or not actor or not getattr(actor, "is_authenticated", False):
        return empty_context

    audit_events = (
        AuditEventModel.objects.filter(
            actor=actor,
            acao=str(AuditEventModel.AcaoChoices.CREATE),
            status=str(AuditEventModel.StatusChoices.SUCCESS),
            entidade_tipo="auth.user",
        )
        .exclude(entidade_id="")
        .order_by("-created_at", "-id")[:300]
    )

    entity_ids = []
    for event in audit_events:
        try:
            entity_ids.append(int(event.entidade_id))
        except (TypeError, ValueError):
            continue

    users_map = {
        user.pk: user
        for user in get_user_model().objects.select_related(
            "perfil",
            "vinculo_cargo__cargo",
            "vinculo_unidade__unidade",
        ).filter(pk__in=entity_ids)
    }

    can_view_user = actor.has_perm("auth.view_user")
    rows = []
    for event in audit_events:
        try:
            user_id = int(event.entidade_id)
        except (TypeError, ValueError):
            continue

        target_user = users_map.get(user_id)
        if target_user:
            login = target_user.username
            nome = _get_nome_completo(target_user)
            email = target_user.email or "--"
            situacao = "Ativo" if target_user.is_active else "Inativo"
            situacao_badge = "success" if target_user.is_active else "danger"
            row_modal_payload_b64 = _build_usuario_row_modal_payload(target_user)
            detail_url = reverse("usuarios:usuario-detail", kwargs={"pk": target_user.pk}) if can_view_user else ""
        else:
            login = event.entidade_label or f"ID {event.entidade_id}"
            nome = "--"
            email = "--"
            situacao = "Não localizado"
            situacao_badge = "secondary"
            detail_url = ""
            row_modal_payload_b64 = encode_modal_payload(
                title="Detalhes do registro de auditoria",
                sections=[
                    build_modal_section(
                        "Cadastro de usuário",
                        [
                            build_modal_field(label="Entidade", value=event.entidade_label or "--", full_width=True),
                            build_modal_field(label="Entidade ID", value=event.entidade_id),
                            build_modal_field(label="Executor", value=event.actor_display),
                            build_modal_field(label="Data do evento", value=event.created_at),
                            build_modal_field(label="Observação", value=event.observacao or "Cadastro registrado.", full_width=True, multiline=True),
                        ],
                    ),
                ],
            )

        rows.append(
            {
                "id": user_id,
                "login": login,
                "nome": nome,
                "email": email,
                "situacao": situacao,
                "situacao_badge": situacao_badge,
                "evento_em": event.created_at,
                "detail_url": detail_url,
                "row_modal_payload_b64": row_modal_payload_b64,
            }
        )

    return {
        "auditoria_usuarios_usuario_titulo": "Usuários cadastrados por você",
        "auditoria_usuarios_usuario_data_label": "Cadastrado em",
        "auditoria_usuarios_usuario_rows": rows,
        "auditoria_usuarios_usuario_empty_message": "Nenhum cadastro de usuário realizado por você até o momento.",
    }


def _ensure_user_profiles():
    user_model = get_user_model()
    missing_profiles = list(user_model.objects.filter(perfil__isnull=True))
    if missing_profiles:
        UsuarioPerfil.objects.bulk_create(
            [UsuarioPerfil(user=user) for user in missing_profiles],
            ignore_conflicts=True,
        )


class UsuarioDashboardView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "auth.view_user"
    template_name = "usuarios/usuario_dashboard.html"

    def get_context_data(self, **kwargs):
        _ensure_user_profiles()
        context = super().get_context_data(**kwargs)
        cache_key = f"usuarios:dashboard:u{self.request.user.pk}"
        cached_payload = cache.get(cache_key)
        if cached_payload is not None:
            context.update(cached_payload)
            return context

        user_model = get_user_model()
        queryset = user_model.objects.select_related(
            "perfil",
            "vinculo_cargo__cargo",
            "vinculo_unidade__unidade",
        )

        total_usuarios = queryset.count()
        ativos_qs = queryset.filter(is_active=True).order_by("username")
        inativos_qs = queryset.filter(is_active=False).order_by("username")
        staff_qs = queryset.filter(is_staff=True).order_by("username")
        primeiro_acesso_qs = queryset.filter(perfil__deve_trocar_senha=True).order_by("username")
        sem_email_qs = queryset.filter(Q(email__isnull=True) | Q(email="")).order_by("username")
        sem_cargo_qs = queryset.filter(vinculo_cargo__isnull=True).order_by("username")
        sem_unidade_qs = queryset.filter(vinculo_unidade__isnull=True).order_by("username")

        list_url = reverse("usuarios:usuario-list")
        can_view_usuario = self.request.user.has_perm("auth.view_user")
        payload_resolver = lambda user_id: reverse(  # noqa: E731
            "usuarios:usuario-row-modal-payload",
            kwargs={"pk": user_id},
        )
        top_cards = {
            "total_usuarios": list_url,
            "usuarios_ativos": f"{list_url}?{urlencode({'status': 'active'})}",
            "usuarios_inativos": f"{list_url}?{urlencode({'status': 'inactive'})}",
            "usuarios_staff": f"{list_url}?{urlencode({'perfil': 'staff'})}",
            "usuarios_primeiro_acesso": f"{list_url}?{urlencode({'perfil': 'primeiro_acesso_pendente'})}",
            "usuarios_sem_email": f"{list_url}?{urlencode({'perfil': 'sem_email'})}",
        }

        usuarios_por_perfil_rows = [
            {
                "label": "Usuários ativos",
                "total": ativos_qs.count(),
                "list_url": top_cards["usuarios_ativos"],
            },
            {
                "label": "Usuários inativos",
                "total": inativos_qs.count(),
                "list_url": top_cards["usuarios_inativos"],
            },
            {
                "label": "Usuários staff",
                "total": staff_qs.count(),
                "list_url": top_cards["usuarios_staff"],
            },
            {
                "label": "Primeiro acesso pendente",
                "total": primeiro_acesso_qs.count(),
                "list_url": top_cards["usuarios_primeiro_acesso"],
            },
        ]

        dashboard_indicator_items = [
            {
                "label": "Usuários sem cargo",
                "total": sem_cargo_qs.count(),
                "button_class": "btn-warning",
                "modal_id": "usuariosIndicadoresSemCargoModal",
                "modal_title": "Usuários sem cargo",
                "modal_empty_message": "Nenhum usuário sem cargo encontrado.",
                "trigger_title": "Exibir lista de usuários sem cargo",
                "rows": _build_usuario_summary_modal_rows(
                    sem_cargo_qs,
                    can_view=can_view_usuario,
                    payload_url_resolver=payload_resolver,
                ),
            },
            {
                "label": "Usuários sem unidade",
                "total": sem_unidade_qs.count(),
                "button_class": "btn-warning",
                "modal_id": "usuariosIndicadoresSemUnidadeModal",
                "modal_title": "Usuários sem unidade",
                "modal_empty_message": "Nenhum usuário sem unidade encontrado.",
                "trigger_title": "Exibir lista de usuários sem unidade",
                "rows": _build_usuario_summary_modal_rows(
                    sem_unidade_qs,
                    can_view=can_view_usuario,
                    payload_url_resolver=payload_resolver,
                ),
            },
            {
                "label": "Sem e-mail corporativo",
                "total": sem_email_qs.count(),
                "button_class": "btn-dark",
                "modal_id": "usuariosIndicadoresSemEmailModal",
                "modal_title": "Usuários sem e-mail corporativo",
                "modal_empty_message": "Nenhum usuário sem e-mail corporativo encontrado.",
                "trigger_title": "Exibir lista de usuários sem e-mail corporativo",
                "rows": _build_usuario_summary_modal_rows(
                    sem_email_qs,
                    can_view=can_view_usuario,
                    payload_url_resolver=payload_resolver,
                ),
            },
            {
                "label": "Primeiro acesso pendente",
                "total": primeiro_acesso_qs.count(),
                "button_class": "btn-info",
                "modal_id": "usuariosIndicadoresPrimeiroAcessoModal",
                "modal_title": "Usuários com primeiro acesso pendente",
                "modal_empty_message": "Nenhum usuário com primeiro acesso pendente.",
                "trigger_title": "Exibir lista de usuários com primeiro acesso pendente",
                "rows": _build_usuario_summary_modal_rows(
                    primeiro_acesso_qs,
                    can_view=can_view_usuario,
                    payload_url_resolver=payload_resolver,
                ),
            },
        ]

        cadastros_recentes_rows = []
        for usuario in queryset.order_by("-date_joined", "-id")[:10]:
            vinculo_cargo = getattr(usuario, "vinculo_cargo", None)
            vinculo_unidade = getattr(usuario, "vinculo_unidade", None)
            cargo_nome = (
                vinculo_cargo.cargo.descricao
                if vinculo_cargo and getattr(vinculo_cargo, "cargo", None)
                else "Sem cargo"
            )
            unidade_nome = (
                vinculo_unidade.unidade.descricao
                if vinculo_unidade and getattr(vinculo_unidade, "unidade", None)
                else "Sem unidade"
            )
            cadastros_recentes_rows.append(
                {
                    "id": usuario.pk,
                    "login": usuario.username,
                    "nome": _get_nome_completo(usuario),
                    "vinculo": f"{cargo_nome} | {unidade_nome}",
                    "data_cadastro": usuario.date_joined,
                    "situacao": "Ativo" if usuario.is_active else "Inativo",
                    "situacao_badge": "success" if usuario.is_active else "danger",
                    "detail_url": reverse("usuarios:usuario-detail", kwargs={"pk": usuario.pk}) if can_view_usuario else "",
                    "row_modal_payload_url": reverse(
                        "usuarios:usuario-row-modal-payload",
                        kwargs={"pk": usuario.pk},
                    ),
                }
            )

        payload = {
            "total_usuarios": total_usuarios,
            "active_usuarios": ativos_qs.count(),
            "inactive_usuarios": inativos_qs.count(),
            "staff_usuarios": staff_qs.count(),
            "usuarios_primeiro_acesso_pendente": primeiro_acesso_qs.count(),
            "usuarios_sem_email_corporativo": sem_email_qs.count(),
            "card_links": top_cards,
            "dashboard_top_cards": [
            {
                "label": "Total de usuários",
                "total": total_usuarios,
                "bg_class": "bg-info",
                "icon": "fa-users",
                "link": top_cards["total_usuarios"],
            },
            {
                "label": "Usuários ativos",
                "total": ativos_qs.count(),
                "bg_class": "bg-success",
                "icon": "fa-user-check",
                "link": top_cards["usuarios_ativos"],
            },
            {
                "label": "Usuários inativos",
                "total": inativos_qs.count(),
                "bg_class": "bg-danger",
                "icon": "fa-user-times",
                "link": top_cards["usuarios_inativos"],
            },
            {
                "label": "Usuários staff",
                "total": staff_qs.count(),
                "bg_class": "bg-primary",
                "icon": "fa-user-cog",
                "link": top_cards["usuarios_staff"],
            },
            {
                "label": "Primeiro acesso pendente",
                "total": primeiro_acesso_qs.count(),
                "bg_class": "bg-warning",
                "icon": "fa-key",
                "link": top_cards["usuarios_primeiro_acesso"],
            },
            {
                "label": "Sem e-mail corporativo",
                "total": sem_email_qs.count(),
                "bg_class": "bg-secondary",
                "icon": "fa-envelope-open-text",
                "link": top_cards["usuarios_sem_email"],
            },
            ],
            "usuarios_por_perfil_rows": usuarios_por_perfil_rows,
            "dashboard_indicator_items": dashboard_indicator_items,
            "cadastros_recentes_rows": cadastros_recentes_rows,
        }
        cache.set(cache_key, payload, timeout=USUARIOS_DASHBOARD_CACHE_TTL_SECONDS)
        context.update(payload)
        return context


class UsuarioListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "auth.view_user"
    model = get_user_model()
    template_name = "usuarios/usuario_list.html"
    context_object_name = "usuarios"
    def get_paginate_by(self, queryset):
        return get_listagens_linhas_por_pagina()

    def get_queryset(self):
        user_model = get_user_model()
        _ensure_user_profiles()

        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "all").strip().lower()
        perfil = self.request.GET.get("perfil", "").strip().lower()

        queryset = user_model.objects.select_related(
            "perfil", "vinculo_cargo__cargo", "vinculo_unidade__unidade"
        ).prefetch_related("groups")

        if query:
            termos = [termo.strip() for termo in query.split() if termo.strip()]
            for termo in termos:
                queryset = queryset.filter(
                    Q(username__icontains=termo)
                    | Q(first_name__icontains=termo)
                    | Q(last_name__icontains=termo)
                    | Q(email__icontains=termo)
                    | Q(perfil__matricula__icontains=termo)
                    | Q(perfil__login_ad__icontains=termo)
                )

        if status == "active":
            queryset = queryset.filter(is_active=True)
        elif status == "inactive":
            queryset = queryset.filter(is_active=False)

        if perfil == "staff":
            queryset = queryset.filter(is_staff=True)
        elif perfil == "nao_staff":
            queryset = queryset.filter(is_staff=False)
        elif perfil == "primeiro_acesso_pendente":
            queryset = queryset.filter(perfil__deve_trocar_senha=True)
        elif perfil == "sem_email":
            queryset = queryset.filter(Q(email__isnull=True) | Q(email=""))
        elif perfil == "sem_cargo":
            queryset = queryset.filter(vinculo_cargo__isnull=True)
        elif perfil == "sem_unidade":
            queryset = queryset.filter(vinculo_unidade__isnull=True)

        return queryset.order_by("username")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        users_qs = get_user_model().objects.all()
        params = self.request.GET.copy()
        params.pop("page", None)
        query_hash = md5(self.request.META.get("QUERY_STRING", "").encode("utf-8")).hexdigest()
        cache_key = f"usuarios:list:ctx:u{self.request.user.pk}:q{query_hash}"
        cached_summary = cache.get(cache_key)
        if cached_summary is None:
            cached_summary = {
                "total_usuarios": users_qs.count(),
                "active_usuarios": users_qs.filter(is_active=True).count(),
                "inactive_usuarios": users_qs.filter(is_active=False).count(),
                "staff_usuarios": users_qs.filter(is_staff=True).count(),
                "q": self.request.GET.get("q", "").strip(),
                "status": self.request.GET.get("status", "all").strip().lower(),
                "perfil": self.request.GET.get("perfil", "").strip().lower(),
                "perfil_options": [
                    ("", "Todos os perfis"),
                    ("staff", "Somente staff"),
                    ("nao_staff", "Somente não staff"),
                    ("primeiro_acesso_pendente", "Primeiro acesso pendente"),
                    ("sem_email", "Sem e-mail corporativo"),
                    ("sem_cargo", "Sem cargo"),
                    ("sem_unidade", "Sem unidade"),
                ],
                "querystring": params.urlencode(),
            }
            cache.set(cache_key, cached_summary, timeout=USUARIOS_LIST_CACHE_TTL_SECONDS)

        context.update(cached_summary)
        context["filtered_usuarios"] = (
            context["paginator"].count if context.get("paginator") else len(context["usuarios"])
        )
        for usuario in context["usuarios"]:
            usuario.row_modal_payload_url = reverse(
                "usuarios:usuario-row-modal-payload",
                kwargs={"pk": usuario.pk},
            )
        return context


class UsuarioRowModalPayloadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.view_user"

    def get(self, request, pk: int, *args, **kwargs):
        usuario = (
            get_user_model()
            .objects.select_related("perfil", "vinculo_cargo__cargo", "vinculo_unidade__unidade")
            .filter(pk=pk)
            .first()
        )
        if not usuario:
            return JsonResponse({"detail": "Usuário não encontrado."}, status=404)
        return JsonResponse(
            {
                "payload_b64": _build_usuario_row_modal_payload(usuario),
                "detail_url": reverse("usuarios:usuario-detail", kwargs={"pk": usuario.pk}),
            }
        )


class UsuarioDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "auth.view_user"
    model = get_user_model()
    template_name = "usuarios/usuario_detail.html"
    context_object_name = "user_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.object)
        cargo = getattr(getattr(self.object, "vinculo_cargo", None), "cargo", None)
        unidade = getattr(getattr(self.object, "vinculo_unidade", None), "unidade", None)
        context["perfil"] = perfil
        context["cargo_atual"] = cargo
        context["unidade_atual"] = unidade
        return context


class UsuarioCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    permission_required = "auth.add_user"
    model = get_user_model()
    form_class = UsuarioAdminCreateForm
    template_name = "usuarios/usuario_form.html"

    def form_valid(self, form):
        self.object = form.save()
        is_ajax = self.request.headers.get("x-requested-with") == "XMLHttpRequest"
        if is_ajax:
            return JsonResponse(
                {
                    "ok": True,
                    "message": "Usuário criado com sucesso.",
                    "redirect_url": self.get_success_url(),
                }
            )
        messages.success(
            self.request,
            "Usuário criado com sucesso. No primeiro acesso, use o login do sistema como senha provisória.",
        )
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        if self.request.headers.get("x-requested-with") == "XMLHttpRequest":
            errors = []
            for field, messages_list in form.errors.items():
                for message in messages_list:
                    if field == "__all__":
                        errors.append(str(message))
                    else:
                        label = form.fields.get(field).label if field in form.fields else field
                        errors.append(f"{label}: {message}")
            message = "Não foi possível salvar o usuário."
            if errors:
                message = " ".join(errors)
            return JsonResponse(
                {"ok": False, "message": message, "errors": form.errors.get_json_data()},
                status=400,
            )
        return super().form_invalid(form)

    def get_success_url(self):
        return reverse("usuarios:usuario-detail", kwargs={"pk": self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_create"] = True
        context.update(_build_usuario_resumo_context(actor=self.request.user))
        context.update(_build_usuario_form_auditoria_context(actor=self.request.user))
        return context


class UsuarioUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    permission_required = "auth.change_user"
    model = get_user_model()
    form_class = UsuarioAdminUpdateForm
    template_name = "usuarios/usuario_form.html"
    context_object_name = "user_obj"

    def post(self, request, *args, **kwargs):
        if request.POST.get("action") == "update_photo":
            self.object = self.get_object()
            return self._handle_photo_update()
        return super().post(request, *args, **kwargs)

    def _handle_photo_update(self):
        is_ajax = self.request.headers.get("x-requested-with") == "XMLHttpRequest"
        foto_perfil = self.request.FILES.get("foto_perfil")
        clear_requested = bool(self.request.POST.get("foto_perfil-clear"))
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.object)

        if foto_perfil:
            perfil.foto_perfil = foto_perfil
            perfil.save()
            if is_ajax:
                return JsonResponse(
                    {
                        "ok": True,
                        "message": "Foto de perfil atualizada com sucesso.",
                        "foto_url": perfil.foto_perfil.url,
                        "filename": perfil.foto_perfil.name,
                        "cleared": False,
                    }
                )
            messages.success(self.request, "Foto de perfil atualizada com sucesso.")
        elif clear_requested:
            if perfil.foto_perfil:
                perfil.foto_perfil.delete(save=False)
            perfil.foto_perfil = None
            perfil.save()
            if is_ajax:
                return JsonResponse(
                    {
                        "ok": True,
                        "message": "Foto de perfil removida com sucesso.",
                        "foto_url": "",
                        "filename": "",
                        "cleared": True,
                    }
                )
            messages.success(self.request, "Foto de perfil removida com sucesso.")
        else:
            message = "Selecione uma foto para enviar ou marque Limpar."
            if is_ajax:
                return JsonResponse({"ok": False, "message": message}, status=400)
            messages.warning(self.request, message)

        return HttpResponseRedirect(reverse("usuarios:usuario-update", kwargs={"pk": self.object.pk}))

    def form_valid(self, form):
        self.object = form.save()
        messages.success(self.request, "Usuário atualizado com sucesso.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse("usuarios:usuario-detail", kwargs={"pk": self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.object)
        context["is_create"] = False
        context["perfil_obj"] = perfil
        context.update(_build_usuario_resumo_context(actor=self.request.user))
        context.update(_build_usuario_form_auditoria_context(actor=self.request.user))
        return context


class UsuarioStatusToggleView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.change_user"

    def post(self, request, pk: int, *args, **kwargs):
        user_model = get_user_model()
        target_user = get_object_or_404(user_model, pk=pk)

        if request.user.pk == target_user.pk and target_user.is_active:
            messages.error(request, "Não é permitido inativar o próprio usuário logado.")
            return HttpResponseRedirect(reverse("usuarios:usuario-detail", kwargs={"pk": request.user.pk}))

        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=["is_active"])

        if target_user.is_active:
            messages.success(request, "Usuário ativado com sucesso.")
        else:
            messages.success(request, "Usuário inativado com sucesso.")

        next_url = request.POST.get("next", "").strip()
        if next_url:
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(reverse("usuarios:usuario-detail", kwargs={"pk": target_user.pk}))


class PrimeiroAcessoSenhaView(LoginRequiredMixin, FormView):
    template_name = "usuarios/primeiro_acesso_senha.html"
    form_class = PrimeiroAcessoSenhaForm
    success_url = reverse_lazy("core:home")

    def dispatch(self, request, *args, **kwargs):
        if not _must_change_password(request.user):
            return HttpResponseRedirect(self.success_url)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        user = form.save()
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.request.user)
        perfil.deve_trocar_senha = False
        perfil.save(update_fields=["deve_trocar_senha"])
        update_session_auth_hash(self.request, user)
        _register_password_audit_event(
            request=self.request,
            target_user=user,
            observacao="Usuário definiu a senha no primeiro acesso.",
            force_change=False,
        )
        messages.success(self.request, "Senha definida com sucesso.")
        return super().form_valid(form)


class MinhaSenhaAlteracaoView(LoginRequiredMixin, FormView):
    template_name = "usuarios/minha_senha_form.html"
    form_class = MinhaSenhaAlteracaoForm
    success_url = reverse_lazy("usuarios:meu-perfil")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        history_rows = _get_password_change_history_for_user(
            self.request.user,
            limit=120,
        )
        itens_por_pagina = get_usuarios_historico_alteracoes_senha_limite()
        paginator = Paginator(history_rows, itens_por_pagina)
        page_obj = paginator.get_page(self.request.GET.get("password_page"))
        params = self.request.GET.copy()
        params.pop("password_page", None)

        context["password_change_history"] = list(page_obj.object_list)
        context["password_history_page_obj"] = page_obj
        context["password_history_paginator"] = paginator
        context["password_history_is_paginated"] = page_obj.has_other_pages()
        context["password_history_querystring"] = params.urlencode()
        context["password_history_items_per_page"] = itens_por_pagina
        return context

    def form_valid(self, form):
        user = form.save()
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)
        if perfil.deve_trocar_senha:
            perfil.deve_trocar_senha = False
            perfil.save(update_fields=["deve_trocar_senha"])
        update_session_auth_hash(self.request, user)
        _register_password_audit_event(
            request=self.request,
            target_user=user,
            observacao="Usuário alterou a própria senha.",
            force_change=False,
        )
        messages.success(self.request, "Senha alterada com sucesso.")
        return super().form_valid(form)


class UsuarioResetSenhaView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    permission_required = "auth.change_user"
    template_name = "usuarios/usuario_reset_senha_form.html"
    form_class = UsuarioResetSenhaForm

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(get_user_model(), pk=kwargs["pk"])
        if request.user.pk == self.target_user.pk:
            messages.warning(request, "Use a tela de alterar senha para modificar sua própria senha.")
            return HttpResponseRedirect(reverse("usuarios:minha-senha"))
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.target_user
        return kwargs

    def get_success_url(self):
        return reverse("usuarios:usuario-detail", kwargs={"pk": self.target_user.pk})

    def form_valid(self, form):
        user = form.save()
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)
        if not perfil.deve_trocar_senha:
            perfil.deve_trocar_senha = True
            perfil.save(update_fields=["deve_trocar_senha"])
        _register_password_audit_event(
            request=self.request,
            target_user=user,
            observacao="Senha resetada por administrador com exigência de troca no próximo acesso.",
            force_change=True,
        )
        messages.success(
            self.request,
            "Senha resetada com sucesso. O usuário deverá cadastrar nova senha no próximo acesso.",
        )
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.target_user)
        context["target_user"] = self.target_user
        context["target_perfil"] = perfil
        return context


class MeuPerfilDetailView(LoginRequiredMixin, TemplateView):
    template_name = "usuarios/meu_perfil_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.request.user)
        cargo = getattr(getattr(self.request.user, "vinculo_cargo", None), "cargo", None)
        unidade = getattr(getattr(self.request.user, "vinculo_unidade", None), "unidade", None)
        context["user_obj"] = self.request.user
        context["perfil"] = perfil
        context["cargo_atual"] = cargo
        context["unidade_atual"] = unidade
        return context


class MeuPerfilUpdateView(LoginRequiredMixin, UpdateView):
    model = get_user_model()
    form_class = MeuPerfilForm
    template_name = "usuarios/meu_perfil_form.html"

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        if self.request.POST.get("action") == "update_photo":
            self.object = self.request.user
            foto_perfil = form.cleaned_data.get("foto_perfil")
            is_ajax = self.request.headers.get("x-requested-with") == "XMLHttpRequest"
            clear_requested = bool(self.request.POST.get("foto_perfil-clear"))
            perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.object)
            if foto_perfil:
                perfil.foto_perfil = foto_perfil
                perfil.save()
                if is_ajax:
                    return JsonResponse(
                        {
                            "ok": True,
                            "message": "Foto de perfil atualizada com sucesso.",
                            "foto_url": perfil.foto_perfil.url,
                            "filename": perfil.foto_perfil.name,
                            "cleared": False,
                        }
                    )
                messages.success(self.request, "Foto de perfil atualizada com sucesso.")
            elif clear_requested:
                if perfil.foto_perfil:
                    perfil.foto_perfil.delete(save=False)
                perfil.foto_perfil = None
                perfil.save()
                if is_ajax:
                    return JsonResponse(
                        {
                            "ok": True,
                            "message": "Foto de perfil removida com sucesso.",
                            "foto_url": "",
                            "filename": "",
                            "cleared": True,
                        }
                    )
                messages.success(self.request, "Foto de perfil removida com sucesso.")
            else:
                if is_ajax:
                    return JsonResponse(
                        {
                            "ok": False,
                            "message": "Selecione uma foto para enviar ou marque Limpar.",
                        },
                        status=400,
                    )
                messages.warning(self.request, "Selecione uma foto para enviar ou marque Limpar.")
            return HttpResponseRedirect(reverse("usuarios:meu-perfil-update"))

        self.object = form.save()
        messages.success(self.request, "Perfil atualizado com sucesso.")
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        if (
            self.request.POST.get("action") == "update_photo"
            and self.request.headers.get("x-requested-with") == "XMLHttpRequest"
        ):
            errors = []
            for field, messages_list in form.errors.items():
                for message in messages_list:
                    if field == "__all__":
                        errors.append(str(message))
                    else:
                        label = form.fields.get(field).label if field in form.fields else field
                        errors.append(f"{label}: {message}")
            message = "Não foi possível atualizar a foto."
            if errors:
                message = " ".join(errors)
            return JsonResponse({"ok": False, "message": message}, status=400)
        return super().form_invalid(form)

    def get_success_url(self):
        return reverse("usuarios:meu-perfil")


class RecuperacaoSenhaCorporativaView(PasswordResetView):
    form_class = RecuperacaoSenhaCorporativaForm
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")


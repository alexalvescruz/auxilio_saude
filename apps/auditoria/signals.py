from __future__ import annotations

from typing import Any, cast

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver

from apps.cargos.models import Cargo
from apps.core.models import ParametroSistema
from apps.unidades.models import UnidadeAdministrativa
from apps.usuarios.models import UsuarioPerfil

from .context import get_current_request
from .models import AuditEvent
from .services import compute_changed_fields, log_event, snapshot_instance

TRACKED_FIELDS: dict[type, list[str]] = {
    get_user_model(): [
        "username",
        "first_name",
        "last_name",
        "email",
        "is_active",
        "is_staff",
        "is_superuser",
    ],
    UsuarioPerfil: [
        "matricula",
        "login_ad",
        "email_pessoal",
        "data_nascimento",
        "data_ingresso_tjsp",
        "data_desligamento_tjsp",
        "endereco",
        "telefone",
        "deve_trocar_senha",
        "foto_perfil",
    ],
    Cargo: [
        "descricao",
        "codigo_integracao",
        "is_comissionado",
        "ativo",
        "vigencia_inicio",
        "vigencia_fim",
    ],
    UnidadeAdministrativa: [
        "descricao",
        "sigla",
        "grupo",
        "codigo_integracao",
        "lotacao_data_inicial",
        "lotacao_data_final",
        "unidade_vinculada",
        "telefone",
        "ramal",
        "email_unidade",
        "ativo",
        "vigencia_inicio",
        "vigencia_fim",
    ],
    Group: ["name"],
    ParametroSistema: [
        "timeout_inatividade_minutos",
        "mensagens_auto_fechamento_segundos",
    ],
}


def _resolve_status_action(created: bool, after_changed: dict[str, Any], default_action: str) -> str:
    if created:
        return cast(str, AuditEvent.AcaoChoices.CREATE)

    if "is_active" in after_changed:
        return (
            cast(str, AuditEvent.AcaoChoices.ACTIVATE)
            if bool(after_changed["is_active"])
            else cast(str, AuditEvent.AcaoChoices.DEACTIVATE)
        )
    if "ativo" in after_changed:
        return (
            cast(str, AuditEvent.AcaoChoices.ACTIVATE)
            if bool(after_changed["ativo"])
            else cast(str, AuditEvent.AcaoChoices.DEACTIVATE)
        )
    return default_action


@receiver(pre_save)
def cache_snapshot_before_save(sender, instance, **kwargs):
    fields = TRACKED_FIELDS.get(sender)
    if not fields:
        return

    request = get_current_request()
    if request is None:
        return

    if not instance.pk:
        instance._audit_before_snapshot = {}
        return

    previous_instance = sender.objects.filter(pk=instance.pk).first()
    if previous_instance is None:
        instance._audit_before_snapshot = {}
        return

    instance._audit_before_snapshot = snapshot_instance(previous_instance, fields)


@receiver(post_save)
def log_model_save(sender, instance, created: bool, **kwargs):
    fields = TRACKED_FIELDS.get(sender)
    if not fields:
        return

    request = get_current_request()
    if request is None:
        return

    after_snapshot = snapshot_instance(instance, fields)
    before_snapshot = getattr(instance, "_audit_before_snapshot", {})

    if created:
        changed_fields = sorted(after_snapshot.keys())
        before_changed: dict[str, Any] = {}
        after_changed = after_snapshot
    else:
        changed_fields, before_changed, after_changed = compute_changed_fields(
            before_snapshot,
            after_snapshot,
        )
        if not changed_fields:
            return

    acao = _resolve_status_action(
        created=created,
        after_changed=after_changed,
        default_action=cast(str, AuditEvent.AcaoChoices.UPDATE),
    )

    log_event(
        modulo=sender._meta.app_label,
        acao=acao,
        status=cast(str, AuditEvent.StatusChoices.SUCCESS),
        entidade_tipo=f"{sender._meta.app_label}.{sender._meta.model_name}",
        entidade_id=str(instance.pk or ""),
        entidade_label=str(instance)[:255],
        changed_fields=changed_fields,
        before_data=before_changed,
        after_data=after_changed,
    )


@receiver(m2m_changed, sender=get_user_model().groups.through)
def log_user_groups_change(sender, instance, action, pk_set, **kwargs):
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    if get_current_request() is None:
        return

    changed_ids = sorted(pk_set) if pk_set else []
    log_event(
        modulo="acesso",
        acao=cast(str, AuditEvent.AcaoChoices.GROUP_LINK_CHANGE),
        status=cast(str, AuditEvent.StatusChoices.SUCCESS),
        entidade_tipo="auth.user",
        entidade_id=str(instance.pk),
        entidade_label=getattr(instance, "username", str(instance))[:255],
        changed_fields=["groups"],
        before_data={"operacao": action},
        after_data={
            "ids_alterados": changed_ids,
            "total_grupos": instance.groups.count(),
        },
        observacao="Alteração de vínculos de grupos do usuário.",
    )


@receiver(m2m_changed, sender=Group.permissions.through)
def log_group_permissions_change(sender, instance, action, pk_set, **kwargs):
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    if get_current_request() is None:
        return

    changed_ids = sorted(pk_set) if pk_set else []
    log_event(
        modulo="acesso",
        acao=cast(str, AuditEvent.AcaoChoices.PERMISSION_CHANGE),
        status=cast(str, AuditEvent.StatusChoices.SUCCESS),
        entidade_tipo="auth.group",
        entidade_id=str(instance.pk),
        entidade_label=getattr(instance, "name", str(instance))[:255],
        changed_fields=["permissions"],
        before_data={"operacao": action},
        after_data={
            "ids_alterados": changed_ids,
            "total_permissoes": instance.permissions.count(),
        },
        observacao="Alteração de permissões do grupo institucional.",
    )


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    log_event(
        modulo="autenticacao",
        tela="login",
        acao=cast(str, AuditEvent.AcaoChoices.LOGIN),
        status=cast(str, AuditEvent.StatusChoices.SUCCESS),
        entidade_tipo="auth.user",
        entidade_id=str(user.pk),
        entidade_label=user.username[:255],
        request=request,
        actor=user,
        observacao="Autenticação concluída com sucesso.",
    )


@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    if user is None:
        return
    log_event(
        modulo="autenticacao",
        tela="logout",
        acao=cast(str, AuditEvent.AcaoChoices.LOGOUT),
        status=cast(str, AuditEvent.StatusChoices.SUCCESS),
        entidade_tipo="auth.user",
        entidade_id=str(user.pk),
        entidade_label=user.username[:255],
        request=request,
        actor=user,
        observacao="Sessão encerrada pelo usuário.",
    )


@receiver(user_login_failed)
def log_login_failed(sender, credentials, request, **kwargs):
    attempted_login = (credentials or {}).get("username", "")
    log_event(
        modulo="autenticacao",
        tela="login",
        acao=cast(str, AuditEvent.AcaoChoices.LOGIN_FAILED),
        status=cast(str, AuditEvent.StatusChoices.DENIED),
        entidade_tipo="auth.user",
        entidade_id="",
        entidade_label=str(attempted_login)[:255],
        request=request,
        actor=None,
        actor_login=str(attempted_login)[:150],
        actor_nome="",
        observacao="Tentativa de autenticação inválida.",
    )

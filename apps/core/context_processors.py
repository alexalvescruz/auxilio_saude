from __future__ import annotations

from apps.core.services.system_parameters import get_mensagens_auto_fechamento_segundos


def session_timeout_context(request):
    if not request.user.is_authenticated:
        return {"session_timeout_seconds": None}

    try:
        timeout_seconds = int(request.session.get_expiry_age())
    except Exception:
        timeout_seconds = None

    return {"session_timeout_seconds": timeout_seconds}


def ui_feedback_context(request):
    try:
        seconds = int(get_mensagens_auto_fechamento_segundos())
    except Exception:
        seconds = 15

    if seconds < 1:
        seconds = 1

    return {"mensagens_auto_fechamento_segundos": seconds}


def _empty_nav_permissions() -> dict[str, bool]:
    return {
        "show_governanca_acesso_menu": False,
        "can_view_acesso_dashboard": False,
        "can_view_group_list": False,
        "can_view_user_links": False,
        "show_cargos_menu": False,
        "can_view_cargos_dashboard": False,
        "can_view_cargo_list": False,
        "can_add_cargo": False,
        "show_unidades_menu": False,
        "can_view_unidades_dashboard": False,
        "can_view_unidade_list": False,
        "can_add_unidade": False,
        "show_usuarios_menu": False,
        "can_view_usuarios_dashboard": False,
        "can_view_usuario_list": False,
        "can_add_usuario": False,
        "can_change_own_password": False,
        "can_access_profile": False,
        "can_manage_system_parameters": False,
        "can_view_auditoria": False,
        "can_access_django_admin": False,
        "show_operation_section": False,
        "show_governanca_shortcuts": False,
    }


def navigation_permissions_context(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"nav_permissions": _empty_nav_permissions()}

    perm_set = getattr(request, "_nav_permissions_perm_set_cache", None)
    if perm_set is None:
        perm_set = user.get_all_permissions()
        request._nav_permissions_perm_set_cache = perm_set

    def has_perm(permission_code: str) -> bool:
        return permission_code in perm_set

    can_view_group_list = has_perm("auth.view_group")
    can_add_group = has_perm("auth.add_group")
    can_change_group = has_perm("auth.change_group")
    can_view_user_links = has_perm("auth.view_user")
    can_change_user = has_perm("auth.change_user")
    can_add_usuario = has_perm("auth.add_user")

    can_view_cargo_list = has_perm("cargos.view_cargo")
    can_add_cargo = has_perm("cargos.add_cargo")
    can_view_cargos_dashboard = can_view_cargo_list

    can_view_unidade_list = has_perm("unidades.view_unidadeadministrativa")
    can_add_unidade = has_perm("unidades.add_unidadeadministrativa")
    can_view_unidades_dashboard = can_view_unidade_list

    can_view_usuarios_dashboard = has_perm("auth.view_user")

    can_manage_system_parameters = has_perm("core.change_parametrosistema")
    can_view_auditoria = has_perm("auditoria.view_auditevent")
    can_access_django_admin = bool(user.is_staff)

    show_governanca_acesso_menu = any(
        [
            can_view_group_list,
            can_add_group,
            can_change_group,
            can_view_user_links,
            can_change_user,
        ]
    )
    show_cargos_menu = can_view_cargo_list or can_add_cargo
    show_unidades_menu = can_view_unidade_list or can_add_unidade
    show_usuarios_menu = can_view_usuarios_dashboard or can_view_user_links or can_add_usuario
    show_operation_section = any(
        [
            can_manage_system_parameters,
            can_view_auditoria,
            can_access_django_admin,
        ]
    )
    show_governanca_shortcuts = any(
        [
            can_view_group_list,
            can_view_user_links,
            can_view_cargo_list,
            can_view_cargos_dashboard,
            can_view_unidade_list,
            can_view_unidades_dashboard,
            can_view_usuarios_dashboard,
            can_manage_system_parameters,
            can_view_auditoria,
            can_access_django_admin,
        ]
    )

    nav_permissions = _empty_nav_permissions()
    nav_permissions.update(
        {
            "show_governanca_acesso_menu": show_governanca_acesso_menu,
            "can_view_acesso_dashboard": show_governanca_acesso_menu,
            "can_view_group_list": can_view_group_list,
            "can_view_user_links": can_view_user_links,
            "show_cargos_menu": show_cargos_menu,
            "can_view_cargos_dashboard": can_view_cargos_dashboard,
            "can_view_cargo_list": can_view_cargo_list,
            "can_add_cargo": can_add_cargo,
            "show_unidades_menu": show_unidades_menu,
            "can_view_unidades_dashboard": can_view_unidades_dashboard,
            "can_view_unidade_list": can_view_unidade_list,
            "can_add_unidade": can_add_unidade,
            "show_usuarios_menu": show_usuarios_menu,
            "can_view_usuarios_dashboard": can_view_usuarios_dashboard,
            "can_view_usuario_list": can_view_user_links,
            "can_add_usuario": can_add_usuario,
            "can_change_own_password": True,
            "can_access_profile": True,
            "can_manage_system_parameters": can_manage_system_parameters,
            "can_view_auditoria": can_view_auditoria,
            "can_access_django_admin": can_access_django_admin,
            "show_operation_section": show_operation_section,
            "show_governanca_shortcuts": show_governanca_shortcuts,
        }
    )

    return {"nav_permissions": nav_permissions}

import csv
from hashlib import md5
from typing import Any

from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from apps.core.services.list_row_modal import (
    build_modal_field,
    build_modal_section,
    encode_modal_payload,
)
from apps.core.services.system_parameters import get_listagens_linhas_por_pagina
from apps.usuarios.models import UsuarioPerfil

from .forms import GroupCreateForm, GroupPermissionsForm, UserGroupsForm

ACESSO_LIST_CACHE_TTL_SECONDS = 60


def _build_filtered_groups_queryset(*, query: str):
    queryset = Group.objects.prefetch_related("permissions__content_type").annotate(
        permission_count=Count("permissions", distinct=True)
    )
    if query:
        queryset = queryset.filter(name__icontains=query)
    return queryset.order_by("name")


def _build_filtered_users_queryset(*, query: str, status: str):
    queryset = get_user_model().objects.prefetch_related("groups")
    if query:
        queryset = queryset.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )

    if status == "active":
        queryset = queryset.filter(is_active=True)
    elif status == "inactive":
        queryset = queryset.filter(is_active=False)
    elif status == "staff":
        queryset = queryset.filter(is_staff=True)

    return queryset.order_by("username")


def mask_email(email: str) -> str:
    if "@" not in email:
        return "***"

    local, domain = email.split("@", 1)
    local_visible = local[:2]
    masked_local = f"{local_visible}{'*' * max(len(local) - len(local_visible), 1)}"

    domain_parts = domain.split(".")
    domain_name = domain_parts[0] if domain_parts else domain
    domain_suffix = ".".join(domain_parts[1:]) if len(domain_parts) > 1 else ""
    domain_visible = domain_name[:1]
    masked_domain_name = f"{domain_visible}{'*' * max(len(domain_name) - len(domain_visible), 1)}"

    if domain_suffix:
        return f"{masked_local}@{masked_domain_name}.{domain_suffix}"
    return f"{masked_local}@{masked_domain_name}"


def build_user_overview_rows(users_qs) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for user in users_qs:
        perfil = getattr(user, "perfil", None)
        vinculo_cargo = getattr(user, "vinculo_cargo", None)
        cargo = vinculo_cargo.cargo if vinculo_cargo else None
        full_name = user.get_full_name().strip() or user.username
        foto_url = ""
        if perfil and getattr(perfil, "foto_perfil", None):
            try:
                foto_url = perfil.foto_perfil.url
            except ValueError:
                foto_url = ""
        rows.append(
            {
                "user_id": user.pk,
                "full_name": full_name,
                "login": user.username,
                "matricula": (perfil.matricula if perfil and perfil.matricula else "--"),
                "cargo": cargo.descricao if cargo else "--",
                "foto_url": foto_url,
                "status": "Ativo" if user.is_active else "Inativo",
                "status_badge": "success" if user.is_active else "danger",
            }
        )
    return rows


def build_group_summary_modal_data(group: Group) -> dict[str, Any]:
    permissions_qs = group.permissions.select_related("content_type").order_by(
        "content_type__app_label",
        "content_type__model",
        "codename",
    )

    permissions_modal_rows = [
        {
            "app_label": permission.content_type.app_label.upper(),
            "model_label": permission.content_type.model.replace("_", " ").title(),
            "codename": permission.codename,
            "name": permission.name,
        }
        for permission in permissions_qs
    ]

    apps_map: dict[str, dict[str, Any]] = {}
    for permission in permissions_qs:
        app_key = permission.content_type.app_label
        model_label = permission.content_type.model.replace("_", " ").title()
        if app_key not in apps_map:
            apps_map[app_key] = {
                "app_label": app_key.upper(),
                "models": set(),
                "permissions_count": 0,
            }
        app_data = apps_map[app_key]
        app_data["models"].add(model_label)
        app_data["permissions_count"] += 1

    apps_modal_rows = []
    for app_key in sorted(apps_map.keys()):
        app_data = apps_map[app_key]
        models = sorted(app_data["models"])
        apps_modal_rows.append(
            {
                "app_label": app_data["app_label"],
                "models_count": len(models),
                "models": ", ".join(models),
                "permissions_count": app_data["permissions_count"],
            }
        )

    users_qs = group.user_set.select_related("perfil", "vinculo_cargo__cargo").order_by(
        "first_name",
        "last_name",
        "username",
    )
    users_modal_rows = build_user_overview_rows(users_qs)

    return {
        "permissions_modal_rows": permissions_modal_rows,
        "apps_modal_rows": apps_modal_rows,
        "users_modal_rows": users_modal_rows,
        "apps_coverage_count": len(apps_modal_rows),
    }


def build_group_audit_context(group: Group) -> dict[str, object]:
    group_content_type = ContentType.objects.get_for_model(Group)
    log_entries = LogEntry.objects.filter(
        content_type=group_content_type,
        object_id=str(group.pk),
    ).select_related("user")
    created_log = log_entries.filter(action_flag=ADDITION).order_by("action_time").first()
    if created_log is None:
        created_log = log_entries.order_by("action_time").first()
    updated_log = log_entries.filter(action_flag=CHANGE).order_by("action_time").last()
    if updated_log is None:
        updated_log = created_log

    return {
        "group_created_by": created_log.user if created_log else None,
        "group_created_at": created_log.action_time if created_log else None,
        "group_updated_by": updated_log.user if updated_log else None,
        "group_updated_at": updated_log.action_time if updated_log else None,
    }


def _user_display_name(user) -> str:
    full_name = user.get_full_name().strip()
    return full_name or user.username


def _build_group_row_modal_payload(group: Group) -> str:
    permissions = sorted(
        group.permissions.all(),
        key=lambda permission: (
            permission.content_type.app_label,
            permission.content_type.model,
            permission.codename,
        ),
    )
    permissions_lines = [
        f"{permission.content_type.app_label.upper()} / "
        f"{permission.content_type.model.replace('_', ' ').title()} / "
        f"{permission.codename} - {permission.name}"
        for permission in permissions
    ]

    return encode_modal_payload(
        title="Detalhes completos do grupo",
        sections=[
            build_modal_section(
                "Dados do grupo",
                [
                    build_modal_field(label="Nome do grupo", value=group.name, full_width=True),
                    build_modal_field(label="Total de permissões", value=len(permissions)),
                ],
            ),
            build_modal_section(
                "Permissões vinculadas",
                [
                    build_modal_field(
                        label="Permissões",
                        value="\n".join(permissions_lines),
                        full_width=True,
                        multiline=True,
                    ),
                ],
            ),
        ],
    )


def _build_user_groups_row_modal_payload(user_obj, *, can_view_full_email: bool) -> str:
    if not user_obj.email:
        email_value = None
    elif can_view_full_email:
        email_value = user_obj.email
    else:
        email_value = mask_email(user_obj.email)
    group_names = sorted([group.name for group in user_obj.groups.all()])
    return encode_modal_payload(
        title="Detalhes completos do usuário",
        sections=[
            build_modal_section(
                "Identificação",
                [
                    build_modal_field(label="Usuário", value=user_obj.username),
                    build_modal_field(label="Nome completo", value=_user_display_name(user_obj)),
                    build_modal_field(label="E-mail corporativo", value=email_value),
                ],
            ),
            build_modal_section(
                "Vínculos de acesso",
                [
                    build_modal_field(
                        label="Grupos institucionais",
                        value="\n".join(group_names),
                        full_width=True,
                        multiline=True,
                    ),
                    build_modal_field(label="Usuário ativo", value=user_obj.is_active),
                    build_modal_field(label="Acesso ao admin", value=user_obj.is_staff),
                ],
            ),
        ],
    )


class AcessoHomeView(LoginRequiredMixin, TemplateView):
    template_name = "acesso/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user_model = get_user_model()

        total_users = user_model.objects.count()
        active_users = user_model.objects.filter(is_active=True).count()
        inactive_users = user_model.objects.filter(is_active=False).count()
        total_groups = Group.objects.count()
        groups_with_permissions = Group.objects.filter(permissions__isnull=False).distinct().count()
        groups_without_permissions_qs = (
            Group.objects.annotate(permission_count=Count("permissions", distinct=True))
            .filter(permission_count=0)
            .order_by("name")
        )
        groups_without_permissions_rows = [
            {
                "id": group.id,
                "name": group.name,
            }
            for group in groups_without_permissions_qs
        ]

        users_without_groups_qs = (
            user_model.objects.filter(groups__isnull=True)
            .select_related("perfil", "vinculo_cargo__cargo")
            .distinct()
            .order_by("first_name", "last_name", "username")
        )
        users_without_groups_rows = build_user_overview_rows(users_without_groups_qs)
        active_users_without_groups_rows = build_user_overview_rows(
            users_without_groups_qs.filter(is_active=True)
        )
        groups_without_permissions = len(groups_without_permissions_rows)
        users_without_groups = len(users_without_groups_rows)
        active_users_without_groups = len(active_users_without_groups_rows)

        context.update(
            {
                "total_users": total_users,
                "active_users": active_users,
                "inactive_users": inactive_users,
                "total_groups": total_groups,
                "groups_with_permissions": groups_with_permissions,
                "groups_without_permissions": groups_without_permissions,
                "users_without_groups": users_without_groups,
                "active_users_without_groups": active_users_without_groups,
                "groups_without_permissions_rows": groups_without_permissions_rows,
                "users_without_groups_rows": users_without_groups_rows,
                "active_users_without_groups_rows": active_users_without_groups_rows,
            }
        )
        return context


class GroupListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "auth.view_group"
    model = Group
    template_name = "acesso/group_list.html"
    context_object_name = "groups"
    def get_paginate_by(self, queryset):
        return get_listagens_linhas_por_pagina()

    def get_queryset(self):
        query = self.request.GET.get("q", "").strip()
        return _build_filtered_groups_queryset(query=query)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        groups_qs = Group.objects.all()
        query = self.request.GET.get("q", "").strip()
        params = self.request.GET.copy()
        params.pop("page", None)
        query_hash = md5(self.request.META.get("QUERY_STRING", "").encode("utf-8")).hexdigest()
        cache_key = f"acesso:groups:list:ctx:u{self.request.user.pk}:q{query_hash}"
        cached_summary = cache.get(cache_key)
        if cached_summary is None:
            cached_summary = {
                "total_groups": groups_qs.count(),
                "groups_with_permissions": groups_qs.filter(permissions__isnull=False).distinct().count(),
                "q": query,
                "querystring": params.urlencode(),
            }
            cache.set(cache_key, cached_summary, timeout=ACESSO_LIST_CACHE_TTL_SECONDS)

        context.update(cached_summary)
        context["filtered_groups"] = context["paginator"].count if context.get("paginator") else len(context["groups"])
        groups_modal_data = []
        for group in context["groups"]:
            permissions = sorted(
                group.permissions.all(),
                key=lambda permission: (
                    permission.content_type.app_label,
                    permission.content_type.model,
                    permission.name,
                ),
            )
            groups_modal_data.append(
                {
                    "group_id": group.pk,
                    "group_name": group.name,
                    "total": len(permissions),
                    "permissions": [
                        {
                            "app_label": permission.content_type.app_label.upper(),
                            "model_label": permission.content_type.model.replace("_", " ").title(),
                            "name": permission.name,
                            "codename": permission.codename,
                        }
                        for permission in permissions
                    ],
                }
            )
            group.row_modal_payload_url = reverse("acesso:group-row-modal-payload", kwargs={"pk": group.pk})
        context["groups_modal_data"] = groups_modal_data
        return context


class GroupExportCsvView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.view_group"

    def get(self, request, *args, **kwargs):
        query = request.GET.get("q", "").strip()
        queryset = _build_filtered_groups_queryset(query=query)
        timestamp = timezone.localtime().strftime("%Y%m%d_%H%M%S")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="grupos_institucionais_{timestamp}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            [
                "Grupo",
                "Total de permissões",
            ]
        )
        for group in queryset:
            writer.writerow(
                [
                    group.name or "",
                    group.permission_count,
                ]
            )
        return response


class GroupCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    permission_required = "auth.add_group"
    model = Group
    form_class = GroupCreateForm
    template_name = "acesso/group_form.html"

    def get_success_url(self):
        return reverse("acesso:group-detail", kwargs={"pk": self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["total_groups"] = Group.objects.count()
        context["groups_with_permissions"] = Group.objects.filter(permissions__isnull=False).distinct().count()
        context["groups_without_permissions"] = max(
            context["total_groups"] - context["groups_with_permissions"],
            0,
        )
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        LogEntry.objects.log_actions(
            user_id=self.request.user.pk,
            queryset=Group.objects.filter(pk=self.object.pk),
            action_flag=ADDITION,
            change_message="Grupo institucional criado pela tela de governança.",
            single_object=True,
        )
        return response


class GroupDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "auth.view_group"
    model = Group
    template_name = "acesso/group_detail.html"
    context_object_name = "group_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        permissions_qs = self.object.permissions.select_related("content_type").order_by(
            "content_type__app_label",
            "content_type__model",
            "codename",
        )
        paginator = Paginator(permissions_qs, get_listagens_linhas_por_pagina())
        page_obj = paginator.get_page(self.request.GET.get("page"))
        params = self.request.GET.copy()
        params.pop("page", None)

        context["page_obj"] = page_obj
        context["paginator"] = paginator
        context["is_paginated"] = page_obj.has_other_pages()
        context["querystring"] = params.urlencode()
        context.update(build_group_summary_modal_data(self.object))
        context.update(build_group_audit_context(self.object))
        return context


class GroupPermissionsUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    permission_required = "auth.change_group"
    model = Group
    form_class = GroupPermissionsForm
    template_name = "acesso/group_permissions_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        modal_data = build_group_summary_modal_data(self.object)
        context["total_permissions"] = Permission.objects.count()
        context["selected_permissions"] = len(modal_data["permissions_modal_rows"])
        context["apps_coverage"] = modal_data["apps_coverage_count"]
        context.update(modal_data)
        context.update(build_group_audit_context(self.object))
        return context

    def get_success_url(self):
        return reverse("acesso:group-detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        response = super().form_valid(form)
        LogEntry.objects.log_actions(
            user_id=self.request.user.pk,
            queryset=Group.objects.filter(pk=self.object.pk),
            action_flag=CHANGE,
            change_message="Permissões do grupo atualizadas pela tela institucional.",
            single_object=True,
        )
        return response


class UserListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "auth.view_user"
    model = get_user_model()
    template_name = "acesso/user_list.html"
    context_object_name = "users"
    def get_paginate_by(self, queryset):
        return get_listagens_linhas_por_pagina()

    def get_queryset(self):
        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "all").strip().lower()
        return _build_filtered_users_queryset(query=query, status=status)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        users_qs = get_user_model().objects.all()
        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "all").strip().lower()
        params = self.request.GET.copy()
        params.pop("page", None)
        query_hash = md5(self.request.META.get("QUERY_STRING", "").encode("utf-8")).hexdigest()
        cache_key = f"acesso:users:list:ctx:u{self.request.user.pk}:q{query_hash}"
        cached_summary = cache.get(cache_key)
        if cached_summary is None:
            cached_summary = {
                "total_users": users_qs.count(),
                "active_users": users_qs.filter(is_active=True).count(),
                "inactive_users": users_qs.filter(is_active=False).count(),
                "staff_users": users_qs.filter(is_staff=True).count(),
                "q": query,
                "status": status,
                "querystring": params.urlencode(),
            }
            cache.set(cache_key, cached_summary, timeout=ACESSO_LIST_CACHE_TTL_SECONDS)

        context.update(cached_summary)
        context["filtered_users"] = context["paginator"].count if context.get("paginator") else len(context["users"])
        can_view_full_email = self.request.user.has_perm("auth.change_user")
        context["can_view_full_email"] = can_view_full_email

        for user in context["users"]:
            if not user.email:
                user.email_display = ""
            elif can_view_full_email:
                user.email_display = user.email
            else:
                user.email_display = mask_email(user.email)
            user.row_modal_payload_url = reverse(
                "acesso:user-row-modal-payload",
                kwargs={"pk": user.pk},
            )
        return context


class UserExportCsvView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.view_user"

    @staticmethod
    def _profile_label(user_obj) -> str:
        if user_obj.is_superuser:
            return "Superusuario"
        if user_obj.is_staff:
            return "Staff"
        return "Operacional"

    @staticmethod
    def _status_label(user_obj) -> str:
        return "Ativo" if user_obj.is_active else "Inativo"

    def get(self, request, *args, **kwargs):
        query = request.GET.get("q", "").strip()
        status = request.GET.get("status", "all").strip().lower()
        queryset = _build_filtered_users_queryset(query=query, status=status)
        can_view_full_email = request.user.has_perm("auth.change_user")
        timestamp = timezone.localtime().strftime("%Y%m%d_%H%M%S")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="usuarios_vinculos_{timestamp}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            [
                "Usuario",
                "Nome completo",
                "E-mail",
                "Status",
                "Perfil",
                "Grupos",
            ]
        )
        for user_obj in queryset:
            full_name = user_obj.get_full_name().strip() or user_obj.username
            if not user_obj.email:
                email_display = ""
            elif can_view_full_email:
                email_display = user_obj.email
            else:
                email_display = mask_email(user_obj.email)
            groups_display = ", ".join(sorted(group.name for group in user_obj.groups.all()))
            writer.writerow(
                [
                    user_obj.username,
                    full_name,
                    email_display,
                    self._status_label(user_obj),
                    self._profile_label(user_obj),
                    groups_display,
                ]
            )
        return response


class GroupRowModalPayloadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.view_group"

    def get(self, request, pk: int, *args, **kwargs):
        group = Group.objects.prefetch_related("permissions__content_type").filter(pk=pk).first()
        if not group:
            return JsonResponse({"detail": "Grupo não encontrado."}, status=404)
        return JsonResponse(
            {
                "payload_b64": _build_group_row_modal_payload(group),
                "detail_url": reverse("acesso:group-detail", kwargs={"pk": group.pk}),
            }
        )


class UserRowModalPayloadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.view_user"

    def get(self, request, pk: int, *args, **kwargs):
        user_obj = get_user_model().objects.prefetch_related("groups").filter(pk=pk).first()
        if not user_obj:
            return JsonResponse({"detail": "Usuário não encontrado."}, status=404)
        can_view_full_email = request.user.has_perm("auth.change_user")
        return JsonResponse(
            {
                "payload_b64": _build_user_groups_row_modal_payload(
                    user_obj,
                    can_view_full_email=can_view_full_email,
                ),
                "detail_url": reverse("acesso:user-detail", kwargs={"pk": user_obj.pk}),
            }
        )


class UserDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "auth.view_user"
    model = get_user_model()
    template_name = "acesso/user_detail.html"
    context_object_name = "user_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.object)
        cargo = getattr(getattr(self.object, "vinculo_cargo", None), "cargo", None)
        unidade = getattr(getattr(self.object, "vinculo_unidade", None), "unidade", None)
        can_view_full_email = self.request.user.has_perm("auth.change_user")

        if not self.object.email:
            user_email_display = "--"
        elif can_view_full_email:
            user_email_display = self.object.email
        else:
            user_email_display = mask_email(self.object.email)

        context["perfil_obj"] = perfil
        context["cargo_atual"] = cargo
        context["unidade_atual"] = unidade
        context["grupos_usuario"] = self.object.groups.order_by("name")
        context["linked_groups"] = self.object.groups.count()
        context["user_email_display"] = user_email_display
        return context


class UserStatusToggleView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.change_user"

    def post(self, request, pk: int, *args, **kwargs):
        user_model = get_user_model()
        target_user = get_object_or_404(user_model, pk=pk)

        if request.user.pk == target_user.pk and target_user.is_active:
            messages.error(request, "Não é permitido inativar o próprio usuário logado.")
            return HttpResponseRedirect(reverse("acesso:user-detail", kwargs={"pk": target_user.pk}))

        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=["is_active"])

        if target_user.is_active:
            messages.success(request, "Usuário ativado com sucesso.")
        else:
            messages.success(request, "Usuário inativado com sucesso.")

        next_url = request.POST.get("next", "").strip()
        if next_url:
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(reverse("acesso:user-detail", kwargs={"pk": target_user.pk}))


class UserGroupsUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    permission_required = "auth.change_user"
    model = get_user_model()
    form_class = UserGroupsForm
    template_name = "acesso/user_groups_form.html"
    context_object_name = "user_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["total_groups"] = Group.objects.count()
        context["linked_groups"] = self.object.groups.count()
        return context

    def get_success_url(self):
        return reverse("acesso:user-list")

from __future__ import annotations

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.db import connections
from django.db.models import Count
from django.db.utils import OperationalError
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView, UpdateView

from apps.auditoria.models import AuditEvent
from apps.cargos.models import Cargo
from apps.unidades.models import UnidadeAdministrativa

from .forms import ParametroSistemaForm
from .models import ParametroSistema

HOME_DASHBOARD_CACHE_TTL_SECONDS = 60


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        cache_key = f"core:home:v2:u{user.pk}"
        cached_payload = cache.get(cache_key)
        if cached_payload is not None:
            context.update(cached_payload)
            return context

        user_model = get_user_model()
        users_qs = user_model.objects.select_related("perfil")
        grupos_qs = Group.objects.all()
        cargos_qs = Cargo.objects.all()
        unidades_qs = UnidadeAdministrativa.objects.all()
        auditoria_qs = AuditEvent.objects.all()

        users_total = users_qs.count()
        users_active = users_qs.filter(is_active=True).count()
        users_staff = users_qs.filter(is_staff=True).count()
        users_sem_cargo = users_qs.filter(vinculo_cargo__isnull=True).count()
        users_sem_unidade = users_qs.filter(vinculo_unidade__isnull=True).count()

        grupos_total = grupos_qs.count()
        grupos_com_permissoes = grupos_qs.annotate(total_permissoes=Count("permissions")).filter(
            total_permissoes__gt=0
        ).count()

        cargos_total = cargos_qs.count()
        cargos_ativos = cargos_qs.filter(ativo=True).count()
        cargos_comissionados = cargos_qs.filter(is_comissionado=True).count()

        unidades_total = unidades_qs.count()
        unidades_ativas = unidades_qs.filter(ativo=True).count()

        agora = timezone.now()
        auditoria_24h = auditoria_qs.filter(created_at__gte=agora - timedelta(hours=24)).count()
        auditoria_7d = auditoria_qs.filter(created_at__gte=agora - timedelta(days=7)).count()

        cards = [
            {
                "value": grupos_total,
                "label": "Grupos de acesso",
                "description": "Gestão de perfis e permissões institucionais.",
                "bg_class": "bg-info",
                "icon": "fas fa-users-cog",
                "url": reverse("acesso:group-list") if user.has_perm("auth.view_group") else "",
                "footer_label": "Abrir grupos",
            },
            {
                "value": users_active,
                "label": "Usuários ativos",
                "description": f"Total cadastrado: {users_total}.",
                "bg_class": "bg-success",
                "icon": "fas fa-user-check",
                "url": reverse("usuarios:usuario-list") if user.has_perm("auth.view_user") else "",
                "footer_label": "Abrir usuários",
            },
            {
                "value": cargos_ativos,
                "label": "Cargos ativos",
                "description": f"Total de cargos: {cargos_total}.",
                "bg_class": "bg-primary",
                "icon": "fas fa-briefcase",
                "url": reverse("cargos:cargo-list") if user.has_perm("cargos.view_cargo") else "",
                "footer_label": "Abrir cargos",
            },
            {
                "value": unidades_ativas,
                "label": "Unidades ativas",
                "description": f"Total de unidades: {unidades_total}.",
                "bg_class": "bg-warning",
                "icon": "fas fa-building",
                "url": (
                    reverse("unidades:unidade-list")
                    if user.has_perm("unidades.view_unidadeadministrativa")
                    else ""
                ),
                "footer_label": "Abrir unidades",
            },
        ]

        recent_audits = []
        if user.has_perm("auditoria.view_auditevent"):
            recent_audits = list(
                auditoria_qs.only(
                    "id",
                    "created_at",
                    "modulo",
                    "acao",
                    "status",
                    "actor_login",
                    "actor_nome",
                )
                .order_by("-created_at", "-id")[:8]
            )

        payload = {
            "cards": cards,
            "kpis": {
                "users_total": users_total,
                "users_active": users_active,
                "users_staff": users_staff,
                "users_sem_cargo": users_sem_cargo,
                "users_sem_unidade": users_sem_unidade,
                "grupos_total": grupos_total,
                "grupos_com_permissoes": grupos_com_permissoes,
                "cargos_total": cargos_total,
                "cargos_ativos": cargos_ativos,
                "cargos_comissionados": cargos_comissionados,
                "unidades_total": unidades_total,
                "unidades_ativas": unidades_ativas,
                "auditoria_24h": auditoria_24h,
                "auditoria_7d": auditoria_7d,
            },
            "recent_audits": recent_audits,
            "auditoria_list_url": reverse("auditoria:event-list")
            if user.has_perm("auditoria.view_auditevent")
            else "",
        }
        cache.set(cache_key, payload, timeout=HOME_DASHBOARD_CACHE_TTL_SECONDS)
        context.update(payload)
        return context


class SystemParametersUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    permission_required = "core.change_parametrosistema"
    model = ParametroSistema
    form_class = ParametroSistemaForm
    template_name = "core/system_parameters_form.html"

    def get_object(self, queryset=None):
        return ParametroSistema.get_solo()

    def get_success_url(self):
        return reverse("core:system-parameters")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Parâmetros do sistema atualizados com sucesso.")
        return response


class HealthReadyView(View):
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        checks = {"database": "ok", "cache": "ok"}
        is_healthy = True

        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except OperationalError:
            checks["database"] = "error"
            is_healthy = False

        cache_key = "health:ready:ping"
        try:
            cache.set(cache_key, "ok", timeout=10)
            if cache.get(cache_key) != "ok":
                raise RuntimeError("Cache readback failed")
        except Exception:
            checks["cache"] = "error"
            is_healthy = False

        return JsonResponse(
            {
                "status": "ok" if is_healthy else "degraded",
                "checks": checks,
            },
            status=200 if is_healthy else 503,
        )

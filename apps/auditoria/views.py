from __future__ import annotations

import json
from datetime import date, timedelta
from hashlib import md5
from urllib.parse import urlencode

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.cache import cache
from django.db.models import Count, Q
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView

from apps.core.services.list_row_modal import (
    build_modal_field,
    build_modal_section,
    encode_modal_payload,
)
from apps.core.services.system_parameters import get_listagens_linhas_por_pagina

from .models import AuditEvent

AUDITORIA_DASHBOARD_CACHE_TTL_SECONDS = 60
AUDITORIA_LIST_CACHE_TTL_SECONDS = 60


def _as_json_block(value) -> str:
    if not value:
        return "--"
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def _build_event_row_modal_payload(event: AuditEvent) -> str:
    changed_fields = event.changed_fields or []
    changed_fields_text = "\n".join(changed_fields) if changed_fields else "--"
    return encode_modal_payload(
        title="Detalhes completos do evento de auditoria",
        sections=[
            build_modal_section(
                "Identificação do evento",
                [
                    build_modal_field(label="Data/Hora", value=event.created_at),
                    build_modal_field(label="Request ID", value=event.request_id),
                    build_modal_field(label="Módulo", value=event.modulo),
                    build_modal_field(label="Tela", value=event.tela),
                    build_modal_field(label="Ação", value=event.get_acao_display()),
                    build_modal_field(label="Status", value=event.get_status_display()),
                ],
            ),
            build_modal_section(
                "Executor e requisição",
                [
                    build_modal_field(label="Executor", value=event.actor_display),
                    build_modal_field(label="Método HTTP", value=event.method),
                    build_modal_field(label="IP", value=event.ip_address),
                    build_modal_field(label="Caminho", value=event.path, full_width=True),
                    build_modal_field(label="Query string", value=event.query_string, full_width=True, multiline=True),
                    build_modal_field(label="User agent", value=event.user_agent, full_width=True, multiline=True),
                ],
            ),
            build_modal_section(
                "Entidade auditada",
                [
                    build_modal_field(label="Tipo da entidade", value=event.entidade_tipo),
                    build_modal_field(label="ID da entidade", value=event.entidade_id),
                    build_modal_field(label="Descrição da entidade", value=event.entidade_label, full_width=True),
                ],
            ),
            build_modal_section(
                "Alterações e observações",
                [
                    build_modal_field(
                        label="Campos alterados",
                        value=changed_fields_text,
                        full_width=True,
                        multiline=True,
                    ),
                    build_modal_field(
                        label="Dados anteriores",
                        value=_as_json_block(event.before_data),
                        full_width=True,
                        multiline=True,
                    ),
                    build_modal_field(
                        label="Dados novos",
                        value=_as_json_block(event.after_data),
                        full_width=True,
                        multiline=True,
                    ),
                    build_modal_field(label="Observação", value=event.observacao, full_width=True, multiline=True),
                ],
            ),
        ],
    )


def _serialize_event_row(event: AuditEvent) -> dict:
    return {
        "pk": event.pk,
        "created_at": event.created_at,
        "modulo": event.modulo,
        "status": event.status,
        "status_label": event.get_status_display(),
        "acao_label": event.get_acao_display(),
        "entidade_tipo": event.entidade_tipo,
        "entidade_id": event.entidade_id,
        "actor_display": event.actor_display,
        "row_modal_payload_url": reverse("auditoria:event-row-modal-payload", kwargs={"pk": event.pk}),
    }


class AuditDashboardView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "auditoria.view_auditevent"
    template_name = "auditoria/auditoria_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        cache_key = f"auditoria:dashboard:u{self.request.user.pk}:d{today:%Y%m%d}"
        cached_payload = cache.get(cache_key)
        if cached_payload is not None:
            context.update(cached_payload)
            return context

        queryset = AuditEvent.objects.select_related("actor")
        now = timezone.now()
        list_url = reverse("auditoria:event-list")

        total_events = queryset.count()
        eventos_hoje = queryset.filter(created_at__date=today).count()
        eventos_sucesso = queryset.filter(status=AuditEvent.StatusChoices.SUCCESS).count()
        eventos_negados = queryset.filter(status=AuditEvent.StatusChoices.DENIED).count()
        eventos_erro = queryset.filter(status=AuditEvent.StatusChoices.ERROR).count()
        falhas_login = queryset.filter(acao=AuditEvent.AcaoChoices.LOGIN_FAILED).count()
        eventos_ultimas_24h = queryset.filter(created_at__gte=now - timedelta(hours=24)).count()

        context["total_events"] = total_events
        context["events_today"] = eventos_hoje
        context["events_success"] = eventos_sucesso
        context["events_denied"] = eventos_negados
        context["events_errors"] = eventos_erro
        context["events_login_failed"] = falhas_login
        context["events_last_24h"] = eventos_ultimas_24h

        today_iso = today.isoformat()
        context["card_links"] = {
            "total_events": list_url,
            "events_today": f"{list_url}?{urlencode({'data_inicial': today_iso, 'data_final': today_iso})}",
            "events_success": f"{list_url}?{urlencode({'status': AuditEvent.StatusChoices.SUCCESS})}",
            "events_denied": f"{list_url}?{urlencode({'status': AuditEvent.StatusChoices.DENIED})}",
            "events_errors": f"{list_url}?{urlencode({'status': AuditEvent.StatusChoices.ERROR})}",
            "events_login_failed": f"{list_url}?{urlencode({'acao': AuditEvent.AcaoChoices.LOGIN_FAILED})}",
        }

        modulos_rows = []
        modulos_agg = queryset.values("modulo").annotate(total=Count("id")).order_by("-total", "modulo")[:12]
        for row in modulos_agg:
            modulo_value = (row.get("modulo") or "").strip()
            modulos_rows.append(
                {
                    "modulo": modulo_value.upper() if modulo_value else "NÃO INFORMADO",
                    "total": row["total"],
                    "list_url": (
                        f"{list_url}?{urlencode({'modulo': modulo_value})}" if modulo_value else ""
                    ),
                }
            )
        context["eventos_por_modulo"] = modulos_rows

        acoes_rows = []
        acoes_agg = queryset.values("acao").annotate(total=Count("id")).order_by("-total", "acao")[:12]
        acoes_labels = dict(AuditEvent.AcaoChoices.choices)
        for row in acoes_agg:
            acao_value = row["acao"]
            acoes_rows.append(
                {
                    "acao": acao_value,
                    "label": acoes_labels.get(acao_value, acao_value),
                    "total": row["total"],
                    "list_url": f"{list_url}?{urlencode({'acao': acao_value})}",
                }
            )
        context["eventos_por_acao"] = acoes_rows

        recentes = list(queryset.order_by("-created_at", "-id")[:10])
        recentes_rows = [_serialize_event_row(event) for event in recentes]

        criticos = list(
            queryset.filter(
                Q(status=AuditEvent.StatusChoices.DENIED)
                | Q(status=AuditEvent.StatusChoices.ERROR)
                | Q(acao=AuditEvent.AcaoChoices.LOGIN_FAILED)
            ).order_by("-created_at", "-id")[:10]
        )
        criticos_rows = [_serialize_event_row(event) for event in criticos]

        payload = {
            "total_events": total_events,
            "events_today": eventos_hoje,
            "events_success": eventos_sucesso,
            "events_denied": eventos_negados,
            "events_errors": eventos_erro,
            "events_login_failed": falhas_login,
            "events_last_24h": eventos_ultimas_24h,
            "card_links": context["card_links"],
            "eventos_por_modulo": modulos_rows,
            "eventos_por_acao": acoes_rows,
            "eventos_recentes": recentes_rows,
            "eventos_criticos_recentes": criticos_rows,
        }
        cache.set(cache_key, payload, timeout=AUDITORIA_DASHBOARD_CACHE_TTL_SECONDS)
        context.update(payload)
        return context


class AuditEventListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "auditoria.view_auditevent"
    model = AuditEvent
    template_name = "auditoria/event_list.html"
    context_object_name = "events"

    def get_paginate_by(self, queryset):
        return get_listagens_linhas_por_pagina()

    def get_queryset(self):
        queryset = AuditEvent.objects.select_related("actor")

        query = self.request.GET.get("q", "").strip()
        modulo = self.request.GET.get("modulo", "").strip()
        acao = self.request.GET.get("acao", "").strip()
        status = self.request.GET.get("status", "").strip()
        data_inicial = self.request.GET.get("data_inicial", "").strip()
        data_final = self.request.GET.get("data_final", "").strip()

        self._consulta_iniciada = any([query, modulo, acao, status, data_inicial, data_final])
        if not self._consulta_iniciada:
            return queryset.none()

        if query:
            queryset = queryset.filter(
                Q(actor_login__icontains=query)
                | Q(actor_nome__icontains=query)
                | Q(entidade_tipo__icontains=query)
                | Q(entidade_id__icontains=query)
                | Q(entidade_label__icontains=query)
                | Q(path__icontains=query)
                | Q(observacao__icontains=query)
                | Q(request_id__icontains=query)
            )

        if modulo:
            queryset = queryset.filter(modulo=modulo)
        if acao:
            queryset = queryset.filter(acao=acao)
        if status:
            queryset = queryset.filter(status=status)

        if data_inicial:
            try:
                start = date.fromisoformat(data_inicial)
                queryset = queryset.filter(created_at__date__gte=start)
            except ValueError:
                pass

        if data_final:
            try:
                end = date.fromisoformat(data_final)
                queryset = queryset.filter(created_at__date__lte=end)
            except ValueError:
                pass

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)

        base_qs = AuditEvent.objects.all()
        today = timezone.localdate()
        query_hash = md5(self.request.META.get("QUERY_STRING", "").encode("utf-8")).hexdigest()
        cache_key = f"auditoria:list:ctx:u{self.request.user.pk}:q{query_hash}:d{today:%Y%m%d}"
        cached_summary = cache.get(cache_key)
        if cached_summary is None:
            cached_summary = {
                "total_events": base_qs.count(),
                "events_today": base_qs.filter(created_at__date=today).count(),
                "events_errors": base_qs.filter(status=AuditEvent.StatusChoices.ERROR).count(),
                "events_denied": base_qs.filter(status=AuditEvent.StatusChoices.DENIED).count(),
                "consulta_iniciada": bool(getattr(self, "_consulta_iniciada", False)),
                "q": self.request.GET.get("q", "").strip(),
                "modulo": self.request.GET.get("modulo", "").strip(),
                "acao": self.request.GET.get("acao", "").strip(),
                "status": self.request.GET.get("status", "").strip(),
                "data_inicial": self.request.GET.get("data_inicial", "").strip(),
                "data_final": self.request.GET.get("data_final", "").strip(),
                "querystring": params.urlencode(),
                "modulos_disponiveis": list(
                    AuditEvent.objects.values_list("modulo", flat=True).distinct().order_by("modulo")
                ),
                "acoes_disponiveis": list(AuditEvent.AcaoChoices.choices),
                "status_disponiveis": list(AuditEvent.StatusChoices.choices),
            }
            cache.set(cache_key, cached_summary, timeout=AUDITORIA_LIST_CACHE_TTL_SECONDS)

        context.update(cached_summary)
        context["consulta_iniciada"] = bool(getattr(self, "_consulta_iniciada", False))
        context["filtered_events"] = (
            context["paginator"].count if context["consulta_iniciada"] and context.get("paginator") else 0
        )
        for event in context["events"]:
            event.row_modal_payload_url = reverse("auditoria:event-row-modal-payload", kwargs={"pk": event.pk})
        return context


class AuditEventRowModalPayloadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auditoria.view_auditevent"

    def get(self, request, pk: int, *args, **kwargs):
        event = AuditEvent.objects.select_related("actor").filter(pk=pk).first()
        if not event:
            return JsonResponse({"detail": "Evento não encontrado."}, status=404)
        return JsonResponse(
            {
                "payload_b64": _build_event_row_modal_payload(event),
                "detail_url": reverse("auditoria:event-detail", kwargs={"pk": event.pk}),
            }
        )


class AuditEventDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "auditoria.view_auditevent"
    model = AuditEvent
    template_name = "auditoria/event_detail.html"
    context_object_name = "event_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["before_keys"] = sorted((self.object.before_data or {}).keys())
        context["after_keys"] = sorted((self.object.after_data or {}).keys())
        return context

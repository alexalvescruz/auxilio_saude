from hashlib import md5
from typing import Any
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q
from django.http import HttpRequest, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from apps.core.services.lifecycle import aplicar_auditoria_e_vigencia
from apps.core.services.list_row_modal import (
    build_modal_field,
    build_modal_section,
    encode_modal_payload,
)
from apps.core.services.system_parameters import get_listagens_linhas_por_pagina

from .forms import CargoForm
from .models import Cargo, CargoFuncionario

CARGOS_DASHBOARD_CACHE_TTL_SECONDS = 60
CARGOS_LIST_CACHE_TTL_SECONDS = 60


def _build_cargo_modal_payload(cargo: Cargo) -> str:
    return encode_modal_payload(
        title="Detalhes completos do cargo",
        sections=[
            build_modal_section(
                "Dados do cargo",
                [
                    build_modal_field(label="Descrição do cargo", value=cargo.descricao, full_width=True),
                    build_modal_field(label="Código de integração", value=cargo.codigo_integracao),
                    build_modal_field(label="Cargo pai", value=cargo.cargo_pai.descricao if cargo.cargo_pai_id else None),
                    build_modal_field(label="Cargo em comissão", value=cargo.is_comissionado),
                    build_modal_field(label="Cargo de comando", value=cargo.is_comando),
                    build_modal_field(label="Cargo ativo", value=cargo.ativo),
                ],
            ),
            build_modal_section(
                "Vigência institucional",
                [
                    build_modal_field(label="Vigência inicial", value=cargo.vigencia_inicio),
                    build_modal_field(label="Vigência final", value=cargo.vigencia_fim),
                ],
            ),
        ],
    )


def _build_cargo_summary_rows(queryset, *, payload_url_resolver=None):
    rows = []
    for cargo in queryset:
        row = {
            "id": cargo.pk,
            "descricao": cargo.descricao,
            "codigo_integracao": cargo.codigo_integracao or "--",
            "tipo": "Comissionado" if cargo.is_comissionado else "Efetivo",
            "tipo_badge": "warning" if cargo.is_comissionado else "secondary",
            "is_comando": cargo.is_comando,
            "status": "Ativo" if cargo.ativo else "Inativo",
            "status_badge": "success" if cargo.ativo else "danger",
            "funcionarios_count": getattr(cargo, "funcionarios_count", 0),
            "ultima_vinculacao_em": getattr(cargo, "ultima_vinculacao_em", None),
        }
        if payload_url_resolver:
            row["row_modal_payload_url"] = payload_url_resolver(cargo.pk)
        else:
            row["row_modal_payload_b64"] = _build_cargo_modal_payload(cargo)
        rows.append(row)
    return rows


class CargoDashboardView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "cargos.view_cargo"
    template_name = "cargos/cargo_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cache_key = f"cargos:dashboard:u{self.request.user.pk}"
        cached_payload = cache.get(cache_key)
        if cached_payload is not None:
            context.update(cached_payload)
            return context

        base_qs = Cargo.objects.annotate(
            funcionarios_count=Count("vinculos_funcionarios", distinct=True),
            ultima_vinculacao_em=Max("vinculos_funcionarios__criado_em"),
        )
        payload_resolver = lambda cargo_id: reverse(  # noqa: E731
            "cargos:cargo-row-modal-payload",
            kwargs={"pk": cargo_id},
        )

        total_cargos = base_qs.count()
        active_cargos = base_qs.filter(ativo=True).count()
        inactive_cargos = base_qs.filter(ativo=False).count()
        comissionados_count = base_qs.filter(is_comissionado=True).count()
        efetivos_count = base_qs.filter(is_comissionado=False).count()
        cargos_com_funcionarios = base_qs.filter(funcionarios_count__gt=0).count()
        cargos_sem_funcionarios = total_cargos - cargos_com_funcionarios

        tipo_items = [
            ("Comissionado", base_qs.filter(is_comissionado=True)),
            ("Efetivo", base_qs.filter(is_comissionado=False)),
        ]
        cargos_por_tipo = []
        for index, (label, tipo_qs) in enumerate(tipo_items, start=1):
            rows = _build_cargo_summary_rows(tipo_qs.order_by("descricao"), payload_url_resolver=payload_resolver)
            cargos_por_tipo.append(
                {
                    "tipo": label,
                    "total": len(rows),
                    "modal_id": f"cargosTipoModal{index}",
                    "modal_label_id": f"cargosTipoModal{index}Label",
                    "rows": rows,
                }
            )

        list_url = reverse("cargos:cargo-list")
        payload = {
            "total_cargos": total_cargos,
            "active_cargos": active_cargos,
            "inactive_cargos": inactive_cargos,
            "comissionados_count": comissionados_count,
            "efetivos_count": efetivos_count,
            "cargos_com_funcionarios": cargos_com_funcionarios,
            "cargos_sem_funcionarios": cargos_sem_funcionarios,
            "cargos_por_tipo": cargos_por_tipo,
            "indicadores_ativos_rows": _build_cargo_summary_rows(
                base_qs.filter(ativo=True).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "indicadores_inativos_rows": _build_cargo_summary_rows(
                base_qs.filter(ativo=False).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "indicadores_comissionados_rows": _build_cargo_summary_rows(
                base_qs.filter(is_comissionado=True).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "indicadores_efetivos_rows": _build_cargo_summary_rows(
                base_qs.filter(is_comissionado=False).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "top_vinculados": _build_cargo_summary_rows(
                base_qs.filter(funcionarios_count__gt=0).order_by("-funcionarios_count", "descricao")[:10],
                payload_url_resolver=payload_resolver,
            ),
            "vinculacoes_recentes": _build_cargo_summary_rows(
                base_qs.filter(ultima_vinculacao_em__isnull=False).order_by("-ultima_vinculacao_em", "descricao")[:5],
                payload_url_resolver=payload_resolver,
            ),
            "card_links": {
            "total_cargos": list_url,
            "cargos_ativos": f"{list_url}?{urlencode({'status': 'active'})}",
            "cargos_inativos": f"{list_url}?{urlencode({'status': 'inactive'})}",
            "cargos_comissionados": f"{list_url}?{urlencode({'tipo': 'comissionado'})}",
            "cargos_efetivos": f"{list_url}?{urlencode({'tipo': 'efetivo'})}",
            "cargos_com_funcionarios": f"{list_url}?{urlencode({'vinculo': 'com'})}",
            "cargos_sem_funcionarios": f"{list_url}?{urlencode({'vinculo': 'sem'})}",
            },
        }
        cache.set(cache_key, payload, timeout=CARGOS_DASHBOARD_CACHE_TTL_SECONDS)
        context.update(payload)
        return context


class CargoListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "cargos.view_cargo"
    model = Cargo
    template_name = "cargos/cargo_list.html"
    context_object_name = "cargos"
    def get_paginate_by(self, queryset):
        return get_listagens_linhas_por_pagina()

    def get_queryset(self):
        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "all").strip().lower()
        tipo = self.request.GET.get("tipo", "all").strip().lower()
        vinculo = self.request.GET.get("vinculo", "").strip().lower()

        vinculos_qs = CargoFuncionario.objects.select_related(
            "funcionario",
            "funcionario__perfil",
        ).order_by("funcionario__first_name", "funcionario__last_name", "funcionario__username")

        queryset = Cargo.objects.prefetch_related(
            Prefetch("vinculos_funcionarios", queryset=vinculos_qs)
        ).annotate(
            funcionarios_count=Count("vinculos_funcionarios", distinct=True)
        )

        if query:
            queryset = queryset.filter(
                Q(descricao__icontains=query) | Q(codigo_integracao__icontains=query)
            )

        if status == "active":
            queryset = queryset.filter(ativo=True)
        elif status == "inactive":
            queryset = queryset.filter(ativo=False)

        if tipo == "comissionado":
            queryset = queryset.filter(is_comissionado=True)
        elif tipo == "efetivo":
            queryset = queryset.filter(is_comissionado=False)

        if vinculo == "com":
            queryset = queryset.filter(funcionarios_count__gt=0)
        elif vinculo == "sem":
            queryset = queryset.filter(funcionarios_count=0)

        return queryset.order_by("descricao")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cargos_qs = Cargo.objects.all()
        params = self.request.GET.copy()
        params.pop("page", None)
        query_hash = md5(self.request.META.get("QUERY_STRING", "").encode("utf-8")).hexdigest()
        cache_key = f"cargos:list:ctx:u{self.request.user.pk}:q{query_hash}"
        cached_summary = cache.get(cache_key)
        if cached_summary is None:
            cached_summary = {
                "total_cargos": cargos_qs.count(),
                "active_cargos": cargos_qs.filter(ativo=True).count(),
                "inactive_cargos": cargos_qs.filter(ativo=False).count(),
                "comissionados_count": cargos_qs.filter(is_comissionado=True).count(),
                "efetivos_count": cargos_qs.filter(is_comissionado=False).count(),
                "q": self.request.GET.get("q", "").strip(),
                "status": self.request.GET.get("status", "all").strip().lower(),
                "tipo": self.request.GET.get("tipo", "all").strip().lower(),
                "vinculo": self.request.GET.get("vinculo", "").strip().lower(),
                "querystring": params.urlencode(),
            }
            cache.set(cache_key, cached_summary, timeout=CARGOS_LIST_CACHE_TTL_SECONDS)

        context.update(cached_summary)
        context["filtered_cargos"] = (
            context["paginator"].count if context.get("paginator") else len(context["cargos"])
        )
        for cargo in context["cargos"]:
            cargo.row_modal_payload_url = reverse(
                "cargos:cargo-row-modal-payload",
                kwargs={"pk": cargo.pk},
            )

        cargos_modal_data = []
        for cargo in context["cargos"]:
            funcionarios = []
            for vinculo in cargo.vinculos_funcionarios.all():
                funcionario = vinculo.funcionario
                perfil = funcionario.perfil if hasattr(funcionario, "perfil") else None
                nome_completo = funcionario.get_full_name().strip() or funcionario.username
                funcionarios.append(
                    {
                        "foto_url": perfil.foto_perfil.url if perfil and perfil.foto_perfil else "",
                        "matricula": perfil.matricula if perfil and perfil.matricula else "--",
                        "nome": nome_completo,
                        "login": funcionario.username,
                        "cargo": cargo.descricao,
                    }
                )

            cargos_modal_data.append(
                {
                    "cargo_id": cargo.pk,
                    "cargo_descricao": cargo.descricao,
                    "funcionarios": funcionarios,
                    "total": len(funcionarios),
                }
            )

        context["cargos_modal_data"] = cargos_modal_data
        return context


class CargoRowModalPayloadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "cargos.view_cargo"

    def get(self, request, pk: int, *args, **kwargs):
        cargo = Cargo.objects.filter(pk=pk).first()
        if not cargo:
            return JsonResponse({"detail": "Cargo não encontrado."}, status=404)
        return JsonResponse(
            {
                "payload_b64": _build_cargo_modal_payload(cargo),
                "detail_url": reverse("cargos:cargo-detail", kwargs={"pk": cargo.pk}),
            }
        )


class CargoDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "cargos.view_cargo"
    model = Cargo
    template_name = "cargos/cargo_detail.html"
    context_object_name = "cargo_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["funcionarios_count"] = self.object.funcionarios_qs().count()
        context["comissionados_count"] = Cargo.objects.filter(is_comissionado=True).count()
        context["efetivos_count"] = Cargo.objects.filter(is_comissionado=False).count()
        return context


class CargoFormContextMixin:
    object: Cargo | None
    form_class: type[CargoForm]
    request: HttpRequest

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        context["is_create"] = self.object is None
        context["comissionados_count"] = Cargo.objects.filter(is_comissionado=True).count()
        context["efetivos_count"] = Cargo.objects.filter(is_comissionado=False).count()
        return context


class CargoCreateView(
    LoginRequiredMixin, PermissionRequiredMixin, CargoFormContextMixin, CreateView
):
    permission_required = "cargos.add_cargo"
    model = Cargo
    form_class = CargoForm
    template_name = "cargos/cargo_form.html"

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save(commit=False)
            aplicar_auditoria_e_vigencia(self.object, usuario=self.request.user)
            self.object.save()
        messages.success(self.request, "Cargo criado com sucesso.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        assert self.object is not None
        return reverse("cargos:cargo-detail", kwargs={"pk": self.object.pk})


class CargoUpdateView(
    LoginRequiredMixin, PermissionRequiredMixin, CargoFormContextMixin, UpdateView
):
    permission_required = "cargos.change_cargo"
    model = Cargo
    form_class = CargoForm
    template_name = "cargos/cargo_form.html"
    context_object_name = "cargo_obj"

    def form_valid(self, form):
        with transaction.atomic():
            previous_cargo = Cargo.objects.get(pk=self.get_object().pk)
            self.object = form.save(commit=False)
            aplicar_auditoria_e_vigencia(
                self.object,
                usuario=self.request.user,
                previous_entidade=previous_cargo,
            )
            self.object.save()
        messages.success(self.request, "Cargo atualizado com sucesso.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        assert self.object is not None
        return reverse("cargos:cargo-detail", kwargs={"pk": self.object.pk})


class CargoStatusToggleView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "cargos.change_cargo"

    def post(self, request, pk: int, *args, **kwargs):
        cargo = get_object_or_404(Cargo, pk=pk)
        previous_cargo = Cargo.objects.get(pk=pk)

        cargo.ativo = not cargo.ativo
        aplicar_auditoria_e_vigencia(
            cargo,
            usuario=request.user,
            previous_entidade=previous_cargo,
        )
        cargo.save()

        if cargo.ativo:
            messages.success(request, "Cargo ativado com sucesso.")
        else:
            messages.success(request, "Cargo inativado com sucesso.")

        next_url = request.POST.get("next", "").strip()
        if next_url:
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(reverse("cargos:cargo-detail", kwargs={"pk": cargo.pk}))


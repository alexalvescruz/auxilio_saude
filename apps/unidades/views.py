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
from apps.core.user_display import format_cargo_display_name

from .forms import UnidadeAdministrativaForm
from .models import UnidadeAdministrativa, UnidadeFuncionario

UNIDADES_DASHBOARD_CACHE_TTL_SECONDS = 60
UNIDADES_LIST_CACHE_TTL_SECONDS = 60


def _build_unidade_modal_payload(unidade: UnidadeAdministrativa) -> str:
    return encode_modal_payload(
        title="Detalhes completos da unidade",
        sections=[
            build_modal_section(
                "Identificação da unidade",
                [
                    build_modal_field(label="Descrição da unidade administrativa", value=unidade.descricao, full_width=True),
                    build_modal_field(label="Sigla", value=unidade.sigla),
                    build_modal_field(label="Grupo", value=unidade.get_grupo_display()),
                    build_modal_field(label="Código de integração", value=unidade.codigo_integracao),
                    build_modal_field(label="Unidade ativa", value=unidade.ativo),
                ],
            ),
            build_modal_section(
                "Lotação e vínculo",
                [
                    build_modal_field(label="Data inicial da lotação (origem)", value=unidade.lotacao_data_inicial),
                    build_modal_field(label="Data final da lotação (origem)", value=unidade.lotacao_data_final),
                    build_modal_field(
                        label="Unidade vinculada (superior)",
                        value=unidade.unidade_vinculada.descricao if unidade.unidade_vinculada_id else None,
                        full_width=True,
                    ),
                ],
            ),
            build_modal_section(
                "Contato",
                [
                    build_modal_field(label="Telefone", value=unidade.telefone),
                    build_modal_field(label="Ramal", value=unidade.ramal),
                    build_modal_field(label="E-mail da unidade", value=unidade.email_unidade, full_width=True),
                ],
            ),
        ],
    )


def _build_unidade_summary_rows(queryset, *, payload_url_resolver=None):
    rows = []
    for unidade in queryset:
        row = {
            "id": unidade.pk,
            "descricao": unidade.descricao,
            "sigla": unidade.sigla,
            "grupo": unidade.get_grupo_display(),
            "status": "Ativa" if unidade.ativo else "Inativa",
            "status_badge": "success" if unidade.ativo else "danger",
            "funcionarios_count": getattr(unidade, "funcionarios_count", 0),
            "subunidades_count": getattr(unidade, "subunidades_count", 0),
            "ultima_vinculacao_em": getattr(unidade, "ultima_vinculacao_em", None),
        }
        if payload_url_resolver:
            row["row_modal_payload_url"] = payload_url_resolver(unidade.pk)
        else:
            row["row_modal_payload_b64"] = _build_unidade_modal_payload(unidade)
        rows.append(row)
    return rows


class UnidadeDashboardView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "unidades.view_unidadeadministrativa"
    template_name = "unidades/unidade_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cache_key = f"unidades:dashboard:u{self.request.user.pk}"
        cached_payload = cache.get(cache_key)
        if cached_payload is not None:
            context.update(cached_payload)
            return context

        base_qs = UnidadeAdministrativa.objects.annotate(
            funcionarios_count=Count("vinculos_funcionarios", distinct=True),
            subunidades_count=Count("subunidades", distinct=True),
            ultima_vinculacao_em=Max("vinculos_funcionarios__criado_em"),
        )

        total_unidades = base_qs.count()
        active_unidades = base_qs.filter(ativo=True).count()
        inactive_unidades = base_qs.filter(ativo=False).count()
        unidades_com_funcionarios = base_qs.filter(funcionarios_count__gt=0).count()
        unidades_sem_funcionarios = total_unidades - unidades_com_funcionarios
        unidades_com_subunidades = base_qs.filter(subunidades_count__gt=0).count()
        unidades_sem_subunidades = total_unidades - unidades_com_subunidades

        grupos = list(UnidadeAdministrativa.GrupoChoices.choices)
        unidades_por_grupo = []
        payload_resolver = lambda unidade_id: reverse(  # noqa: E731
            "unidades:unidade-row-modal-payload",
            kwargs={"pk": unidade_id},
        )
        for index, (grupo_key, grupo_label) in enumerate(grupos, start=1):
            grupo_qs = base_qs.filter(grupo=grupo_key).order_by("descricao")
            rows = _build_unidade_summary_rows(grupo_qs, payload_url_resolver=payload_resolver)
            unidades_por_grupo.append(
                {
                    "grupo": grupo_label,
                    "total": len(rows),
                    "modal_id": f"unidadesGrupoModal{index}",
                    "modal_label_id": f"unidadesGrupoModal{index}Label",
                    "rows": rows,
                }
            )

        list_url = reverse("unidades:unidade-list")
        payload = {
            "total_unidades": total_unidades,
            "active_unidades": active_unidades,
            "inactive_unidades": inactive_unidades,
            "unidades_com_funcionarios": unidades_com_funcionarios,
            "unidades_sem_funcionarios": unidades_sem_funcionarios,
            "unidades_com_subunidades": unidades_com_subunidades,
            "unidades_sem_subunidades": unidades_sem_subunidades,
            "unidades_por_grupo": unidades_por_grupo,
            "indicadores_ativas_rows": _build_unidade_summary_rows(
                base_qs.filter(ativo=True).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "indicadores_inativas_rows": _build_unidade_summary_rows(
                base_qs.filter(ativo=False).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "indicadores_com_funcionarios_rows": _build_unidade_summary_rows(
                base_qs.filter(funcionarios_count__gt=0).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "indicadores_com_subunidades_rows": _build_unidade_summary_rows(
                base_qs.filter(subunidades_count__gt=0).order_by("descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "top_unidades_funcionarios": _build_unidade_summary_rows(
                base_qs.filter(funcionarios_count__gt=0).order_by("-funcionarios_count", "descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "vinculacoes_recentes": _build_unidade_summary_rows(
                base_qs.filter(ultima_vinculacao_em__isnull=False).order_by("-ultima_vinculacao_em", "descricao"),
                payload_url_resolver=payload_resolver,
            ),
            "card_links": {
            "total_unidades": list_url,
            "unidades_ativas": f"{list_url}?{urlencode({'status': 'active'})}",
            "unidades_inativas": f"{list_url}?{urlencode({'status': 'inactive'})}",
            "unidades_com_funcionarios": f"{list_url}?{urlencode({'funcionarios': 'com'})}",
            "unidades_sem_funcionarios": f"{list_url}?{urlencode({'funcionarios': 'sem'})}",
            "unidades_com_subunidades": f"{list_url}?{urlencode({'subunidades': 'com'})}",
            "unidades_sem_subunidades": f"{list_url}?{urlencode({'subunidades': 'sem'})}",
            },
        }
        cache.set(cache_key, payload, timeout=UNIDADES_DASHBOARD_CACHE_TTL_SECONDS)
        context.update(payload)
        return context


class UnidadeListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "unidades.view_unidadeadministrativa"
    model = UnidadeAdministrativa
    template_name = "unidades/unidade_list.html"
    context_object_name = "unidades"
    def get_paginate_by(self, queryset):
        return get_listagens_linhas_por_pagina()

    def get_queryset(self):
        query = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "active").strip().lower()
        funcionarios = self.request.GET.get("funcionarios", "").strip().lower()
        subunidades = self.request.GET.get("subunidades", "").strip().lower()

        vinculos_qs = UnidadeFuncionario.objects.select_related(
            "funcionario",
            "funcionario__perfil",
            "funcionario__vinculo_cargo__cargo",
        ).order_by("funcionario__first_name", "funcionario__last_name", "funcionario__username")

        queryset = UnidadeAdministrativa.objects.select_related("unidade_vinculada").prefetch_related(
            Prefetch("vinculos_funcionarios", queryset=vinculos_qs)
        ).annotate(funcionarios_count=Count("vinculos_funcionarios", distinct=True))
        if query:
            queryset = queryset.filter(
                Q(descricao__icontains=query)
                | Q(sigla__icontains=query)
                | Q(codigo_integracao__icontains=query)
                | Q(grupo__icontains=query)
                | Q(unidade_vinculada__descricao__icontains=query)
                | Q(telefone__icontains=query)
                | Q(ramal__icontains=query)
                | Q(email_unidade__icontains=query)
            )
        if status == "active":
            queryset = queryset.filter(ativo=True)
        elif status == "inactive":
            queryset = queryset.filter(ativo=False)

        if funcionarios == "com":
            queryset = queryset.filter(funcionarios_count__gt=0)
        elif funcionarios == "sem":
            queryset = queryset.filter(funcionarios_count=0)

        if subunidades == "com":
            queryset = queryset.annotate(subunidades_count=Count("subunidades", distinct=True)).filter(
                subunidades_count__gt=0
            )
        elif subunidades == "sem":
            queryset = queryset.annotate(subunidades_count=Count("subunidades", distinct=True)).filter(
                subunidades_count=0
            )

        return queryset.order_by("descricao")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        unidades_qs = UnidadeAdministrativa.objects.all()
        params = self.request.GET.copy()
        params.pop("page", None)
        query_hash = md5(self.request.META.get("QUERY_STRING", "").encode("utf-8")).hexdigest()
        cache_key = f"unidades:list:ctx:u{self.request.user.pk}:q{query_hash}"
        cached_summary = cache.get(cache_key)
        if cached_summary is None:
            cached_summary = {
                "total_unidades": unidades_qs.count(),
                "active_unidades": unidades_qs.filter(ativo=True).count(),
                "inactive_unidades": unidades_qs.filter(ativo=False).count(),
                "q": self.request.GET.get("q", "").strip(),
                "status": self.request.GET.get("status", "active").strip().lower(),
                "funcionarios": self.request.GET.get("funcionarios", "").strip().lower(),
                "subunidades": self.request.GET.get("subunidades", "").strip().lower(),
                "querystring": params.urlencode(),
            }
            cache.set(cache_key, cached_summary, timeout=UNIDADES_LIST_CACHE_TTL_SECONDS)

        context.update(cached_summary)
        context["filtered_unidades"] = (
            context["paginator"].count if context.get("paginator") else len(context["unidades"])
        )
        for unidade in context["unidades"]:
            unidade.row_modal_payload_url = reverse(
                "unidades:unidade-row-modal-payload",
                kwargs={"pk": unidade.pk},
            )

        unidades_modal_data = []
        for unidade in context["unidades"]:
            funcionarios = []
            for vinculo in unidade.vinculos_funcionarios.all():
                funcionario = vinculo.funcionario
                perfil = funcionario.perfil if hasattr(funcionario, "perfil") else None
                vinculo_cargo = funcionario.vinculo_cargo if hasattr(funcionario, "vinculo_cargo") else None

                nome_completo = funcionario.get_full_name().strip() or funcionario.username
                cargo = format_cargo_display_name(vinculo_cargo.cargo) if vinculo_cargo and getattr(vinculo_cargo, "cargo", None) else "--"
                funcionarios.append(
                    {
                        "foto_url": perfil.foto_perfil.url if perfil and perfil.foto_perfil else "",
                        "matricula": perfil.matricula if perfil and perfil.matricula else "--",
                        "nome": nome_completo,
                        "login": funcionario.username,
                        "cargo": cargo,
                    }
                )
            unidades_modal_data.append(
                {
                    "unidade_id": unidade.pk,
                    "unidade_descricao": unidade.descricao,
                    "unidade_sigla": unidade.sigla,
                    "funcionarios": funcionarios,
                    "total": len(funcionarios),
                }
            )

        context["unidades_modal_data"] = unidades_modal_data
        return context


class UnidadeRowModalPayloadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "unidades.view_unidadeadministrativa"

    def get(self, request, pk: int, *args, **kwargs):
        unidade = UnidadeAdministrativa.objects.filter(pk=pk).first()
        if not unidade:
            return JsonResponse({"detail": "Unidade não encontrada."}, status=404)
        return JsonResponse(
            {
                "payload_b64": _build_unidade_modal_payload(unidade),
                "detail_url": reverse("unidades:unidade-detail", kwargs={"pk": unidade.pk}),
            }
        )


class UnidadeDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "unidades.view_unidadeadministrativa"
    model = UnidadeAdministrativa
    template_name = "unidades/unidade_detail.html"
    context_object_name = "unidade_obj"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["funcionarios_count"] = self.object.funcionarios_qs().count()
        context["active_unidades_count"] = UnidadeAdministrativa.objects.filter(ativo=True).count()
        context["subunidades_count"] = self.object.subunidades.count()
        return context


class UnidadeFormContextMixin:
    object: UnidadeAdministrativa | None
    form_class: type[UnidadeAdministrativaForm]
    request: HttpRequest

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        context["is_create"] = self.object is None
        context["active_unidades_count"] = UnidadeAdministrativa.objects.filter(ativo=True).count()
        return context


class UnidadeCreateView(
    LoginRequiredMixin, PermissionRequiredMixin, UnidadeFormContextMixin, CreateView
):
    permission_required = "unidades.add_unidadeadministrativa"
    model = UnidadeAdministrativa
    form_class = UnidadeAdministrativaForm
    template_name = "unidades/unidade_form.html"

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save(commit=False)
            aplicar_auditoria_e_vigencia(self.object, usuario=self.request.user)
            self.object.save()
        messages.success(self.request, "Unidade administrativa criada com sucesso.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        assert self.object is not None
        return reverse("unidades:unidade-detail", kwargs={"pk": self.object.pk})


class UnidadeUpdateView(
    LoginRequiredMixin, PermissionRequiredMixin, UnidadeFormContextMixin, UpdateView
):
    permission_required = "unidades.change_unidadeadministrativa"
    model = UnidadeAdministrativa
    form_class = UnidadeAdministrativaForm
    template_name = "unidades/unidade_form.html"
    context_object_name = "unidade_obj"

    def form_valid(self, form):
        with transaction.atomic():
            previous_unidade = UnidadeAdministrativa.objects.get(pk=self.get_object().pk)
            self.object = form.save(commit=False)
            aplicar_auditoria_e_vigencia(
                self.object,
                usuario=self.request.user,
                previous_entidade=previous_unidade,
            )
            self.object.save()
        messages.success(self.request, "Unidade administrativa atualizada com sucesso.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        assert self.object is not None
        return reverse("unidades:unidade-detail", kwargs={"pk": self.object.pk})


class UnidadeStatusToggleView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "unidades.change_unidadeadministrativa"

    def post(self, request, pk: int, *args, **kwargs):
        unidade = get_object_or_404(UnidadeAdministrativa, pk=pk)
        previous_unidade = UnidadeAdministrativa.objects.get(pk=pk)

        unidade.ativo = not unidade.ativo
        aplicar_auditoria_e_vigencia(
            unidade,
            usuario=request.user,
            previous_entidade=previous_unidade,
        )
        unidade.save()

        if unidade.ativo:
            messages.success(request, "Unidade administrativa ativada com sucesso.")
        else:
            messages.success(request, "Unidade administrativa inativada com sucesso.")

        next_url = request.POST.get("next", "").strip()
        if next_url:
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(reverse("unidades:unidade-detail", kwargs={"pk": unidade.pk}))

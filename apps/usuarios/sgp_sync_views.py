from __future__ import annotations

import csv

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, TemplateView

from apps.core.services.system_parameters import get_listagens_linhas_por_pagina

from .sgp_sync_forms import UsuariosSGPSyncUploadForm
from .sgp_sync_models import UsuarioSGPSyncExecucao, UsuarioSGPSyncMudanca
from .sgp_sync_services import (
    UsuariosSGPSyncBusyError,
    get_usuarios_sgp_sync_dashboard_context,
    sincronizar_usuarios_sgp_arquivo_async,
    sincronizar_usuarios_sgp_portal_async,
)


class UsuariosSGPSyncDashboardView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "auth.view_user"
    template_name = "usuarios/sgp_sync_dashboard.html"
    mudancas_por_pagina = 5
    recent_execucoes_page_param = "execucoes_page"
    mudancas_page_param = "mudancas_page"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(get_usuarios_sgp_sync_dashboard_context())

        recent_execucoes_queryset = UsuarioSGPSyncExecucao.objects.select_related("solicitado_por").order_by(
            "-criado_em",
            "-id",
        )
        recent_execucoes_por_pagina = get_listagens_linhas_por_pagina()
        recent_execucoes_paginator = Paginator(recent_execucoes_queryset, recent_execucoes_por_pagina)
        recent_execucoes_page_obj = recent_execucoes_paginator.get_page(
            self.request.GET.get(self.recent_execucoes_page_param)
        )
        recent_execucoes_params = self.request.GET.copy()
        recent_execucoes_params.pop(self.recent_execucoes_page_param, None)

        mudancas_queryset = (
            UsuarioSGPSyncMudanca.objects.select_related("execucao", "user")
            .exclude(tipo=UsuarioSGPSyncMudanca.TipoChoices.ERRO)
            .order_by("-execucao__criado_em", "-id")
        )
        mudancas_paginator = Paginator(mudancas_queryset, self.mudancas_por_pagina)
        mudancas_page_obj = mudancas_paginator.get_page(self.request.GET.get(self.mudancas_page_param))
        mudancas_params = self.request.GET.copy()
        mudancas_params.pop(self.mudancas_page_param, None)

        context["recent_execucoes"] = list(recent_execucoes_page_obj.object_list)
        context["recent_execucoes_count"] = min(recent_execucoes_paginator.count, recent_execucoes_por_pagina)
        context["recent_execucoes_page_obj"] = recent_execucoes_page_obj
        context["recent_execucoes_paginator"] = recent_execucoes_paginator
        context["recent_execucoes_is_paginated"] = recent_execucoes_page_obj.has_other_pages()
        context["recent_execucoes_querystring"] = recent_execucoes_params.urlencode()
        context["recent_execucoes_page_param"] = self.recent_execucoes_page_param
        context["latest_mudancas"] = list(mudancas_page_obj.object_list)
        context["latest_mudancas_page_obj"] = mudancas_page_obj
        context["latest_mudancas_paginator"] = mudancas_paginator
        context["latest_mudancas_is_paginated"] = mudancas_page_obj.has_other_pages()
        context["latest_mudancas_querystring"] = mudancas_params.urlencode()
        context["latest_mudancas_page_param"] = self.mudancas_page_param

        context["upload_form"] = kwargs.get("upload_form") or UsuariosSGPSyncUploadForm()
        context["can_run_sync"] = self.request.user.has_perm("auth.change_user")
        context["puma_enabled"] = bool(getattr(settings, "USUARIOS_PUMA_AUTOMATION_ENABLED", False))
        return context


class UsuariosSGPSyncTriggerView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.change_user"
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        try:
            execucao = sincronizar_usuarios_sgp_portal_async(
                solicitado_por=request.user,
                visual_mode=True,
            )
        except UsuariosSGPSyncBusyError as exc:
            messages.warning(request, str(exc))
            return redirect("usuarios:sgp-sync-dashboard")
        except Exception as exc:
            messages.error(request, f"Falha ao iniciar a sincronização SGP: {exc}")
            return redirect("usuarios:sgp-sync-dashboard")

        messages.success(
            request,
            (
                f"Sincronização SGP iniciada com sucesso. A execução #{execucao.pk} já pode ser acompanhada "
                "na tela de detalhes."
            ),
        )
        return redirect("usuarios:sgp-sync-detail", pk=execucao.pk)


class UsuariosSGPSyncUploadView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.change_user"
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        form = UsuariosSGPSyncUploadForm(request.POST, request.FILES)
        if not form.is_valid():
            dashboard = UsuariosSGPSyncDashboardView()
            dashboard.setup(request)
            context = dashboard.get_context_data(upload_form=form)
            return dashboard.render_to_response(context, status=400)

        arquivo = form.cleaned_data["arquivo"]
        try:
            execucao = sincronizar_usuarios_sgp_arquivo_async(
                solicitado_por=request.user,
                referencia_data=form.cleaned_data["referencia_data"],
                arquivo_nome=getattr(arquivo, "name", "") or "relatorio_projeto_puma.xlsx",
                arquivo_conteudo=arquivo.read(),
            )
        except UsuariosSGPSyncBusyError as exc:
            messages.warning(request, str(exc))
            return redirect("usuarios:sgp-sync-dashboard")
        except Exception as exc:
            messages.error(request, f"Falha ao processar o arquivo manual da SGP: {exc}")
            return redirect("usuarios:sgp-sync-dashboard")

        messages.success(
            request,
            f"Arquivo enviado com sucesso. A execução #{execucao.pk} foi iniciada para processamento.",
        )
        return redirect("usuarios:sgp-sync-detail", pk=execucao.pk)


class UsuariosSGPSyncDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = "auth.view_user"
    model = UsuarioSGPSyncExecucao
    template_name = "usuarios/sgp_sync_execucao_detail.html"
    context_object_name = "execucao"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        mudancas = list(
            self.object.mudancas.select_related("user").order_by("tipo", "linha_origem", "id")
        )
        context.update(
            {
                "incluidos": [item for item in mudancas if item.tipo == UsuarioSGPSyncMudanca.TipoChoices.INCLUSAO],
                "atualizados": [
                    item for item in mudancas if item.tipo == UsuarioSGPSyncMudanca.TipoChoices.ATUALIZACAO
                ],
                "encerrados": [
                    item for item in mudancas if item.tipo == UsuarioSGPSyncMudanca.TipoChoices.ENCERRAMENTO
                ],
                "erros": [item for item in mudancas if item.tipo == UsuarioSGPSyncMudanca.TipoChoices.ERRO],
                "is_processing": self.object.status
                in {
                    UsuarioSGPSyncExecucao.StatusChoices.ENFILEIRADO,
                    UsuarioSGPSyncExecucao.StatusChoices.PROCESSANDO,
                },
                "recent_execucoes": UsuarioSGPSyncExecucao.objects.select_related("solicitado_por").order_by(
                    "-criado_em",
                    "-id",
                )[:8],
                "log_linhas": list(self.object.log_linhas or []),
            }
        )
        return context


class UsuariosSGPSyncExportCsvView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "auth.view_user"
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        execucao = UsuarioSGPSyncExecucao.objects.get(pk=kwargs["pk"])
        timestamp = timezone.localtime().strftime("%Y%m%d_%H%M%S")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="usuarios_sgp_execucao_{execucao.pk}_{timestamp}.csv"'
        )
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            [
                "Execucao",
                "Origem",
                "Status execucao",
                "Tipo mudanca",
                "Linha origem",
                "Login AD",
                "Matricula",
                "Nome completo",
                "Cargo",
                "Unidade",
                "Campos alterados",
                "Detalhe",
            ]
        )
        for item in execucao.mudancas.order_by("tipo", "linha_origem", "id"):
            writer.writerow(
                [
                    execucao.pk,
                    execucao.get_origem_display(),
                    execucao.get_status_display(),
                    item.get_tipo_display(),
                    item.linha_origem,
                    item.login_ad,
                    item.matricula,
                    item.nome_completo,
                    item.cargo_nome,
                    item.unidade_nome,
                    ", ".join(item.changed_fields or []),
                    item.detalhe,
                ]
            )
        return response

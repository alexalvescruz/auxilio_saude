from django.contrib import admin

from .models import ParametroSistema

admin.site.site_header = "AuxilioSaude - Administração"
admin.site.site_title = "AuxilioSaude Admin"
admin.site.index_title = "Painel Administrativo Institucional"


@admin.register(ParametroSistema)
class ParametroSistemaAdmin(admin.ModelAdmin):
    list_display = (
        "timeout_inatividade_minutos",
        "listagens_linhas_por_pagina",
        "mensagens_auto_fechamento_segundos",
        "usuarios_historico_alteracoes_senha_limite",
        "usuarios_sgp_sync_horario_execucao_diaria",
        "atualizado_em",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

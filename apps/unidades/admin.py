from django.contrib import admin

from .models import UnidadeAdministrativa, UnidadeFuncionario


class UnidadeFuncionarioInline(admin.TabularInline):
    model = UnidadeFuncionario
    extra = 0
    autocomplete_fields = ("funcionario",)


@admin.register(UnidadeAdministrativa)
class UnidadeAdministrativaAdmin(admin.ModelAdmin):
    list_display = (
        "descricao",
        "sigla",
        "grupo",
        "unidade_vinculada",
        "lotacao_data_inicial",
        "lotacao_data_final",
        "telefone",
        "ramal",
        "email_unidade",
        "codigo_integracao",
        "ativo",
        "vigencia_inicio",
        "vigencia_fim",
        "criado_por",
        "alterado_por",
    )
    list_filter = ("ativo", "grupo")
    search_fields = (
        "descricao",
        "sigla",
        "grupo",
        "codigo_integracao",
        "unidade_vinculada__descricao",
        "telefone",
        "ramal",
        "email_unidade",
    )
    readonly_fields = (
        "vigencia_inicio",
        "vigencia_fim",
        "criado_por",
        "criado_em",
        "alterado_por",
        "alterado_em",
        "encerrado_por",
        "encerrado_em",
    )
    inlines = (UnidadeFuncionarioInline,)


@admin.register(UnidadeFuncionario)
class UnidadeFuncionarioAdmin(admin.ModelAdmin):
    list_display = ("funcionario", "unidade", "criado_em")
    search_fields = (
        "funcionario__username",
        "funcionario__first_name",
        "funcionario__last_name",
        "unidade__descricao",
    )
    autocomplete_fields = ("funcionario", "unidade")

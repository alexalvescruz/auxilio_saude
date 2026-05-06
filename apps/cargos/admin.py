from django.contrib import admin

from .models import Cargo, CargoFuncionario


class CargoFuncionarioInline(admin.TabularInline):
    model = CargoFuncionario
    extra = 0
    autocomplete_fields = ("funcionario",)


@admin.register(Cargo)
class CargoAdmin(admin.ModelAdmin):
    list_display = (
        "descricao",
        "codigo_integracao",
        "is_comissionado",
        "is_comando",
        "cargo_pai",
        "ativo",
        "vigencia_inicio",
        "vigencia_fim",
        "criado_por",
        "alterado_por",
    )
    list_filter = ("is_comissionado", "is_comando", "ativo")
    search_fields = ("descricao", "codigo_integracao")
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
    inlines = (CargoFuncionarioInline,)


@admin.register(CargoFuncionario)
class CargoFuncionarioAdmin(admin.ModelAdmin):
    list_display = ("funcionario", "cargo", "criado_em")
    search_fields = ("funcionario__username", "funcionario__first_name", "funcionario__last_name", "cargo__descricao")
    autocomplete_fields = ("funcionario", "cargo")

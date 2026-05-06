from django.contrib import admin

from .models import UsuarioPerfil


@admin.register(UsuarioPerfil)
class UsuarioPerfilAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "matricula",
        "login_ad",
        "email_pessoal",
        "data_ingresso_tjsp",
        "data_desligamento_tjsp",
        "atualizado_em",
    )
    search_fields = ("user__username", "user__first_name", "user__last_name", "matricula", "login_ad")
    list_filter = ("data_ingresso_tjsp", "data_desligamento_tjsp")
    autocomplete_fields = ("user",)


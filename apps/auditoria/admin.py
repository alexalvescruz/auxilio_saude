from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "actor_login",
        "modulo",
        "acao",
        "status",
        "entidade_tipo",
        "entidade_id",
    )
    list_filter = ("status", "acao", "modulo", "created_at")
    search_fields = (
        "actor_login",
        "actor_nome",
        "entidade_tipo",
        "entidade_id",
        "entidade_label",
        "path",
        "request_id",
    )
    readonly_fields = [field.name for field in AuditEvent._meta.fields]
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

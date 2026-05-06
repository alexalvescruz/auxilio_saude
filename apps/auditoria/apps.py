from django.apps import AppConfig


class AuditoriaConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.auditoria"
    label = "auditoria"
    verbose_name = "Auditoria Corporativa"

    def ready(self):
        from . import signals  # noqa: F401

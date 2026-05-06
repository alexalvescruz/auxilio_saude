from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    class AcaoChoices(models.TextChoices):
        CREATE = "create", "Criação"
        UPDATE = "update", "Atualização"
        ACTIVATE = "activate", "Ativação"
        DEACTIVATE = "deactivate", "Inativação"
        LOGIN = "login", "Login"
        LOGOUT = "logout", "Logout"
        LOGIN_FAILED = "login_failed", "Falha de login"
        GROUP_LINK_CHANGE = "group_link_change", "Vínculo de grupos"
        PERMISSION_CHANGE = "permission_change", "Alteração de permissões"

    class StatusChoices(models.TextChoices):
        SUCCESS = "success", "Sucesso"
        DENIED = "denied", "Negado"
        ERROR = "error", "Erro"

    created_at = models.DateTimeField("Data do evento", auto_now_add=True, db_index=True)
    request_id = models.CharField("Request ID", max_length=64, blank=True, db_index=True)

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
        verbose_name="Usuário executor",
    )
    actor_login = models.CharField("Login do executor", max_length=150, blank=True, db_index=True)
    actor_nome = models.CharField("Nome do executor", max_length=255, blank=True)

    modulo = models.CharField("Módulo", max_length=80, db_index=True)
    tela = models.CharField("Tela", max_length=120, blank=True, db_index=True)
    acao = models.CharField("Ação", max_length=40, choices=AcaoChoices.choices, db_index=True)
    status = models.CharField(
        "Status",
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.SUCCESS,
        db_index=True,
    )

    entidade_tipo = models.CharField("Tipo da entidade", max_length=120, blank=True, db_index=True)
    entidade_id = models.CharField("ID da entidade", max_length=64, blank=True, db_index=True)
    entidade_label = models.CharField("Descrição da entidade", max_length=255, blank=True)

    changed_fields = models.JSONField("Campos alterados", default=list, blank=True)
    before_data = models.JSONField("Dados anteriores", default=dict, blank=True)
    after_data = models.JSONField("Dados novos", default=dict, blank=True)
    observacao = models.TextField("Observação", blank=True)

    method = models.CharField("Método HTTP", max_length=10, blank=True)
    path = models.CharField("Caminho", max_length=255, blank=True)
    query_string = models.CharField("Query string", max_length=255, blank=True)
    ip_address = models.GenericIPAddressField("IP", null=True, blank=True)
    user_agent = models.CharField("User agent", max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Evento de auditoria"
        verbose_name_plural = "Eventos de auditoria"
        indexes = [
            models.Index(fields=["-created_at"], name="aud_event_created_idx"),
            models.Index(fields=["modulo", "acao"], name="aud_event_mod_act_idx"),
            models.Index(fields=["entidade_tipo", "entidade_id"], name="aud_event_entity_idx"),
            models.Index(fields=["actor_login", "-created_at"], name="aud_event_actor_idx"),
        ]

    def __str__(self) -> str:
        when = self.created_at.strftime("%d/%m/%Y %H:%M:%S")
        actor = self.actor_login or "sistema"
        return f"[{when}] {actor} - {self.modulo}:{self.acao}"

    @property
    def actor_display(self) -> str:
        if self.actor_nome and self.actor_login:
            return f"{self.actor_nome} ({self.actor_login})"
        if self.actor_nome:
            return self.actor_nome
        if self.actor_login:
            return self.actor_login
        return "Sistema"

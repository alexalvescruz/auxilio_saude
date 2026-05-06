from django.conf import settings
from django.db import models


class UsuarioPerfil(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="perfil",
        verbose_name="Usuario",
    )
    foto_perfil = models.ImageField(
        "Foto de perfil",
        upload_to="usuarios/fotos/",
        null=True,
        blank=True,
    )
    matricula = models.CharField(
        "Matricula",
        max_length=40,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
    )
    login_ad = models.CharField(
        "Login do AD",
        max_length=150,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
    )
    email_pessoal = models.EmailField("E-mail pessoal", blank=True)
    data_nascimento = models.DateField("Data de nascimento", null=True, blank=True)
    data_ingresso_tjsp = models.DateField("Data de ingresso no TJSP", null=True, blank=True)
    data_desligamento_tjsp = models.DateField(
        "Data de desligamento do TJSP",
        null=True,
        blank=True,
    )
    endereco = models.CharField("Endereco", max_length=255, blank=True)
    telefone = models.CharField("Telefone", max_length=20, blank=True)
    deve_trocar_senha = models.BooleanField(
        "Deve trocar senha no primeiro acesso",
        default=False,
    )
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        ordering = ["user__username"]
        verbose_name = "Perfil de usuario"
        verbose_name_plural = "Perfis de usuarios"

    def __str__(self) -> str:
        return f"Perfil de {self.user.username}"

    def save(self, *args, **kwargs):
        if self.login_ad:
            self.login_ad = self.login_ad.strip().lower()
        super().save(*args, **kwargs)
        if self.data_desligamento_tjsp and self.user.is_active:
            self.user.is_active = False
            self.user.save(update_fields=["is_active"])


from .sgp_sync_models import (  # noqa: E402,F401
    UsuarioSGPSyncExecucao,
    UsuarioSGPSyncLinha,
    UsuarioSGPSyncMudanca,
    UsuarioSGPSyncSnapshot,
)


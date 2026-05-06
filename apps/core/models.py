from django.core.cache import cache
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

CACHE_KEY_TIMEOUT_INATIVIDADE = "core:parametros:timeout_inatividade_minutos"
CACHE_KEY_LISTAGENS_LINHAS_POR_PAGINA = "core:parametros:listagens_linhas_por_pagina"
CACHE_KEY_MENSAGENS_AUTO_FECHAMENTO_SEGUNDOS = "core:parametros:mensagens_auto_fechamento_segundos"
CACHE_KEY_USUARIOS_HISTORICO_SENHA_LIMITE = "core:parametros:usuarios_historico_alteracoes_senha_limite"
CACHE_KEY_USUARIOS_SGP_SYNC_HORARIO_EXECUCAO_DIARIA = "core:parametros:usuarios_sgp_sync_horario_execucao_diaria"


class ParametroSistema(models.Model):
    timeout_inatividade_minutos = models.PositiveSmallIntegerField(
        "Expiração do login por inatividade (minutos)",
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(480)],
        help_text="Define em quantos minutos sem interação o login expira automaticamente.",
    )
    listagens_linhas_por_pagina = models.PositiveSmallIntegerField(
        "Quantidade de linhas por página nas listagens",
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Controla quantas linhas são exibidas por página nas telas de listagem do sistema.",
    )
    mensagens_auto_fechamento_segundos = models.PositiveSmallIntegerField(
        "Tempo de auto-fechamento das mensagens (segundos)",
        default=15,
        validators=[MinValueValidator(1), MaxValueValidator(300)],
        help_text=(
            "Define em quantos segundos as mensagens do sistema são fechadas automaticamente na tela."
        ),
    )
    usuarios_historico_alteracoes_senha_limite = models.PositiveSmallIntegerField(
        "Quantidade de itens no histórico de alterações de senha",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(50)],
        help_text="Controla quantos registros são exibidos por página no card Histórico de alterações de senha.",
    )
    usuarios_sgp_sync_horario_execucao_diaria = models.TimeField(
        "Horário diário de execução da sincronização SGP",
        default="10:00",
        help_text=(
            "Define o horário local em que o comando agendado passa a ficar elegível "
            "para executar a sincronização automática dos usuários SGP."
        ),
    )
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Parâmetro do sistema"
        verbose_name_plural = "Parâmetros do sistema"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete(CACHE_KEY_TIMEOUT_INATIVIDADE)
        cache.delete(CACHE_KEY_LISTAGENS_LINHAS_POR_PAGINA)
        cache.delete(CACHE_KEY_MENSAGENS_AUTO_FECHAMENTO_SEGUNDOS)
        cache.delete(CACHE_KEY_USUARIOS_HISTORICO_SENHA_LIMITE)
        cache.delete(CACHE_KEY_USUARIOS_SGP_SYNC_HORARIO_EXECUCAO_DIARIA)

    @classmethod
    def get_solo(cls) -> "ParametroSistema":
        parametro, _ = cls.objects.get_or_create(pk=1)
        return parametro

    def __str__(self) -> str:
        return "Parâmetros do sistema"

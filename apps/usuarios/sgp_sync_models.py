from __future__ import annotations

from django.conf import settings
from django.db import models


class UsuarioSGPSyncExecucao(models.Model):
    class OrigemChoices(models.TextChoices):
        PORTAL = "portal", "Portal Puma"
        AGENDADA = "agendada", "Agendada"
        ARQUIVO = "arquivo", "Arquivo manual"

    class StatusChoices(models.TextChoices):
        ENFILEIRADO = "enfileirado", "Enfileirado"
        PROCESSANDO = "processando", "Processando"
        SUCESSO = "sucesso", "Sucesso"
        ERRO = "erro", "Erro"

    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios_sgp_execucoes_solicitadas",
        verbose_name="Solicitado por",
    )
    origem = models.CharField(
        "Origem",
        max_length=20,
        choices=OrigemChoices.choices,
        default=OrigemChoices.PORTAL,
    )
    status = models.CharField(
        "Status",
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.ENFILEIRADO,
    )
    referencia_data = models.DateField("Data de referência")
    total_linhas_arquivo = models.PositiveIntegerField("Total de linhas do arquivo", default=0)
    total_linhas_sgp = models.PositiveIntegerField("Total de linhas filtradas SGP", default=0)
    usuarios_incluidos = models.PositiveIntegerField("Usuários incluídos", default=0)
    usuarios_atualizados = models.PositiveIntegerField("Usuários atualizados", default=0)
    usuarios_encerrados = models.PositiveIntegerField("Usuários encerrados", default=0)
    usuarios_inalterados = models.PositiveIntegerField("Usuários inalterados", default=0)
    erros_encontrados = models.PositiveIntegerField("Erros encontrados", default=0)
    mensagem = models.TextField("Mensagem", blank=True, default="")
    log_linhas = models.JSONField("Log", default=list, blank=True)
    metadados = models.JSONField("Metadados", default=dict, blank=True)
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    iniciado_em = models.DateTimeField("Iniciado em", null=True, blank=True)
    finalizado_em = models.DateTimeField("Finalizado em", null=True, blank=True)
    alterado_em = models.DateTimeField("Alterado em", auto_now=True)

    class Meta:
        ordering = ("-criado_em", "-id")
        verbose_name = "Execução de sincronização de usuários SGP"
        verbose_name_plural = "Execuções de sincronização de usuários SGP"
        indexes = [
            models.Index(fields=["status", "criado_em"], name="usrsgp_exec_status_idx"),
            models.Index(fields=["referencia_data", "origem"], name="usrsgp_exec_ref_idx"),
        ]

    def __str__(self) -> str:
        return f"Sincronização SGP {self.referencia_data:%d/%m/%Y} ({self.get_status_display()})"

    @property
    def solicitado_por_display(self) -> str:
        if not self.solicitado_por_id or self.solicitado_por is None:
            return "Sistema"
        full_name = (self.solicitado_por.get_full_name() or "").strip()
        return full_name or self.solicitado_por.username or "Sistema"


class UsuarioSGPSyncSnapshot(models.Model):
    execucao = models.OneToOneField(
        UsuarioSGPSyncExecucao,
        on_delete=models.CASCADE,
        related_name="snapshot",
        verbose_name="Execução",
    )
    snapshot_anterior = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="snapshots_posteriores",
        verbose_name="Snapshot anterior",
    )
    referencia_data = models.DateField("Data de referência")
    arquivo_nome = models.CharField("Nome do arquivo", max_length=255, blank=True, default="")
    arquivo_sha256 = models.CharField("Hash SHA-256 do arquivo", max_length=64, blank=True, default="")
    planilhas_processadas = models.JSONField("Planilhas processadas", default=list, blank=True)
    total_linhas_arquivo = models.PositiveIntegerField("Total de linhas do arquivo", default=0)
    total_linhas_sgp = models.PositiveIntegerField("Total de linhas filtradas SGP", default=0)
    unidade_prefixo = models.CharField("Prefixo de unidade filtrado", max_length=30, default="SGP")
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        ordering = ("-referencia_data", "-id")
        verbose_name = "Snapshot de usuários SGP"
        verbose_name_plural = "Snapshots de usuários SGP"
        indexes = [
            models.Index(fields=["referencia_data"], name="usrsgp_snap_ref_idx"),
        ]

    def __str__(self) -> str:
        return f"Snapshot SGP {self.referencia_data:%d/%m/%Y}"


class UsuarioSGPSyncLinha(models.Model):
    snapshot = models.ForeignKey(
        UsuarioSGPSyncSnapshot,
        on_delete=models.CASCADE,
        related_name="linhas",
        verbose_name="Snapshot",
    )
    linha_origem = models.PositiveIntegerField("Linha de origem", default=0)
    chave_origem = models.CharField("Chave de origem", max_length=180, blank=True, default="")
    login_ad = models.CharField("Login AD", max_length=150, blank=True, default="")
    matricula = models.CharField("Matrícula", max_length=40, blank=True, default="")
    nome_completo = models.CharField("Nome completo", max_length=255, blank=True, default="")
    email_corporativo = models.EmailField("E-mail corporativo", blank=True, default="")
    cargo_nome = models.CharField("Cargo", max_length=255, blank=True, default="")
    unidade_nome = models.CharField("Unidade", max_length=255, blank=True, default="")
    dados_linha = models.JSONField("Dados da linha", default=dict, blank=True)
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        ordering = ("linha_origem", "id")
        verbose_name = "Linha do snapshot de usuários SGP"
        verbose_name_plural = "Linhas do snapshot de usuários SGP"
        indexes = [
            models.Index(fields=["snapshot", "chave_origem"], name="usrsgp_linha_chave_idx"),
            models.Index(fields=["snapshot", "login_ad"], name="usrsgp_linha_login_idx"),
            models.Index(fields=["snapshot", "matricula"], name="usrsgp_linha_matric_idx"),
        ]

    def __str__(self) -> str:
        return self.nome_completo or self.login_ad or self.matricula or f"Linha {self.linha_origem}"


class UsuarioSGPSyncMudanca(models.Model):
    class TipoChoices(models.TextChoices):
        INCLUSAO = "inclusao", "Inclusão"
        ATUALIZACAO = "atualizacao", "Atualização"
        ENCERRAMENTO = "encerramento", "Encerramento"
        ERRO = "erro", "Erro"

    execucao = models.ForeignKey(
        UsuarioSGPSyncExecucao,
        on_delete=models.CASCADE,
        related_name="mudancas",
        verbose_name="Execução",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios_sgp_mudancas",
        verbose_name="Usuário",
    )
    tipo = models.CharField("Tipo", max_length=20, choices=TipoChoices.choices)
    linha_origem = models.PositiveIntegerField("Linha de origem", default=0)
    chave_origem = models.CharField("Chave de origem", max_length=180, blank=True, default="")
    login_ad = models.CharField("Login AD", max_length=150, blank=True, default="")
    matricula = models.CharField("Matrícula", max_length=40, blank=True, default="")
    nome_completo = models.CharField("Nome completo", max_length=255, blank=True, default="")
    cargo_nome = models.CharField("Cargo", max_length=255, blank=True, default="")
    unidade_nome = models.CharField("Unidade", max_length=255, blank=True, default="")
    changed_fields = models.JSONField("Campos alterados", default=list, blank=True)
    before_data = models.JSONField("Dados anteriores", default=dict, blank=True)
    after_data = models.JSONField("Dados atuais", default=dict, blank=True)
    detalhe = models.TextField("Detalhe", blank=True, default="")
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        ordering = ("tipo", "linha_origem", "id")
        verbose_name = "Mudança da sincronização de usuários SGP"
        verbose_name_plural = "Mudanças da sincronização de usuários SGP"
        indexes = [
            models.Index(fields=["execucao", "tipo"], name="usrsgp_mud_exec_tipo_idx"),
            models.Index(fields=["execucao", "chave_origem"], name="usrsgp_mud_exec_chave_idx"),
        ]

    def __str__(self) -> str:
        principal = self.nome_completo or self.login_ad or self.matricula or f"Linha {self.linha_origem}"
        return f"{self.get_tipo_display()} - {principal}"

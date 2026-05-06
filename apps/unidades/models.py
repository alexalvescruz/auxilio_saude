from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models


class UnidadeAdministrativa(models.Model):
    class GrupoChoices(models.TextChoices):
        SGP = "SGP", "SGP"
        SGP_1 = "SGP 1", "SGP 1"
        SGP_2 = "SGP 2", "SGP 2"
        SGP_3 = "SGP 3", "SGP 3"
        SGP_4 = "SGP 4", "SGP 4"
        SGP_5 = "SGP 5", "SGP 5"
        SGP_6 = "SGP 6", "SGP 6"

    descricao = models.CharField("Descricao da unidade administrativa", max_length=220, unique=True)
    sigla = models.CharField(
        "Sigla",
        max_length=30,
        unique=True,
    )
    lotacao_data_inicial = models.DateField("Lotacao data inicial")
    lotacao_data_final = models.DateField("Lotacao data final", null=True, blank=True)
    unidade_vinculada = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="subunidades",
        verbose_name="Unidade vinculada",
    )
    grupo = models.CharField("Grupo", max_length=10, choices=GrupoChoices.choices)
    telefone = models.CharField("Telefone", max_length=20, blank=True, default="")
    ramal = models.CharField("Ramal", max_length=6, blank=True, default="")
    email_unidade = models.EmailField("E-mail da unidade", blank=True, default="")
    codigo_integracao = models.CharField(
        "Codigo de integracao",
        max_length=100,
        null=True,
        blank=True,
        db_index=True,
        help_text="Codigo da unidade no sistema externo de integracao.",
    )
    ativo = models.BooleanField("Ativa", default=True)
    vigencia_inicio = models.DateField("Vigencia inicial", editable=False)
    vigencia_fim = models.DateField("Vigencia final", null=True, blank=True, editable=False)

    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="unidades_criadas",
        editable=False,
    )
    criado_em = models.DateTimeField("Criado em", auto_now_add=True, editable=False)
    alterado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="unidades_alteradas",
        editable=False,
    )
    alterado_em = models.DateTimeField("Alterado em", auto_now=True, editable=False)
    encerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="unidades_encerradas",
        editable=False,
    )
    encerrado_em = models.DateTimeField("Encerrado em", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["descricao"]
        verbose_name = "Unidade administrativa"
        verbose_name_plural = "Unidades administrativas"

    def __str__(self) -> str:
        return self.descricao

    def funcionarios_qs(self):
        user_model = get_user_model()
        return user_model.objects.filter(vinculo_unidade__unidade=self)


class UnidadeFuncionario(models.Model):
    unidade = models.ForeignKey(
        UnidadeAdministrativa,
        on_delete=models.CASCADE,
        related_name="vinculos_funcionarios",
        verbose_name="Unidade administrativa",
    )
    funcionario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vinculo_unidade",
        verbose_name="Funcionario",
    )
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        ordering = ["funcionario__username"]
        verbose_name = "Vinculo unidade-funcionario"
        verbose_name_plural = "Vinculos unidade-funcionario"

    def __str__(self) -> str:
        return f"{self.funcionario} -> {self.unidade}"

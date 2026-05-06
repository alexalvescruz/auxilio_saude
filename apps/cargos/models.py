from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models


class Cargo(models.Model):
    descricao = models.CharField("Descricao do cargo", max_length=180, unique=True)
    codigo_integracao = models.CharField(
        "Codigo de integracao",
        max_length=100,
        null=True,
        blank=True,
        db_index=True,
        help_text="Codigo do cargo no sistema externo de integracao.",
    )
    is_comissionado = models.BooleanField("Cargo em comissao", default=False)
    is_comando = models.BooleanField("Cargo de comando", default=False)
    cargo_pai = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="subcargos",
        verbose_name="Cargo pai",
    )
    ativo = models.BooleanField("Ativo", default=True)
    vigencia_inicio = models.DateField("Vigencia inicial", editable=False)
    vigencia_fim = models.DateField("Vigencia final", null=True, blank=True, editable=False)

    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cargos_criados",
        editable=False,
    )
    criado_em = models.DateTimeField("Criado em", auto_now_add=True, editable=False)
    alterado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cargos_alterados",
        editable=False,
    )
    alterado_em = models.DateTimeField("Alterado em", auto_now=True, editable=False)
    encerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cargos_encerrados",
        editable=False,
    )
    encerrado_em = models.DateTimeField("Encerrado em", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["descricao"]
        verbose_name = "Cargo"
        verbose_name_plural = "Cargos"

    def __str__(self) -> str:
        return self.descricao

    def save(self, *args, **kwargs):
        if self.descricao:
            self.descricao = " ".join(str(self.descricao).split()).upper()
        super().save(*args, **kwargs)

    def funcionarios_qs(self):
        user_model = get_user_model()
        return user_model.objects.filter(vinculo_cargo__cargo=self)

    def profundidade_hierarquia(self) -> int:
        profundidade = 0
        atual = self
        visitados = set()
        while atual and atual.pk and atual.pk not in visitados and atual.cargo_pai_id:
            visitados.add(atual.pk)
            profundidade += 1
            atual = atual.cargo_pai
        return profundidade


class CargoFuncionario(models.Model):
    cargo = models.ForeignKey(
        Cargo,
        on_delete=models.CASCADE,
        related_name="vinculos_funcionarios",
        verbose_name="Cargo",
    )
    funcionario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vinculo_cargo",
        verbose_name="Funcionario",
    )
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)

    class Meta:
        ordering = ["funcionario__username"]
        verbose_name = "Vinculo de cargo"
        verbose_name_plural = "Vinculos de cargos"

    def __str__(self) -> str:
        return f"{self.funcionario} -> {self.cargo}"

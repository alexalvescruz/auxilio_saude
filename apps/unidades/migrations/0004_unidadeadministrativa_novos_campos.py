import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("unidades", "0003_unidadeadministrativa_sigla"),
    ]

    operations = [
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="email_unidade",
            field=models.EmailField(blank=True, default="", verbose_name="E-mail da unidade"),
        ),
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="grupo",
            field=models.CharField(
                choices=[
                    ("SGP", "SGP"),
                    ("SGP 1", "SGP 1"),
                    ("SGP 2", "SGP 2"),
                    ("SGP 3", "SGP 3"),
                    ("SGP 4", "SGP 4"),
                    ("SGP 5", "SGP 5"),
                    ("SGP 6", "SGP 6"),
                ],
                default="SGP",
                max_length=10,
                verbose_name="Grupo",
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="lotacao_data_final",
            field=models.DateField(blank=True, null=True, verbose_name="Lotacao data final"),
        ),
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="lotacao_data_inicial",
            field=models.DateField(default=django.utils.timezone.localdate, verbose_name="Lotacao data inicial"),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="ramal",
            field=models.CharField(blank=True, default="", max_length=6, verbose_name="Ramal"),
        ),
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="telefone",
            field=models.CharField(blank=True, default="", max_length=20, verbose_name="Telefone"),
        ),
        migrations.AddField(
            model_name="unidadeadministrativa",
            name="unidade_vinculada",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="subunidades",
                to="unidades.unidadeadministrativa",
                verbose_name="Unidade vinculada",
            ),
        ),
    ]

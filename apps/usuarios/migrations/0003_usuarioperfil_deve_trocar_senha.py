from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("usuarios", "0002_popula_perfis_existentes"),
    ]

    operations = [
        migrations.AddField(
            model_name="usuarioperfil",
            name="deve_trocar_senha",
            field=models.BooleanField(default=False, verbose_name="Deve trocar senha no primeiro acesso"),
        ),
    ]

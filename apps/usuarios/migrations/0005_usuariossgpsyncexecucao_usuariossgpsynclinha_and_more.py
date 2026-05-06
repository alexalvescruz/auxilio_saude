from __future__ import annotations

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("usuarios", "0004_usuarioperfil_data_desligamento_tjsp"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UsuarioSGPSyncExecucao",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("origem", models.CharField(choices=[("portal", "Portal Puma"), ("arquivo", "Arquivo manual")], default="portal", max_length=20, verbose_name="Origem")),
                ("status", models.CharField(choices=[("enfileirado", "Enfileirado"), ("processando", "Processando"), ("sucesso", "Sucesso"), ("erro", "Erro")], default="enfileirado", max_length=20, verbose_name="Status")),
                ("referencia_data", models.DateField(verbose_name="Data de referência")),
                ("total_linhas_arquivo", models.PositiveIntegerField(default=0, verbose_name="Total de linhas do arquivo")),
                ("total_linhas_sgp", models.PositiveIntegerField(default=0, verbose_name="Total de linhas filtradas SGP")),
                ("usuarios_incluidos", models.PositiveIntegerField(default=0, verbose_name="Usuários incluídos")),
                ("usuarios_atualizados", models.PositiveIntegerField(default=0, verbose_name="Usuários atualizados")),
                ("usuarios_encerrados", models.PositiveIntegerField(default=0, verbose_name="Usuários encerrados")),
                ("usuarios_inalterados", models.PositiveIntegerField(default=0, verbose_name="Usuários inalterados")),
                ("erros_encontrados", models.PositiveIntegerField(default=0, verbose_name="Erros encontrados")),
                ("mensagem", models.TextField(blank=True, default="", verbose_name="Mensagem")),
                ("log_linhas", models.JSONField(blank=True, default=list, verbose_name="Log")),
                ("metadados", models.JSONField(blank=True, default=dict, verbose_name="Metadados")),
                ("criado_em", models.DateTimeField(auto_now_add=True, verbose_name="Criado em")),
                ("iniciado_em", models.DateTimeField(blank=True, null=True, verbose_name="Iniciado em")),
                ("finalizado_em", models.DateTimeField(blank=True, null=True, verbose_name="Finalizado em")),
                ("alterado_em", models.DateTimeField(auto_now=True, verbose_name="Alterado em")),
                (
                    "solicitado_por",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="usuarios_sgp_execucoes_solicitadas",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Solicitado por",
                    ),
                ),
            ],
            options={
                "verbose_name": "Execução de sincronização de usuários SGP",
                "verbose_name_plural": "Execuções de sincronização de usuários SGP",
                "ordering": ("-criado_em", "-id"),
            },
        ),
        migrations.CreateModel(
            name="UsuarioSGPSyncMudanca",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tipo", models.CharField(choices=[("inclusao", "Inclusão"), ("atualizacao", "Atualização"), ("encerramento", "Encerramento"), ("erro", "Erro")], max_length=20, verbose_name="Tipo")),
                ("linha_origem", models.PositiveIntegerField(default=0, verbose_name="Linha de origem")),
                ("chave_origem", models.CharField(blank=True, default="", max_length=180, verbose_name="Chave de origem")),
                ("login_ad", models.CharField(blank=True, default="", max_length=150, verbose_name="Login AD")),
                ("matricula", models.CharField(blank=True, default="", max_length=40, verbose_name="Matrícula")),
                ("nome_completo", models.CharField(blank=True, default="", max_length=255, verbose_name="Nome completo")),
                ("cargo_nome", models.CharField(blank=True, default="", max_length=255, verbose_name="Cargo")),
                ("unidade_nome", models.CharField(blank=True, default="", max_length=255, verbose_name="Unidade")),
                ("changed_fields", models.JSONField(blank=True, default=list, verbose_name="Campos alterados")),
                ("before_data", models.JSONField(blank=True, default=dict, verbose_name="Dados anteriores")),
                ("after_data", models.JSONField(blank=True, default=dict, verbose_name="Dados atuais")),
                ("detalhe", models.TextField(blank=True, default="", verbose_name="Detalhe")),
                ("criado_em", models.DateTimeField(auto_now_add=True, verbose_name="Criado em")),
                (
                    "execucao",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="mudancas",
                        to="usuarios.usuariosgpsyncexecucao",
                        verbose_name="Execução",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="usuarios_sgp_mudancas",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Usuário",
                    ),
                ),
            ],
            options={
                "verbose_name": "Mudança da sincronização de usuários SGP",
                "verbose_name_plural": "Mudanças da sincronização de usuários SGP",
                "ordering": ("tipo", "linha_origem", "id"),
            },
        ),
        migrations.CreateModel(
            name="UsuarioSGPSyncSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("referencia_data", models.DateField(verbose_name="Data de referência")),
                ("arquivo_nome", models.CharField(blank=True, default="", max_length=255, verbose_name="Nome do arquivo")),
                ("arquivo_sha256", models.CharField(blank=True, default="", max_length=64, verbose_name="Hash SHA-256 do arquivo")),
                ("planilhas_processadas", models.JSONField(blank=True, default=list, verbose_name="Planilhas processadas")),
                ("total_linhas_arquivo", models.PositiveIntegerField(default=0, verbose_name="Total de linhas do arquivo")),
                ("total_linhas_sgp", models.PositiveIntegerField(default=0, verbose_name="Total de linhas filtradas SGP")),
                ("unidade_prefixo", models.CharField(default="SGP", max_length=30, verbose_name="Prefixo de unidade filtrado")),
                ("criado_em", models.DateTimeField(auto_now_add=True, verbose_name="Criado em")),
                (
                    "execucao",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="snapshot",
                        to="usuarios.usuariosgpsyncexecucao",
                        verbose_name="Execução",
                    ),
                ),
                (
                    "snapshot_anterior",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="snapshots_posteriores",
                        to="usuarios.usuariosgpsyncsnapshot",
                        verbose_name="Snapshot anterior",
                    ),
                ),
            ],
            options={
                "verbose_name": "Snapshot de usuários SGP",
                "verbose_name_plural": "Snapshots de usuários SGP",
                "ordering": ("-referencia_data", "-id"),
            },
        ),
        migrations.CreateModel(
            name="UsuarioSGPSyncLinha",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("linha_origem", models.PositiveIntegerField(default=0, verbose_name="Linha de origem")),
                ("chave_origem", models.CharField(blank=True, default="", max_length=180, verbose_name="Chave de origem")),
                ("login_ad", models.CharField(blank=True, default="", max_length=150, verbose_name="Login AD")),
                ("matricula", models.CharField(blank=True, default="", max_length=40, verbose_name="Matrícula")),
                ("nome_completo", models.CharField(blank=True, default="", max_length=255, verbose_name="Nome completo")),
                ("email_corporativo", models.EmailField(blank=True, default="", max_length=254, verbose_name="E-mail corporativo")),
                ("cargo_nome", models.CharField(blank=True, default="", max_length=255, verbose_name="Cargo")),
                ("unidade_nome", models.CharField(blank=True, default="", max_length=255, verbose_name="Unidade")),
                ("dados_linha", models.JSONField(blank=True, default=dict, verbose_name="Dados da linha")),
                ("criado_em", models.DateTimeField(auto_now_add=True, verbose_name="Criado em")),
                (
                    "snapshot",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="linhas",
                        to="usuarios.usuariosgpsyncsnapshot",
                        verbose_name="Snapshot",
                    ),
                ),
            ],
            options={
                "verbose_name": "Linha do snapshot de usuários SGP",
                "verbose_name_plural": "Linhas do snapshot de usuários SGP",
                "ordering": ("linha_origem", "id"),
            },
        ),
        migrations.AddIndex(
            model_name="usuariosgpsyncexecucao",
            index=models.Index(fields=["status", "criado_em"], name="usrsgp_exec_status_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsyncexecucao",
            index=models.Index(fields=["referencia_data", "origem"], name="usrsgp_exec_ref_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsyncmudanca",
            index=models.Index(fields=["execucao", "tipo"], name="usrsgp_mud_exec_tipo_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsyncmudanca",
            index=models.Index(fields=["execucao", "chave_origem"], name="usrsgp_mud_exec_chave_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsyncsnapshot",
            index=models.Index(fields=["referencia_data"], name="usrsgp_snap_ref_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsynclinha",
            index=models.Index(fields=["snapshot", "chave_origem"], name="usrsgp_linha_chave_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsynclinha",
            index=models.Index(fields=["snapshot", "login_ad"], name="usrsgp_linha_login_idx"),
        ),
        migrations.AddIndex(
            model_name="usuariosgpsynclinha",
            index=models.Index(fields=["snapshot", "matricula"], name="usrsgp_linha_matric_idx"),
        ),
    ]

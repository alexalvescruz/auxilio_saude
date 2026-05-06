from datetime import date, datetime, time
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from apps.cargos.models import Cargo, CargoFuncionario
from apps.core.models import ParametroSistema
from apps.core.services.system_parameters import get_listagens_linhas_por_pagina
from apps.unidades.models import UnidadeAdministrativa, UnidadeFuncionario

from .models import UsuarioPerfil
from .puma_automation import (
    ProjetoPumaDownloadResult,
    ProjetoPumaPlaywrightService,
    ProjetoPumaUnidadesAdministrativasPlaywrightService,
)
from .sgp_sync_forms import UsuariosSGPSyncUploadForm
from .sgp_sync_models import UsuarioSGPSyncExecucao, UsuarioSGPSyncMudanca
from .sgp_sync_parser import parse_sgp_unidades_administrativas_excel, parse_sgp_usuario_excel
from .sgp_sync_services import (
    run_scheduled_usuarios_sgp_sync,
    sincronizar_usuarios_sgp_arquivo,
    sincronizar_usuarios_sgp_portal,
)


class UsuariosCrudTests(TestCase):
    def setUp(self):
        self.password = "senha-forte-123"
        self.foto_perfil = SimpleUploadedFile(
            "foto_perfil.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )
        user_model = get_user_model()
        self.admin_user = user_model.objects.create_superuser(
            username="admin_usuarios",
            password=self.password,
            email="admin.usuarios@example.com",
        )
        self.common_user = user_model.objects.create_user(
            username="usuario_comum",
            password=self.password,
            email="comum@example.com",
        )
        self.cargo = Cargo.objects.create(
            descricao="Analista de Cadastro",
            ativo=True,
            is_comissionado=False,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio="2026-01-01",
        )
        self.unidade = UnidadeAdministrativa.objects.create(
            descricao="Diretoria de Usuarios",
            sigla="DUSU",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_1,
            lotacao_data_inicial="2026-01-01",
            unidade_vinculada=None,
            ativo=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio="2026-01-01",
        )

    def test_admin_create_usuario_with_profile_and_vinculos(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        response = self.client.post(
            reverse("usuarios:usuario-create"),
            data={
                "first_name": "Novo",
                "last_name": "Usuario",
                "email_corporativo": "novo.usuario@tjsp.jus.br",
                "matricula": "MAT-1001",
                "login_ad": "ad.novo.usuario",
                "email_pessoal": "novo.pessoal@example.com",
                "data_nascimento": "1990-05-10",
                "data_ingresso_tjsp": "2020-01-15",
                "endereco": "Rua Exemplo, 100",
                "telefone": "(11) 99973-5560",
                "cargo": self.cargo.pk,
                "unidade": self.unidade.pk,
                "foto_perfil": self.foto_perfil,
            },
        )
        self.assertEqual(response.status_code, 302)

        user_model = get_user_model()
        created_user = user_model.objects.get(username="ad.novo.usuario")
        perfil = UsuarioPerfil.objects.get(user=created_user)
        self.assertTrue(created_user.check_password("ad.novo.usuario"))
        self.assertEqual(created_user.email, "novo.usuario@tjsp.jus.br")
        self.assertEqual(perfil.matricula, "MAT-1001")
        self.assertEqual(perfil.login_ad, "ad.novo.usuario")
        self.assertEqual(perfil.telefone, "(11) 99973-5560")
        self.assertIsNone(perfil.data_desligamento_tjsp)
        self.assertTrue(perfil.deve_trocar_senha)
        self.assertEqual(CargoFuncionario.objects.get(funcionario=created_user).cargo, self.cargo)
        self.assertEqual(UnidadeFuncionario.objects.get(funcionario=created_user).unidade, self.unidade)

        edit_response = self.client.get(
            reverse("usuarios:usuario-update", kwargs={"pk": created_user.pk})
        )
        self.assertEqual(edit_response.status_code, 200)
        self.assertContains(edit_response, 'value="10/05/1990"')
        self.assertContains(edit_response, 'value="15/01/2020"')

    def test_admin_create_usuario_asynchronously_with_full_form(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        foto_async = SimpleUploadedFile(
            "foto_create_async.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )

        response = self.client.post(
            reverse("usuarios:usuario-create"),
            data={
                "first_name": "Async",
                "last_name": "Create",
                "email_corporativo": "async.create@tjsp.jus.br",
                "matricula": "MAT-ASYNC-1",
                "login_ad": "ad.async.create",
                "email_pessoal": "async.create.pessoal@example.com",
                "data_nascimento": "1991-03-20",
                "data_ingresso_tjsp": "2021-04-10",
                "endereco": "Rua Async, 100",
                "telefone": "(11) 99973-5560",
                "cargo": self.cargo.pk,
                "unidade": self.unidade.pk,
                "foto_perfil": foto_async,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload.get("ok"))
        self.assertIn("redirect_url", payload)

        user_model = get_user_model()
        created_user = user_model.objects.get(username="ad.async.create")
        self.assertEqual(created_user.first_name, "Async")
        self.assertEqual(created_user.last_name, "Create")
        self.assertEqual(created_user.email, "async.create@tjsp.jus.br")

        perfil = UsuarioPerfil.objects.get(user=created_user)
        self.assertEqual(perfil.matricula, "MAT-ASYNC-1")
        self.assertTrue(perfil.foto_perfil.name.endswith(".gif"))

    def test_data_desligamento_inativa_usuario(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        user_model = get_user_model()
        usuario = user_model.objects.create_user(
            username="usuario.desligamento",
            password=self.password,
            email="usuario.desligamento@tjsp.jus.br",
            first_name="Usuario",
            last_name="Desligamento",
            is_active=True,
        )
        perfil = UsuarioPerfil.objects.get(user=usuario)
        perfil.foto_perfil = SimpleUploadedFile(
            "foto_desligamento.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )
        perfil.matricula = "MAT-DESLIG-1"
        perfil.login_ad = "ad.usuario.desligamento"
        perfil.data_nascimento = "1991-02-15"
        perfil.data_ingresso_tjsp = "2021-03-01"
        perfil.endereco = "Rua Teste, 10"
        perfil.save()
        CargoFuncionario.objects.update_or_create(funcionario=usuario, defaults={"cargo": self.cargo})
        UnidadeFuncionario.objects.update_or_create(funcionario=usuario, defaults={"unidade": self.unidade})

        response = self.client.post(
            reverse("usuarios:usuario-update", kwargs={"pk": usuario.pk}),
            data={
                "first_name": "Usuario",
                "last_name": "Desligamento",
                "email_corporativo": "usuario.desligamento@tjsp.jus.br",
                "matricula": "MAT-DESLIG-1",
                "login_ad": "ad.usuario.desligamento",
                "email_pessoal": "desligamento.pessoal@example.com",
                "data_nascimento": "1991-02-15",
                "data_ingresso_tjsp": "2021-03-01",
                "data_desligamento_tjsp": "2026-03-01",
                "endereco": "Rua Teste, 10",
                "telefone": "(11) 2711-1835",
                "cargo": self.cargo.pk,
                "unidade": self.unidade.pk,
            },
        )
        self.assertEqual(response.status_code, 302)

        usuario.refresh_from_db()
        perfil.refresh_from_db()
        self.assertFalse(usuario.is_active)
        self.assertEqual(str(perfil.data_desligamento_tjsp), "2026-03-01")

    def test_user_without_permission_cannot_access_admin_list(self):
        self.client.login(username=self.common_user.username, password=self.password)
        response = self.client.get(reverse("usuarios:usuario-list"))
        self.assertEqual(response.status_code, 403)

    def test_admin_can_access_usuario_dashboard(self):
        self.client.login(username=self.admin_user.username, password=self.password)
        response = self.client.get(reverse("usuarios:usuario-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Painel de Usuários")

    def test_user_without_permission_cannot_access_usuario_dashboard(self):
        self.client.login(username=self.common_user.username, password=self.password)
        response = self.client.get(reverse("usuarios:usuario-dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_admin_can_toggle_usuario_status(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        user_model = get_user_model()
        alvo = user_model.objects.create_user(
            username="usuario.toggle.status",
            password=self.password,
            email="usuario.toggle@tjsp.jus.br",
            is_active=True,
        )

        response_inativar = self.client.post(
            reverse("usuarios:usuario-toggle-status", kwargs={"pk": alvo.pk}),
            data={"next": reverse("usuarios:usuario-list")},
        )
        self.assertEqual(response_inativar.status_code, 302)

        alvo.refresh_from_db()
        self.assertFalse(alvo.is_active)

        response_ativar = self.client.post(
            reverse("usuarios:usuario-toggle-status", kwargs={"pk": alvo.pk}),
            data={"next": reverse("usuarios:usuario-list")},
        )
        self.assertEqual(response_ativar.status_code, 302)

        alvo.refresh_from_db()
        self.assertTrue(alvo.is_active)

    def test_admin_cannot_inactivate_self(self):
        self.client.login(username=self.admin_user.username, password=self.password)
        response = self.client.post(
            reverse("usuarios:usuario-toggle-status", kwargs={"pk": self.admin_user.pk}),
            data={"next": reverse("usuarios:usuario-list")},
        )
        self.assertEqual(response.status_code, 302)
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

    def test_toggle_status_requires_change_permission(self):
        self.client.login(username=self.common_user.username, password=self.password)
        response = self.client.post(
            reverse("usuarios:usuario-toggle-status", kwargs={"pk": self.admin_user.pk}),
            data={"next": reverse("usuarios:usuario-list")},
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_update_only_user_profile_photo_asynchronously(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        user_model = get_user_model()
        usuario = user_model.objects.create_user(
            username="usuario.foto.admin",
            password=self.password,
            email="usuario.foto.admin@tjsp.jus.br",
            first_name="Usuario",
            last_name="Foto",
            is_active=True,
        )
        perfil = UsuarioPerfil.objects.get(user=usuario)
        perfil.matricula = "MAT-FOTO-ADMIN"
        perfil.login_ad = "ad.usuario.foto.admin"
        perfil.data_nascimento = "1991-02-15"
        perfil.data_ingresso_tjsp = "2021-03-01"
        perfil.endereco = "Rua Teste, 10"
        perfil.telefone = "(11) 2711-1835"
        perfil.save()
        CargoFuncionario.objects.update_or_create(funcionario=usuario, defaults={"cargo": self.cargo})
        UnidadeFuncionario.objects.update_or_create(funcionario=usuario, defaults={"unidade": self.unidade})

        foto_atualizada = SimpleUploadedFile(
            "foto_usuario_admin.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )

        response = self.client.post(
            reverse("usuarios:usuario-update", kwargs={"pk": usuario.pk}),
            data={
                "action": "update_photo",
                "foto_perfil": foto_atualizada,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload.get("ok"))
        self.assertIn("foto_url", payload)
        self.assertIn("filename", payload)

        usuario.refresh_from_db()
        perfil.refresh_from_db()
        self.assertEqual(usuario.first_name, "Usuario")
        self.assertEqual(usuario.last_name, "Foto")
        self.assertEqual(usuario.email, "usuario.foto.admin@tjsp.jus.br")
        self.assertTrue(perfil.foto_perfil.name.endswith(".gif"))

    def test_admin_can_clear_user_profile_photo_asynchronously(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        user_model = get_user_model()
        usuario = user_model.objects.create_user(
            username="usuario.clear.admin",
            password=self.password,
            email="usuario.clear.admin@tjsp.jus.br",
            first_name="Usuario",
            last_name="Clear",
            is_active=True,
        )
        perfil = UsuarioPerfil.objects.get(user=usuario)
        perfil.foto_perfil = SimpleUploadedFile(
            "foto_usuario_clear.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )
        perfil.save()

        response = self.client.post(
            reverse("usuarios:usuario-update", kwargs={"pk": usuario.pk}),
            data={
                "action": "update_photo",
                "foto_perfil-clear": "on",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload.get("ok"))
        self.assertTrue(payload.get("cleared"))
        self.assertEqual(payload.get("foto_url"), "")

        perfil.refresh_from_db()
        self.assertFalse(bool(perfil.foto_perfil))


class UsuariosSGPSyncWorkbookMixin:
    @staticmethod
    def build_sgp_workbook_bytes(rows):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Projeto Puma"
        worksheet.append(
            [
                "Login AD",
                "Matrícula",
                "Nome",
                "E-mail Institucional",
                "Cargo Efetivo",
                "Cargo Comissionado",
                "Unidade",
                "Sigla",
                "Endereço",
                "Bairro",
                "CEP",
                "Municipio",
                "Estado",
                "Tel Celular",
                "Data Nascimento Servidor",
                "Início Cargo Efetivo",
                "Início Cargo Comissionado",
            ]
        )
        for row in rows:
            worksheet.append(
                [
                    row.get("login_ad", ""),
                    row.get("matricula", ""),
                    row.get("nome_completo", ""),
                    row.get("email_corporativo", ""),
                    row.get("cargo_nome", ""),
                    row.get("cargo_comissionado", ""),
                    row.get("unidade_nome", ""),
                    row.get("unidade_sigla", ""),
                    row.get("endereco", ""),
                    row.get("bairro", ""),
                    row.get("cep", ""),
                    row.get("municipio", ""),
                    row.get("estado", ""),
                    row.get("telefone", ""),
                    row.get("data_nascimento", ""),
                    row.get("data_ingresso_efetivo", ""),
                    row.get("data_ingresso_comissionado", ""),
                ]
            )
        from io import BytesIO

        output = BytesIO()
        workbook.save(output)
        return output.getvalue()

    @staticmethod
    def build_sgp_unidades_workbook_bytes(rows):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "UnidadesAdmTribunalJusticaSPLay"
        worksheet.append(
            [
                "Código da Unidade",
                "Lotacao Descr",
                "Lotação Data Ini",
                "Lotação Data Fim",
                "UA Vinculada",
                "Sigla",
                "Atividade UA",
                "Grau UA",
                "Grupo UADescr",
                "Telefone",
                "Ramal",
            ]
        )
        for row in rows:
            worksheet.append(
                [
                    row.get("codigo_integracao", ""),
                    row.get("descricao", ""),
                    row.get("lotacao_data_inicial", ""),
                    row.get("lotacao_data_final", ""),
                    row.get("unidade_vinculada_nome", ""),
                    row.get("sigla", ""),
                    row.get("atividade_ua", "Meio"),
                    row.get("grau_ua", "Unidade de Apoio"),
                    row.get("grupo_uadescr", "SGP"),
                    row.get("telefone", ""),
                    row.get("ramal", ""),
                ]
            )
        from io import BytesIO

        output = BytesIO()
        workbook.save(output)
        return output.getvalue()


class UsuariosSGPSyncParserTests(SimpleTestCase, UsuariosSGPSyncWorkbookMixin):
    def test_parse_sgp_usuario_excel_filtra_apenas_unidades_com_prefixo_sgp(self):
        content = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "usuario.sgp",
                    "matricula": "100",
                    "nome_completo": "Usuario SGP",
                    "cargo_nome": "Analista",
                    "unidade_nome": "SGP 4 - Serviço de Integração",
                },
                {
                    "login_ad": "usuario.outra",
                    "matricula": "200",
                    "nome_completo": "Usuario Outra",
                    "cargo_nome": "Analista",
                    "unidade_nome": "STI - Infraestrutura",
                },
            ]
        )

        parsed = parse_sgp_usuario_excel(content, filename="puma.xlsx")

        self.assertEqual(parsed.total_linhas_arquivo, 2)
        self.assertEqual(parsed.total_linhas_sgp, 1)
        self.assertEqual(parsed.rows[0].login_ad, "usuario.sgp")

    def test_parse_sgp_usuario_excel_mapeia_campos_adicionais_do_cadastro(self):
        content = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "USUARIO.SGP",
                    "matricula": "100",
                    "nome_completo": "Usuario SGP",
                    "email_corporativo": "usuario.sgp@tjsp.jus.br",
                    "cargo_nome": "Não Consta",
                    "cargo_comissionado": "ASSISTENTE JURÍDICO",
                    "unidade_nome": "SGP - Secretaria de Gestão de Pessoas",
                    "endereco": "Rua   Exemplo,   100",
                    "bairro": "  Centro ",
                    "cep": "01000-000",
                    "municipio": "São   Paulo",
                    "estado": "SP",
                    "telefone": "(11) 99999-0000",
                    "data_nascimento": "10/05/1990",
                    "data_ingresso_efetivo": "",
                    "data_ingresso_comissionado": "15/01/2020",
                }
            ]
        )

        parsed = parse_sgp_usuario_excel(content, filename="puma.xlsx")

        self.assertEqual(parsed.total_linhas_arquivo, 1)
        self.assertEqual(parsed.total_linhas_sgp, 1)
        row = parsed.rows[0]
        self.assertEqual(row.login_ad, "usuario.sgp")
        self.assertEqual(row.email_corporativo, "usuario.sgp@tjsp.jus.br")
        self.assertEqual(row.telefone, "(11) 99999-0000")
        self.assertEqual(
            row.endereco,
            "Rua Exemplo, 100 - Centro - 01000-000 - São Paulo - SP",
        )
        self.assertEqual(str(row.data_nascimento), "1990-05-10")
        self.assertEqual(str(row.data_ingresso_tjsp), "2020-01-15")

    @patch("apps.usuarios.sgp_sync_parser.load_workbook")
    def test_parse_sgp_usuario_excel_ignora_linhas_vazias_ou_truncadas(self, load_workbook_mock):
        content = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "usuario.sgp",
                    "matricula": "100",
                    "nome_completo": "Usuario SGP",
                    "cargo_nome": "Analista",
                    "unidade_nome": "SGP 4 - Serviço de Integração",
                }
            ]
        )

        class FakeWorksheet:
            def iter_rows(self, values_only=True):
                return iter(
                    [
                        (
                            "Matrícula",
                            "Login AD",
                            "Nome Servidor",
                            "E-mail Institucional",
                            "Cargo Efetivo",
                            "Unidade Administrativa",
                        ),
                        (
                            "100",
                            "usuario.sgp",
                            "Usuario SGP",
                            "usuario.sgp@tjsp.jus.br",
                            "Analista",
                            "SGP 4 - Serviço de Integração",
                        ),
                        ("", "", "", "", "", ""),
                        (),
                        (
                            "200",
                            "usuario.outra",
                            "Usuario Outra",
                            "usuario.outra@tjsp.jus.br",
                            "Analista",
                            "STI - Infraestrutura",
                        ),
                    ]
                )

        class FakeWorkbook:
            sheetnames = ["Projeto Puma"]

            def __getitem__(self, item):
                return FakeWorksheet()

        load_workbook_mock.return_value = FakeWorkbook()

        parsed = parse_sgp_usuario_excel(content, filename="puma.xlsx")

        self.assertEqual(parsed.total_linhas_arquivo, 2)
        self.assertEqual(parsed.total_linhas_sgp, 1)
        self.assertEqual(parsed.rows[0].login_ad, "usuario.sgp")

    def test_parse_sgp_unidades_administrativas_excel_filtra_grupo_sgp_e_linhas_ativas(self):
        content = self.build_sgp_unidades_workbook_bytes(
            [
                {
                    "codigo_integracao": "UA-001",
                    "descricao": "SGP 4 - Coordenadoria de Integração",
                    "lotacao_data_inicial": "01/01/2026",
                    "lotacao_data_final": "",
                    "unidade_vinculada_nome": "SGP - Secretaria de Gestão de Pessoas",
                    "sigla": "SGP 4",
                    "grupo_uadescr": "SGP",
                },
                {
                    "codigo_integracao": "UA-002",
                    "descricao": "SGP 4.1 - Serviço Encerrado",
                    "lotacao_data_inicial": "01/01/2025",
                    "lotacao_data_final": "02/04/2026",
                    "unidade_vinculada_nome": "SGP 4 - Coordenadoria de Integração",
                    "sigla": "SGP 4.1",
                    "grupo_uadescr": "SGP",
                },
                {
                    "codigo_integracao": "UA-003",
                    "descricao": "STI - Infraestrutura",
                    "lotacao_data_inicial": "01/01/2026",
                    "lotacao_data_final": "",
                    "unidade_vinculada_nome": "",
                    "sigla": "STI",
                    "grupo_uadescr": "STI",
                },
            ]
        )

        parsed = parse_sgp_unidades_administrativas_excel(content, filename="unidades.xlsx")

        self.assertEqual(parsed.total_linhas_arquivo, 3)
        self.assertEqual(parsed.total_linhas_sgp, 2)
        self.assertEqual(parsed.total_linhas_ativas, 1)
        self.assertEqual(parsed.rows[0].codigo_integracao, "UA-001")
        self.assertEqual(parsed.rows[0].sigla, "SGP 4")


class UsuariosSGPSyncFormTests(SimpleTestCase):
    def test_upload_form_rejeita_arquivo_nao_excel(self):
        form = UsuariosSGPSyncUploadForm(
            data={"referencia_data": "2026-04-03"},
            files={
                "arquivo": SimpleUploadedFile(
                    "relatorio.csv",
                    b"conteudo-invalido",
                    content_type="text/csv",
                )
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("arquivo", form.errors)
        self.assertIn(".xls ou .xlsx", form.errors["arquivo"][0])


class UsuariosSGPSyncServiceTests(TestCase, UsuariosSGPSyncWorkbookMixin):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.admin = user_model.objects.create_superuser(
            username="admin_sgp_sync",
            password="senha-forte-123",
            email="admin.sync@example.com",
        )
        cls.cargo_antigo = Cargo.objects.create(
            descricao="Cargo Sync Analista Antigo",
            ativo=True,
            is_comissionado=False,
            criado_por=cls.admin,
            alterado_por=cls.admin,
            vigencia_inicio="2026-01-01",
        )
        cls.cargo_novo = Cargo.objects.create(
            descricao="Cargo Sync Analista Novo",
            ativo=True,
            is_comissionado=False,
            criado_por=cls.admin,
            alterado_por=cls.admin,
            vigencia_inicio="2026-01-01",
        )
        cls.cargo_extra = Cargo.objects.create(
            descricao="Cargo Sync Coordenacao",
            ativo=True,
            is_comissionado=False,
            criado_por=cls.admin,
            alterado_por=cls.admin,
            vigencia_inicio="2026-01-01",
        )
        cls.unidade_antiga = UnidadeAdministrativa.objects.create(
            descricao="SGP 4 - Unidade Sync Antiga",
            sigla="SGP4SA",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_4,
            lotacao_data_inicial="2026-01-01",
            unidade_vinculada=None,
            ativo=True,
            criado_por=cls.admin,
            alterado_por=cls.admin,
            vigencia_inicio="2026-01-01",
        )
        cls.unidade_nova = UnidadeAdministrativa.objects.create(
            descricao="SGP 4 - Unidade Sync Nova",
            sigla="SGP4SN",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_4,
            lotacao_data_inicial="2026-01-01",
            unidade_vinculada=None,
            ativo=True,
            criado_por=cls.admin,
            alterado_por=cls.admin,
            vigencia_inicio="2026-01-01",
        )
        cls.unidade_extra = UnidadeAdministrativa.objects.create(
            descricao="SGP 5 - Unidade Sync Extra",
            sigla="SGP5SE",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_5,
            lotacao_data_inicial="2026-01-01",
            unidade_vinculada=None,
            ativo=True,
            criado_por=cls.admin,
            alterado_por=cls.admin,
            vigencia_inicio="2026-01-01",
        )
        parametro = ParametroSistema.get_solo()
        parametro.usuarios_sgp_sync_horario_execucao_diaria = time(hour=10, minute=0)
        parametro.save()

    def test_sincronizar_usuarios_sgp_arquivo_inclui_atualiza_e_encerra(self):
        user_model = get_user_model()
        usuario_existente = user_model.objects.create_user(
            username="existente",
            password="senha-forte-123",
            first_name="Usuario",
            last_name="Existente",
            is_active=True,
        )
        perfil_existente = UsuarioPerfil.objects.get(user=usuario_existente)
        perfil_existente.login_ad = "existente"
        perfil_existente.matricula = "100"
        perfil_existente.save()
        CargoFuncionario.objects.create(funcionario=usuario_existente, cargo=self.cargo_antigo)
        UnidadeFuncionario.objects.create(funcionario=usuario_existente, unidade=self.unidade_antiga)

        usuario_para_encerrar = user_model.objects.create_user(
            username="encerrar",
            password="senha-forte-123",
            first_name="Usuario",
            last_name="Encerrar",
            is_active=True,
        )
        perfil_encerrar = UsuarioPerfil.objects.get(user=usuario_para_encerrar)
        perfil_encerrar.login_ad = "encerrar"
        perfil_encerrar.matricula = "200"
        perfil_encerrar.save()
        CargoFuncionario.objects.create(funcionario=usuario_para_encerrar, cargo=self.cargo_antigo)
        UnidadeFuncionario.objects.create(funcionario=usuario_para_encerrar, unidade=self.unidade_antiga)

        base_anterior = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "existente",
                    "matricula": "100",
                    "nome_completo": "Usuario Existente",
                    "cargo_nome": "Cargo Sync Analista Antigo",
                    "unidade_nome": "SGP 4 - Unidade Sync Antiga",
                },
                {
                    "login_ad": "encerrar",
                    "matricula": "200",
                    "nome_completo": "Usuario Encerrar",
                    "cargo_nome": "Cargo Sync Analista Antigo",
                    "unidade_nome": "SGP 4 - Unidade Sync Antiga",
                },
            ]
        )
        sincronizar_usuarios_sgp_arquivo(
            referencia_data=date(2026, 4, 1),
            arquivo_nome="base_anterior.xlsx",
            arquivo_conteudo=base_anterior,
            solicitado_por=self.admin,
        )

        base_atual = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "existente",
                    "matricula": "100",
                    "nome_completo": "Usuario Existente",
                    "cargo_nome": "Cargo Sync Analista Novo",
                    "unidade_nome": "SGP 4 - Unidade Sync Nova",
                },
                {
                    "login_ad": "novo.usuario",
                    "matricula": "300",
                    "nome_completo": "Novo Usuario",
                    "cargo_nome": "Cargo Sync Coordenacao",
                    "unidade_nome": "SGP 5 - Unidade Sync Extra",
                },
            ]
        )

        execucao = sincronizar_usuarios_sgp_arquivo(
            referencia_data=date(2026, 4, 2),
            arquivo_nome="base_atual.xlsx",
            arquivo_conteudo=base_atual,
            solicitado_por=self.admin,
        )

        usuario_existente.refresh_from_db()
        usuario_para_encerrar.refresh_from_db()
        perfil_existente.refresh_from_db()
        perfil_encerrar.refresh_from_db()

        novo_usuario = user_model.objects.get(username="novo.usuario")
        novo_perfil = UsuarioPerfil.objects.get(user=novo_usuario)

        self.assertEqual(execucao.status, UsuarioSGPSyncExecucao.StatusChoices.SUCESSO)
        self.assertEqual(execucao.usuarios_incluidos, 1)
        self.assertEqual(execucao.usuarios_atualizados, 1)
        self.assertEqual(execucao.usuarios_encerrados, 1)
        self.assertEqual(execucao.erros_encontrados, 0)

        self.assertEqual(CargoFuncionario.objects.get(funcionario=usuario_existente).cargo, self.cargo_novo)
        self.assertEqual(UnidadeFuncionario.objects.get(funcionario=usuario_existente).unidade, self.unidade_nova)
        self.assertFalse(usuario_para_encerrar.is_active)
        self.assertEqual(str(perfil_encerrar.data_desligamento_tjsp), "2026-04-02")
        self.assertTrue(novo_usuario.is_active)
        self.assertEqual(novo_perfil.matricula, "300")

        tipos = list(execucao.mudancas.order_by("tipo").values_list("tipo", flat=True))
        self.assertIn(UsuarioSGPSyncMudanca.TipoChoices.INCLUSAO, tipos)
        self.assertIn(UsuarioSGPSyncMudanca.TipoChoices.ATUALIZACAO, tipos)
        self.assertIn(UsuarioSGPSyncMudanca.TipoChoices.ENCERRAMENTO, tipos)

    def test_sincronizar_usuarios_sgp_arquivo_preenche_cadastro_e_normaliza_login_ad(self):
        user_model = get_user_model()
        usuario_legado = user_model.objects.create_user(
            username="USUARIO.LEGADO",
            password="senha-forte-123",
            first_name="Usuario",
            last_name="Legado",
            is_active=True,
        )
        perfil_legado = UsuarioPerfil.objects.get(user=usuario_legado)
        perfil_legado.login_ad = "USUARIO.LEGADO"
        perfil_legado.matricula = "9988"
        perfil_legado.endereco = "ALICE  BLANCHE    76 -  LAUZANNE   PTA - 2436-060 - SÃO   PAULO - São   Paulo"
        perfil_legado.save()

        base_atual = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "NOVO.USUARIO",
                    "matricula": "910",
                    "nome_completo": "Novo Usuario",
                    "email_corporativo": "novo.usuario@tjsp.jus.br",
                    "cargo_nome": "Não Consta",
                    "cargo_comissionado": "Cargo Sync Diretoria Nova",
                    "unidade_nome": "SGP 5 - Unidade Sync Extra",
                    "endereco": "Rua   Exemplo,   100",
                    "bairro": " Centro ",
                    "cep": "01000-000",
                    "municipio": "São   Paulo",
                    "estado": "SP",
                    "telefone": "(11) 99999-0000",
                    "data_nascimento": "10/05/1990",
                    "data_ingresso_efetivo": "",
                    "data_ingresso_comissionado": "15/01/2020",
                }
            ]
        )

        execucao = sincronizar_usuarios_sgp_arquivo(
            referencia_data=date(2026, 4, 2),
            arquivo_nome="base_atual.xlsx",
            arquivo_conteudo=base_atual,
            solicitado_por=self.admin,
        )

        self.assertEqual(execucao.status, UsuarioSGPSyncExecucao.StatusChoices.SUCESSO)
        novo_usuario = user_model.objects.get(username="novo.usuario")
        novo_perfil = UsuarioPerfil.objects.get(user=novo_usuario)
        self.assertEqual(novo_perfil.login_ad, "novo.usuario")
        self.assertEqual(novo_usuario.email, "novo.usuario@tjsp.jus.br")
        self.assertEqual(
            novo_perfil.endereco,
            "Rua Exemplo, 100 - Centro - 01000-000 - São Paulo - SP",
        )
        self.assertEqual(novo_perfil.telefone, "(11) 99999-0000")
        self.assertEqual(str(novo_perfil.data_nascimento), "1990-05-10")
        self.assertEqual(str(novo_perfil.data_ingresso_tjsp), "2020-01-15")
        self.assertTrue(Cargo.objects.filter(descricao="CARGO SYNC DIRETORIA NOVA").exists())
        self.assertEqual(
            CargoFuncionario.objects.get(funcionario=novo_usuario).cargo.descricao,
            "CARGO SYNC DIRETORIA NOVA",
        )

        usuario_legado.refresh_from_db()
        perfil_legado.refresh_from_db()
        self.assertEqual(usuario_legado.username, "usuario.legado")
        self.assertEqual(perfil_legado.login_ad, "usuario.legado")
        self.assertEqual(
            perfil_legado.endereco,
            "ALICE BLANCHE 76 - LAUZANNE PTA - 2436-060 - SÃO PAULO - São Paulo",
        )

    def test_command_sincronizar_usuarios_sgp_processa_arquivo(self):
        content = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "cmd.usuario",
                    "matricula": "900",
                    "nome_completo": "Cmd Usuario",
                    "cargo_nome": "Cargo Sync Coordenacao",
                    "unidade_nome": "SGP 5 - Unidade Sync Extra",
                }
            ]
        )
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "cmd_base.xlsx"
            path.write_bytes(content)
            output = StringIO()

            call_command("sincronizar_usuarios_sgp", "--file", str(path), stdout=output)

        self.assertIn("Sincronização SGP concluída com sucesso", output.getvalue())

    def test_dashboard_exibe_cards_colapsaveis_e_upload_customizado(self):
        self.client.login(username=self.admin.username, password="senha-forte-123")
        for index in range(1, 5):
            UsuarioSGPSyncExecucao.objects.create(
                solicitado_por=self.admin,
                origem=UsuarioSGPSyncExecucao.OrigemChoices.PORTAL,
                status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
                referencia_data=date(2026, 4, index),
            )

        response = self.client.get(reverse("usuarios:sgp-sync-dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sgp-sync-summary-row")
        self.assertContains(response, 'data-card-widget="collapse"', count=4)
        self.assertContains(response, "card card-outline card-identity-guidance")
        self.assertContains(response, "data-sgp-sync-file-upload")
        self.assertContains(response, "Selecionar arquivo")
        self.assertContains(response, "Envie o Excel exportado do Projeto Puma")
        self.assertContains(response, 'aria-label="Paginação das execuções recentes"')
        self.assertContains(response, "Exibindo 1 a 4 de 4 registros")

    def test_dashboard_ultimas_mudancas_usa_paginacao_padrao_com_5_registros(self):
        self.client.login(username=self.admin.username, password="senha-forte-123")

        execucao = UsuarioSGPSyncExecucao.objects.create(
            solicitado_por=self.admin,
            origem=UsuarioSGPSyncExecucao.OrigemChoices.ARQUIVO,
            status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
            referencia_data=date(2026, 4, 10),
        )
        UsuarioSGPSyncMudanca.objects.bulk_create(
            [
                UsuarioSGPSyncMudanca(
                    execucao=execucao,
                    tipo=UsuarioSGPSyncMudanca.TipoChoices.INCLUSAO,
                    linha_origem=index,
                    chave_origem=f"matricula:{1000 + index}",
                    login_ad=f"usuario.{index:02d}",
                    matricula=str(1000 + index),
                    nome_completo=f"Usuário {index:02d}",
                    unidade_nome="SGP 4 - Unidade Sync Nova",
                )
                for index in range(1, 8)
            ]
        )

        response_primeira_pagina = self.client.get(reverse("usuarios:sgp-sync-dashboard"))
        self.assertEqual(response_primeira_pagina.status_code, 200)
        self.assertEqual(response_primeira_pagina.context["latest_mudancas_paginator"].per_page, 5)
        self.assertEqual(response_primeira_pagina.context["latest_mudancas_page_obj"].number, 1)
        self.assertEqual(len(response_primeira_pagina.context["latest_mudancas_page_obj"].object_list), 5)
        self.assertContains(response_primeira_pagina, "Exibindo 1 a 5 de 7 registros")
        self.assertContains(response_primeira_pagina, 'name="mudancas_page"')

        response_segunda_pagina = self.client.get(reverse("usuarios:sgp-sync-dashboard"), {"mudancas_page": 2})
        self.assertEqual(response_segunda_pagina.status_code, 200)
        self.assertEqual(response_segunda_pagina.context["latest_mudancas_page_obj"].number, 2)
        self.assertEqual(len(response_segunda_pagina.context["latest_mudancas_page_obj"].object_list), 2)
        self.assertContains(response_segunda_pagina, "Exibindo 6 a 7 de 7 registros")

    def test_dashboard_execucoes_recentes_usa_paginacao_padrao_do_sistema(self):
        self.client.login(username=self.admin.username, password="senha-forte-123")

        for index in range(1, 13):
            UsuarioSGPSyncExecucao.objects.create(
                solicitado_por=self.admin,
                origem=UsuarioSGPSyncExecucao.OrigemChoices.ARQUIVO,
                status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
                referencia_data=date(2026, 4, index),
            )

        response_primeira_pagina = self.client.get(reverse("usuarios:sgp-sync-dashboard"))
        self.assertEqual(response_primeira_pagina.status_code, 200)
        self.assertEqual(
            response_primeira_pagina.context["recent_execucoes_paginator"].per_page,
            get_listagens_linhas_por_pagina(),
        )
        self.assertEqual(response_primeira_pagina.context["recent_execucoes_page_obj"].number, 1)
        self.assertContains(response_primeira_pagina, 'name="execucoes_page"')
        self.assertContains(response_primeira_pagina, 'aria-label="Paginação das execuções recentes"')

        response_segunda_pagina = self.client.get(reverse("usuarios:sgp-sync-dashboard"), {"execucoes_page": 2})
        self.assertEqual(response_segunda_pagina.status_code, 200)
        page_obj = response_segunda_pagina.context["recent_execucoes_page_obj"]
        paginator = response_segunda_pagina.context["recent_execucoes_paginator"]
        self.assertEqual(page_obj.number, 2)
        self.assertContains(
            response_segunda_pagina,
            f"Exibindo {page_obj.start_index()} a {page_obj.end_index()} de {paginator.count} registros",
        )

    @patch(
        "apps.usuarios.sgp_sync_services.ProjetoPumaPlaywrightService.baixar_relatorio_excel",
        autospec=True,
    )
    @patch(
        "apps.usuarios.sgp_sync_services.ProjetoPumaUnidadesAdministrativasPlaywrightService.baixar_relatorio_excel",
        autospec=True,
    )
    def test_sincronizar_usuarios_sgp_portal_atualiza_unidades_antes_dos_usuarios(
        self,
        unidades_download_mock,
        usuarios_download_mock,
    ):
        unidade_existente = UnidadeAdministrativa.objects.create(
            descricao="SGP 4 - Coordenadoria Antiga",
            sigla="SGP4OLD",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_4,
            lotacao_data_inicial="2026-01-01",
            unidade_vinculada=None,
            codigo_integracao="UA-100",
            ativo=True,
            criado_por=self.admin,
            alterado_por=self.admin,
            vigencia_inicio="2026-01-01",
        )
        unidade_obsoleta = UnidadeAdministrativa.objects.create(
            descricao="SGP 5 - Unidade Obsoleta",
            sigla="SGP5OBS",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_5,
            lotacao_data_inicial="2026-01-01",
            unidade_vinculada=None,
            codigo_integracao="UA-999",
            ativo=True,
            criado_por=self.admin,
            alterado_por=self.admin,
            vigencia_inicio="2026-01-01",
        )
        unidades_content = self.build_sgp_unidades_workbook_bytes(
            [
                {
                    "codigo_integracao": "UA-ROOT",
                    "descricao": "SGP - Secretaria de Gestão de Pessoas",
                    "lotacao_data_inicial": "01/01/2026",
                    "lotacao_data_final": "",
                    "unidade_vinculada_nome": "GRUPO SGP",
                    "sigla": "SGP",
                },
                {
                    "codigo_integracao": "UA-100",
                    "descricao": "SGP 4 - Coordenadoria Atualizada",
                    "lotacao_data_inicial": "01/01/2026",
                    "lotacao_data_final": "",
                    "unidade_vinculada_nome": "SGP - Secretaria de Gestão de Pessoas",
                    "sigla": "SGP 4",
                },
                {
                    "codigo_integracao": "UA-200",
                    "descricao": "SGP 4.1 - Serviço Novo",
                    "lotacao_data_inicial": "03/04/2026",
                    "lotacao_data_final": "",
                    "unidade_vinculada_nome": "SGP 4 - Coordenadoria Atualizada",
                    "sigla": "",
                },
            ]
        )
        usuarios_content = self.build_sgp_workbook_bytes(
            [
                {
                    "login_ad": "ua.sync",
                    "matricula": "901",
                    "nome_completo": "Usuario Unidade Sync",
                    "cargo_nome": "Cargo Sync Coordenacao",
                    "unidade_nome": "SGP 4.1 - Serviço Novo",
                }
            ]
        )
        referencia = date(2026, 4, 3)
        unidades_download_mock.return_value = ProjetoPumaDownloadResult(
            filename="unidades.xlsx",
            content=unidades_content,
            sha256="u" * 64,
            referencia_data=referencia,
            local="",
            grau_ua="Unidade de Apoio",
            atividade_ua="Meio",
            metadados={"report_type": "unidades_administrativas"},
        )
        usuarios_download_mock.return_value = ProjetoPumaDownloadResult(
            filename="usuarios.xlsx",
            content=usuarios_content,
            sha256="p" * 64,
            referencia_data=referencia,
            local="Capital",
            grau_ua="Unidade de Apoio",
            atividade_ua="Meio",
            metadados={"report_type": "usuarios"},
        )

        execucao = sincronizar_usuarios_sgp_portal(
            solicitado_por=self.admin,
            visual_mode=False,
            now=timezone.make_aware(datetime(2026, 4, 3, 11, 0)),
        )

        unidade_existente.refresh_from_db()
        unidade_obsoleta.refresh_from_db()
        unidade_raiz = UnidadeAdministrativa.objects.get(codigo_integracao="UA-ROOT")
        unidade_nova = UnidadeAdministrativa.objects.get(codigo_integracao="UA-200")
        usuario = get_user_model().objects.get(username="ua.sync")

        self.assertEqual(execucao.status, UsuarioSGPSyncExecucao.StatusChoices.SUCESSO)
        self.assertEqual(execucao.erros_encontrados, 0)
        self.assertEqual(unidade_existente.descricao, "SGP 4 - Coordenadoria Atualizada")
        self.assertEqual(unidade_existente.sigla, "SGP 4")
        self.assertEqual(unidade_existente.unidade_vinculada, unidade_raiz)
        self.assertEqual(unidade_nova.unidade_vinculada, unidade_existente)
        self.assertFalse(unidade_obsoleta.ativo)
        self.assertEqual(str(unidade_obsoleta.lotacao_data_final), "2026-04-03")
        self.assertEqual(UnidadeFuncionario.objects.get(funcionario=usuario).unidade, unidade_nova)
        self.assertIn("unidades_administrativas", execucao.metadados)
        self.assertGreaterEqual(execucao.metadados["unidades_administrativas"]["encerrados"], 1)
        log_text = "\n".join(execucao.log_linhas)
        self.assertLess(
            log_text.index("Atualizando Unidades Administrativas SGP antes da sincronização de usuários."),
            log_text.index("Arquivo lido com 1 linha(s); 1 pertencem à SGP."),
        )

    @patch(
        "apps.usuarios.sgp_sync_services.ProjetoPumaPlaywrightService.baixar_relatorio_excel",
        autospec=True,
    )
    @patch(
        "apps.usuarios.sgp_sync_services.ProjetoPumaUnidadesAdministrativasPlaywrightService.baixar_relatorio_excel",
        autospec=True,
    )
    def test_sincronizar_usuarios_sgp_portal_marca_execucao_como_erro_quando_automacao_falha(
        self,
        unidades_download_mock,
        download_mock,
    ):
        def raise_after_log(service_instance, *, referencia=None):
            service_instance._log("Abrindo o Portal de Relatórios do Projeto Puma.")
            raise RuntimeError("Falha simulada no portal")

        unidades_download_mock.return_value = ProjetoPumaDownloadResult(
            filename="unidades.xlsx",
            content=self.build_sgp_unidades_workbook_bytes([]),
            sha256="u" * 64,
            referencia_data=date(2026, 4, 3),
            local="",
            grau_ua="Unidade de Apoio",
            atividade_ua="Meio",
            metadados={},
        )
        download_mock.side_effect = raise_after_log
        execucao = sincronizar_usuarios_sgp_portal(
            solicitado_por=self.admin,
            visual_mode=False,
        )

        self.assertEqual(execucao.status, UsuarioSGPSyncExecucao.StatusChoices.ERRO)
        self.assertIsNotNone(execucao.iniciado_em)
        self.assertIsNotNone(execucao.finalizado_em)
        self.assertEqual(execucao.mensagem, "Falha simulada no portal")
        self.assertTrue(execucao.log_linhas)
        self.assertIn("Iniciando automação do Portal Puma", execucao.log_linhas[0])
        self.assertTrue(
            any(
                "Atualizando Unidades Administrativas SGP antes da sincronização de usuários." in linha
                for linha in execucao.log_linhas
            )
        )
        self.assertTrue(
            any("Abrindo o Portal de Relatórios do Projeto Puma." in linha for linha in execucao.log_linhas)
        )
        self.assertIn("Falha simulada no portal", execucao.log_linhas[-1])

    @patch("apps.usuarios.management.commands.sincronizar_usuarios_sgp.sincronizar_usuarios_sgp_portal")
    def test_command_sincronizar_usuarios_sgp_retorna_erro_quando_execucao_falha(self, portal_sync_mock):
        portal_sync_mock.return_value = UsuarioSGPSyncExecucao(
            pk=99,
            status=UsuarioSGPSyncExecucao.StatusChoices.ERRO,
            mensagem="Falha simulada no portal",
            usuarios_incluidos=0,
            usuarios_atualizados=0,
            usuarios_encerrados=0,
            erros_encontrados=1,
        )

        with self.assertRaises(CommandError) as exc:
            call_command("sincronizar_usuarios_sgp", stdout=StringIO())

        self.assertIn("Falha simulada no portal", str(exc.exception))

    @patch("apps.usuarios.sgp_sync_services.sincronizar_usuarios_sgp_portal")
    def test_run_scheduled_usuarios_sgp_sync_respeita_horario_diario(self, portal_sync_mock):
        now = timezone.make_aware(datetime(2026, 4, 2, 9, 30))
        result = run_scheduled_usuarios_sgp_sync(now=now)

        self.assertEqual(result["status"], "fora_da_janela")
        portal_sync_mock.assert_not_called()

    @patch("apps.usuarios.sgp_sync_services.sincronizar_usuarios_sgp_portal")
    def test_run_scheduled_usuarios_sgp_sync_roda_uma_vez_por_dia(self, portal_sync_mock):
        execucao_agendada = UsuarioSGPSyncExecucao.objects.create(
            origem=UsuarioSGPSyncExecucao.OrigemChoices.AGENDADA,
            status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
            referencia_data=date(2026, 4, 2),
        )
        portal_sync_mock.return_value = execucao_agendada

        now = timezone.make_aware(datetime(2026, 4, 2, 10, 15))
        result = run_scheduled_usuarios_sgp_sync(now=now)

        self.assertEqual(result["status"], "ja_executado_hoje")
        portal_sync_mock.assert_not_called()

    def test_export_csv_execucao_retorna_mudancas(self):
        self.client.login(username=self.admin.username, password="senha-forte-123")
        execucao = UsuarioSGPSyncExecucao.objects.create(
            solicitado_por=self.admin,
            origem=UsuarioSGPSyncExecucao.OrigemChoices.ARQUIVO,
            status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
            referencia_data=date(2026, 4, 2),
        )
        UsuarioSGPSyncMudanca.objects.create(
            execucao=execucao,
            tipo=UsuarioSGPSyncMudanca.TipoChoices.ATUALIZACAO,
            linha_origem=12,
            login_ad="usuario.csv",
            matricula="123",
            nome_completo="Usuario CSV",
            cargo_nome="Cargo Sync Coordenacao",
            unidade_nome="SGP 5 - Unidade Sync Extra",
            changed_fields=["cargo", "unidade"],
            detalhe="cargo, unidade",
        )

        response = self.client.get(reverse("usuarios:sgp-sync-export-csv", kwargs={"pk": execucao.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        content = response.content.decode("utf-8-sig")
        self.assertIn("Tipo mudanca", content)
        self.assertIn("Atualização", content)
        self.assertIn("usuario.csv", content)

    def test_detail_exibe_cards_colapsaveis_e_card_acoes_rapidas_padrao(self):
        self.client.login(username=self.admin.username, password="senha-forte-123")
        execucao = UsuarioSGPSyncExecucao.objects.create(
            solicitado_por=self.admin,
            origem=UsuarioSGPSyncExecucao.OrigemChoices.ARQUIVO,
            status=UsuarioSGPSyncExecucao.StatusChoices.SUCESSO,
            referencia_data=date(2026, 4, 3),
            log_linhas=["Linha de log de teste"],
        )

        response = self.client.get(reverse("usuarios:sgp-sync-detail", kwargs={"pk": execucao.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-card-widget="collapse"', count=8)
        self.assertContains(response, "card card-outline card-identity-guidance")
        self.assertContains(response, "Ações rápidas")
        self.assertContains(response, "Voltar para sincronização SGP")
        self.assertContains(response, "Exportar mudanças em CSV")
        self.assertContains(response, 'data-sgp-sync-pagination-root data-page-size="5"', count=4)
        self.assertContains(response, 'aria-label="Paginação dos incluídos"')
        self.assertContains(response, 'aria-label="Paginação dos atualizados"')
        self.assertContains(response, 'aria-label="Paginação dos encerrados"')
        self.assertContains(response, 'aria-label="Paginação dos erros"')
        content = response.content.decode("utf-8")
        self.assertLess(content.index("Execuções recentes"), content.index("Log da execução"))

    @patch("apps.usuarios.management.commands.sincronizar_usuarios_sgp_agendado.run_scheduled_usuarios_sgp_sync")
    def test_command_sincronizar_usuarios_sgp_agendado_exibe_status(self, scheduled_mock):
        scheduled_mock.return_value = {"status": "fora_da_janela", "horario": time(hour=10, minute=0)}
        output = StringIO()

        call_command("sincronizar_usuarios_sgp_agendado", stdout=output)

        self.assertIn("fora da janela diária", output.getvalue())

class ProjetoPumaAutomationTests(SimpleTestCase):
    def test_ensure_authenticated_preenche_login_quando_tela_de_login_aparece(self):
        service = ProjetoPumaPlaywrightService()
        service.username = "usuario.teste"
        service.password = "senha-teste"
        page = Mock()
        username_locator = Mock()
        password_locator = Mock()
        submit_locator = Mock()

        def locator_side_effect(selector):
            mapping = {
                service.login_username_selector: Mock(first=username_locator),
                service.login_password_selector: Mock(first=password_locator),
                service.login_submit_selector: Mock(first=submit_locator),
            }
            return mapping[selector]

        page.locator.side_effect = locator_side_effect

        with patch.object(service, "_has_selector", side_effect=[False, True, False, False]):
            service._ensure_authenticated(page)

        page.locator.assert_any_call(service.login_username_selector)
        page.locator.assert_any_call(service.login_password_selector)
        username_locator.fill.assert_called_once_with("usuario.teste")
        password_locator.fill.assert_called_once_with("senha-teste")
        password_locator.press.assert_called_once_with("Enter")
        submit_locator.click.assert_not_called()
        page.wait_for_load_state.assert_called_once_with("domcontentloaded")
        page.goto.assert_called_once_with(service.base_url, wait_until="domcontentloaded")

    def test_ensure_authenticated_falha_sem_credenciais(self):
        service = ProjetoPumaPlaywrightService()
        service.username = ""
        service.password = ""
        page = Mock()

        with patch.object(service, "_has_selector", side_effect=[False, True]):
            with self.assertRaises(RuntimeError) as exc:
                service._ensure_authenticated(page)

        self.assertIn("USUARIOS_PUMA_USERNAME", str(exc.exception))

    def test_ensure_reference_date_preenche_data_atual_quando_campo_vazio(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        locator = Mock()
        page.locator.return_value.first = locator
        page.eval_on_selector.side_effect = ["", "02/04/2026"]

        with patch.object(service, "_wait_after_filter_change") as wait_mock:
            result = service._ensure_reference_date(page, reference=date(2026, 4, 2))

        self.assertEqual(result, date(2026, 4, 2))
        locator.fill.assert_called_once_with("02/04/2026")
        locator.press.assert_called_once_with("Tab")
        wait_mock.assert_called_once_with(page)

    def test_ensure_reference_date_preserva_valor_existente_quando_ja_esta_correto(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        locator = Mock()
        page.locator.return_value.first = locator
        page.eval_on_selector.return_value = "02/04/2026"

        result = service._ensure_reference_date(page, reference=date(2026, 4, 2))

        self.assertEqual(result, date(2026, 4, 2))
        locator.fill.assert_not_called()
        locator.press.assert_not_called()

    def test_ensure_reference_date_corrige_valor_existente_diferente(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        locator = Mock()
        page.locator.return_value.first = locator
        page.eval_on_selector.side_effect = ["01/04/2026", "02/04/2026"]

        with patch.object(service, "_wait_after_filter_change") as wait_mock:
            result = service._ensure_reference_date(page, reference=date(2026, 4, 2))

        self.assertEqual(result, date(2026, 4, 2))
        locator.fill.assert_called_once_with("02/04/2026")
        locator.press.assert_called_once_with("Tab")
        wait_mock.assert_called_once_with(page)

    def test_download_excel_clica_visualizar_e_depois_exporta_excel(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        visualizar_locator = Mock()
        export_locator = Mock()

        def locator_side_effect(selector):
            mapping = {
                service.visualizar_selector: Mock(first=visualizar_locator),
                service.export_excel_selector: Mock(first=export_locator),
            }
            return mapping[selector]

        download_obj = Mock(suggested_filename="relatorio.xlsx")
        expect_download_cm = Mock()
        expect_download_cm.__enter__ = Mock(return_value=expect_download_cm)
        expect_download_cm.__exit__ = Mock(return_value=None)
        expect_download_cm.value = download_obj
        page.locator.side_effect = locator_side_effect
        page.expect_download.return_value = expect_download_cm

        with patch("apps.usuarios.puma_automation.TemporaryDirectory") as temp_dir_mock:
            temp_dir_ctx = Mock()
            temp_dir_ctx.__enter__ = Mock(return_value="C:\\temp")
            temp_dir_ctx.__exit__ = Mock(return_value=None)
            temp_dir_mock.return_value = temp_dir_ctx
            with patch("pathlib.Path.read_bytes", return_value=b"arquivo-excel"):
                result = service._download_excel(page)

        visualizar_locator.wait_for.assert_called_once_with(state="visible")
        visualizar_locator.click.assert_called_once_with()
        export_locator.wait_for.assert_called_once_with(state="visible")
        export_locator.click.assert_called_once_with()
        self.assertEqual(result["filename"], "relatorio.xlsx")

    def test_wait_for_postback_completion_aguarda_estabilizacao_aspnet(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()

        service._wait_for_postback_completion(page)

        page.wait_for_load_state.assert_called_once_with("domcontentloaded")
        self.assertEqual(page.wait_for_timeout.call_args_list, [call(200)])
        page.wait_for_function.assert_called_once()
        expression, arg = page.wait_for_function.call_args.args
        self.assertIn("PageRequestManager", expression)
        self.assertEqual(arg, {"idleMs": 400})
        self.assertEqual(page.wait_for_function.call_args.kwargs["timeout"], service.timeout_ms)

    def test_wait_for_postback_completion_faz_fallback_quando_monitoramento_falha(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        page.wait_for_function.side_effect = RuntimeError("falha simulada")

        service._wait_for_postback_completion(page)

        self.assertEqual(page.wait_for_timeout.call_args_list, [call(200), call(1000)])

    def test_ensure_select_option_seleciona_opcao_por_label(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        locator = Mock()
        page.locator.return_value.first = locator

        with (
            patch.object(service, "_get_selected_label", side_effect=["Interior", "Capital"]),
            patch.object(
                service,
                "_get_select_options",
                return_value=[
                    {"value": "1", "label": "Interior"},
                    {"value": "2", "label": "Capital"},
                ],
            ),
            patch.object(service, "_wait_after_filter_change") as wait_mock,
        ):
            result = service._ensure_select_option(page, service.local_selector, desired_label="Capital")

        self.assertEqual(result, "Capital")
        locator.select_option.assert_called_once_with(value="2")
        wait_mock.assert_called_once_with(page)

    def test_ensure_select_option_falha_quando_opcao_obrigatoria_nao_existe(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        locator = Mock()
        page.locator.return_value.first = locator

        with (
            patch.object(service, "_get_selected_label", return_value="Interior"),
            patch.object(service, "_get_select_options", return_value=[{"value": "1", "label": "Interior"}]),
        ):
            with self.assertRaises(RuntimeError) as exc:
                service._ensure_select_option(page, service.local_selector, desired_label="Capital")

        self.assertIn("Capital", str(exc.exception))

    def test_ensure_select_option_prioriza_match_exato_antes_do_parcial(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()
        locator = Mock()
        page.locator.return_value.first = locator

        with (
            patch.object(service, "_get_selected_label", side_effect=["Capital/Interior", "Capital"]),
            patch.object(
                service,
                "_get_select_options",
                return_value=[
                    {"value": "0", "label": "Capital/Interior"},
                    {"value": "1", "label": "Capital"},
                    {"value": "2", "label": "Interior"},
                ],
            ),
            patch.object(service, "_wait_after_filter_change") as wait_mock,
        ):
            result = service._ensure_select_option(page, service.local_selector, desired_label="Capital")

        self.assertEqual(result, "Capital")
        locator.select_option.assert_called_once_with(value="1")
        wait_mock.assert_called_once_with(page)

    def test_ensure_required_filters_aplica_local_grau_e_atividade_antes_de_visualizar(self):
        service = ProjetoPumaPlaywrightService()
        page = Mock()

        with (
            patch.object(service, "_ensure_reference_date", return_value=date(2026, 4, 3)) as reference_mock,
            patch.object(service, "_ensure_select_option", side_effect=["Capital", "Unidade de Apoio", "Meio"]) as select_mock,
            patch.object(
                service,
                "_collect_filter_state",
                return_value={
                    "referencia_data": date(2026, 4, 3),
                    "referencia_data_text": "03/04/2026",
                    "local": "Capital",
                    "grau_ua": "Unidade de Apoio",
                    "atividade_ua": "Meio",
                },
            ),
        ):
            result = service._ensure_required_filters(page, reference=date(2026, 4, 3))

        reference_mock.assert_called_once_with(page, reference=date(2026, 4, 3))
        self.assertEqual(
            [call.args[1] for call in select_mock.call_args_list],
            [service.local_selector, service.grau_ua_selector, service.atividade_ua_selector],
        )
        self.assertEqual(result["grau_ua"], "Unidade de Apoio")
        self.assertEqual(result["atividade_ua"], "Meio")

    def test_unidades_administrativas_ensure_required_filters_aplica_grau_e_atividade_antes_de_pesquisar(self):
        service = ProjetoPumaUnidadesAdministrativasPlaywrightService()
        page = Mock()

        with (
            patch.object(
                service,
                "_ensure_select_option",
                side_effect=["Unidade de Apoio", "Meio"],
            ) as select_mock,
            patch.object(
                service,
                "_collect_filter_state",
                return_value={
                    "grau_ua": "Unidade de Apoio",
                    "atividade_ua": "Meio",
                },
            ),
        ):
            result = service._ensure_required_filters(page)

        self.assertEqual(
            [call.args[1] for call in select_mock.call_args_list],
            [service.grau_ua_selector, service.atividade_ua_selector],
        )
        self.assertEqual(result["grau_ua"], "Unidade de Apoio")
        self.assertEqual(result["atividade_ua"], "Meio")


class ProjetoPumaCommandTests(UsuariosCrudTests):
    @patch(
        "apps.usuarios.management.commands.baixar_relatorio_projeto_puma.ProjetoPumaPlaywrightService.baixar_relatorio_excel"
    )
    def test_command_baixa_relatorio_e_salva_arquivo(self, download_mock):
        download_mock.return_value = ProjetoPumaDownloadResult(
            filename="RelatorioNomProjetoPuma.xlsx",
            content=b"arquivo-puma",
            sha256="abc123",
            referencia_data=date(2026, 4, 2),
            local="Capital",
            grau_ua="Unidade de Apoio",
            atividade_ua="Meio",
            metadados={"url_final": "https://example.test"},
        )
        output = StringIO()
        with TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "saida.xlsx"

            call_command(
                "baixar_relatorio_projeto_puma",
                "--output",
                str(target),
                stdout=output,
            )

            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes(), b"arquivo-puma")

        self.assertIn("Relatório Projeto Puma baixado com sucesso", output.getvalue())

    def test_command_rejeita_data_invalida(self):
        with self.assertRaises(CommandError) as exc:
            call_command("baixar_relatorio_projeto_puma", "--date", "02/04/2026")

        self.assertIn("YYYY-MM-DD", str(exc.exception))

    def test_usuario_form_displays_institutional_summary(self):
        self.client.login(username=self.admin_user.username, password=self.password)
        response = self.client.get(reverse("usuarios:usuario-create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Resumo institucional")
        self.assertContains(response, "No primeiro acesso")
        self.assertContains(response, "Vínculos completos")

    def test_usuario_list_can_filter_by_perfil(self):
        self.client.login(username=self.admin_user.username, password=self.password)
        response = self.client.get(reverse("usuarios:usuario-list"), {"perfil": "staff"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.admin_user.username)

    def test_usuario_list_busca_textual_composta_por_nome_e_sobrenome(self):
        self.client.login(username=self.admin_user.username, password=self.password)
        user_model = get_user_model()
        usuario_alvo = user_model.objects.create_user(
            username="claudia.ferreira",
            password=self.password,
            first_name="Claudia",
            last_name="Ferreira",
            email="claudia.ferreira@example.com",
        )
        user_model.objects.create_user(
            username="claudia.souza",
            password=self.password,
            first_name="Claudia",
            last_name="Souza",
            email="claudia.souza@example.com",
        )

        response = self.client.get(reverse("usuarios:usuario-list"), {"q": "CLAUDIA FERREIRA"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, usuario_alvo.username)
        self.assertNotContains(response, "claudia.souza")

    def test_usuario_create_requires_custom_mandatory_messages(self):
        self.client.login(username=self.admin_user.username, password=self.password)
        response = self.client.post(
            reverse("usuarios:usuario-create"),
            data={
                "email_pessoal": "",
                "telefone": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Informe o primeiro nome.")
        self.assertContains(response, "Informe o sobrenome.")
        self.assertContains(response, "Informe o Login do AD.")
        self.assertContains(response, "Informe a foto de perfil.")
        self.assertContains(response, "Selecione o cargo.")

    def test_user_with_first_access_flag_is_forced_to_define_password(self):
        user_model = get_user_model()
        first_access_user = user_model.objects.create_user(
            username="primeiro_acesso",
            password="primeiro_acesso",
            email="primeiro.acesso@example.com",
        )
        perfil = UsuarioPerfil.objects.get(user=first_access_user)
        perfil.deve_trocar_senha = True
        perfil.save(update_fields=["deve_trocar_senha"])

        self.client.login(username=first_access_user.username, password="primeiro_acesso")

        response = self.client.get(reverse("core:home"))
        self.assertRedirects(
            response,
            reverse("usuarios:primeiro-acesso-senha"),
            fetch_redirect_response=False,
        )

        password_response = self.client.post(
            reverse("usuarios:primeiro-acesso-senha"),
            data={
                "new_password1": "NovaSenhaForte@123",
                "new_password2": "NovaSenhaForte@123",
            },
        )
        self.assertRedirects(
            password_response,
            reverse("core:home"),
            fetch_redirect_response=False,
        )

        first_access_user.refresh_from_db()
        self.assertTrue(first_access_user.check_password("NovaSenhaForte@123"))
        self.assertFalse(first_access_user.perfil.deve_trocar_senha)

    def test_user_can_change_own_password(self):
        self.client.login(username=self.common_user.username, password=self.password)

        response = self.client.post(
            reverse("usuarios:minha-senha"),
            data={
                "old_password": self.password,
                "new_password1": "NovaSenhaUsuario@123",
                "new_password2": "NovaSenhaUsuario@123",
            },
        )
        self.assertEqual(response.status_code, 302)

        self.common_user.refresh_from_db()
        self.assertTrue(self.common_user.check_password("NovaSenhaUsuario@123"))
        self.assertFalse(self.common_user.perfil.deve_trocar_senha)

        perfil_response = self.client.get(reverse("usuarios:meu-perfil"))
        self.assertEqual(perfil_response.status_code, 200)

    def test_meu_perfil_exibe_botao_editar_para_usuario_logado(self):
        self.client.login(username=self.common_user.username, password=self.password)

        response = self.client.get(reverse("usuarios:meu-perfil"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("usuarios:meu-perfil-update"))
        self.assertContains(response, "Editar meu perfil")

    def test_admin_can_reset_password_and_force_first_access_change(self):
        self.client.login(username=self.admin_user.username, password=self.password)

        response = self.client.post(
            reverse("usuarios:usuario-reset-senha", kwargs={"pk": self.common_user.pk}),
            data={
                "new_password1": "ResetTempSenha@123",
                "new_password2": "ResetTempSenha@123",
            },
        )
        self.assertEqual(response.status_code, 302)

        self.common_user.refresh_from_db()
        self.assertTrue(self.common_user.check_password("ResetTempSenha@123"))
        self.assertTrue(self.common_user.perfil.deve_trocar_senha)

        self.client.logout()
        self.client.login(username=self.common_user.username, password="ResetTempSenha@123")
        redirected = self.client.get(reverse("core:home"))
        self.assertRedirects(
            redirected,
            reverse("usuarios:primeiro-acesso-senha"),
            fetch_redirect_response=False,
        )

    def test_user_without_permission_cannot_reset_password_from_admin_screen(self):
        self.client.login(username=self.common_user.username, password=self.password)
        response = self.client.get(
            reverse("usuarios:usuario-reset-senha", kwargs={"pk": self.admin_user.pk})
        )
        self.assertEqual(response.status_code, 403)

    def test_user_can_update_own_profile(self):
        self.client.login(username=self.common_user.username, password=self.password)
        response = self.client.post(
            reverse("usuarios:meu-perfil-update"),
            data={
                "first_name": "Usuario",
                "last_name": "Comum",
                "email_corporativo": "usuario.comum@tjsp.jus.br",
                "email_pessoal": "pessoal.comum@example.com",
                "data_nascimento": "1992-09-01",
                "endereco": "Avenida Perfil, 200",
                "telefone": "(11) 2711-1835",
            },
        )
        self.assertEqual(response.status_code, 302)

        self.common_user.refresh_from_db()
        perfil = UsuarioPerfil.objects.get(user=self.common_user)
        self.assertEqual(self.common_user.first_name, "Usuario")
        self.assertEqual(self.common_user.last_name, "Comum")
        self.assertEqual(self.common_user.email, "usuario.comum@tjsp.jus.br")
        self.assertEqual(perfil.email_pessoal, "pessoal.comum@example.com")
        self.assertEqual(perfil.telefone, "(11) 2711-1835")

    def test_user_can_update_only_profile_photo_without_changing_other_fields(self):
        self.client.login(username=self.common_user.username, password=self.password)

        self.common_user.first_name = "NomeOriginal"
        self.common_user.last_name = "SobrenomeOriginal"
        self.common_user.email = "original@tjsp.jus.br"
        self.common_user.save(update_fields=["first_name", "last_name", "email"])

        perfil = UsuarioPerfil.objects.get(user=self.common_user)
        perfil.email_pessoal = "original.pessoal@example.com"
        perfil.telefone = "(11) 2711-1835"
        perfil.endereco = "Endereco Original, 10"
        perfil.save()

        foto_atualizada = SimpleUploadedFile(
            "foto_atualizada.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )

        response = self.client.post(
            reverse("usuarios:meu-perfil-update"),
            data={
                "action": "update_photo",
                "foto_perfil": foto_atualizada,
            },
        )
        self.assertRedirects(
            response,
            reverse("usuarios:meu-perfil-update"),
            fetch_redirect_response=False,
        )

        self.common_user.refresh_from_db()
        perfil.refresh_from_db()

        self.assertEqual(self.common_user.first_name, "NomeOriginal")
        self.assertEqual(self.common_user.last_name, "SobrenomeOriginal")
        self.assertEqual(self.common_user.email, "original@tjsp.jus.br")
        self.assertEqual(perfil.email_pessoal, "original.pessoal@example.com")
        self.assertEqual(perfil.telefone, "(11) 2711-1835")
        self.assertEqual(perfil.endereco, "Endereco Original, 10")
        self.assertTrue(perfil.foto_perfil.name.endswith(".gif"))

    def test_user_can_update_only_profile_photo_asynchronously(self):
        self.client.login(username=self.common_user.username, password=self.password)

        self.common_user.first_name = "NomeAsync"
        self.common_user.last_name = "SobrenomeAsync"
        self.common_user.email = "nome.async@tjsp.jus.br"
        self.common_user.save(update_fields=["first_name", "last_name", "email"])

        perfil = UsuarioPerfil.objects.get(user=self.common_user)
        perfil.email_pessoal = "async.pessoal@example.com"
        perfil.telefone = "(11) 2711-1835"
        perfil.endereco = "Endereco Async, 20"
        perfil.save()

        foto_atualizada = SimpleUploadedFile(
            "foto_async.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )

        response = self.client.post(
            reverse("usuarios:meu-perfil-update"),
            data={
                "action": "update_photo",
                "foto_perfil": foto_atualizada,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload.get("ok"))
        self.assertIn("foto_url", payload)
        self.assertIn("filename", payload)

        self.common_user.refresh_from_db()
        perfil.refresh_from_db()

        self.assertEqual(self.common_user.first_name, "NomeAsync")
        self.assertEqual(self.common_user.last_name, "SobrenomeAsync")
        self.assertEqual(self.common_user.email, "nome.async@tjsp.jus.br")
        self.assertEqual(perfil.email_pessoal, "async.pessoal@example.com")
        self.assertEqual(perfil.telefone, "(11) 2711-1835")
        self.assertEqual(perfil.endereco, "Endereco Async, 20")
        self.assertTrue(perfil.foto_perfil.name.endswith(".gif"))

    def test_user_can_clear_profile_photo_asynchronously(self):
        self.client.login(username=self.common_user.username, password=self.password)

        perfil = UsuarioPerfil.objects.get(user=self.common_user)
        perfil.foto_perfil = SimpleUploadedFile(
            "foto_existente.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00"
                b"\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01"
                b"\x00;"
            ),
            content_type="image/gif",
        )
        perfil.save()

        response = self.client.post(
            reverse("usuarios:meu-perfil-update"),
            data={
                "action": "update_photo",
                "foto_perfil-clear": "on",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload.get("ok"))
        self.assertTrue(payload.get("cleared"))
        self.assertEqual(payload.get("foto_url"), "")

        perfil.refresh_from_db()
        self.assertFalse(bool(perfil.foto_perfil))

import re
from datetime import date

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.cargos.models import Cargo, CargoFuncionario
from apps.core.models import ParametroSistema
from apps.core.user_display import format_cargo_display_name
from apps.usuarios.models import UsuarioPerfil

from .models import UnidadeAdministrativa, UnidadeFuncionario
from .services import resolver_gestor_unidade


class UnidadeCrudTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.password = "senha-forte-123"
        self.admin_user = user_model.objects.create_superuser(
            username="admin_unidades",
            password=self.password,
            email="admin.unidades@example.com",
        )
        self.funcionario_1 = user_model.objects.create_user(
            username="func_unidade_1",
            password=self.password,
            first_name="Funcionario",
            last_name="Um",
        )
        self.funcionario_2 = user_model.objects.create_user(
            username="func_unidade_2",
            password=self.password,
            first_name="Funcionario",
            last_name="Dois",
        )
        self.unidade_superior = UnidadeAdministrativa.objects.create(
            descricao="SGP BASE - Secretaria de Gestão de Pessoas",
            sigla="SGPBASE",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP,
            lotacao_data_inicial=timezone.localdate(),
            unidade_vinculada=None,
            ativo=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        self.client.login(username=self.admin_user.username, password=self.password)
        parametro = ParametroSistema.get_solo()
        parametro.listagens_linhas_por_pagina = 200
        parametro.save(update_fields=["listagens_linhas_por_pagina"])

    def _create_unidade(self, *, descricao: str, sigla: str, **kwargs) -> UnidadeAdministrativa:
        defaults = {
            "grupo": UnidadeAdministrativa.GrupoChoices.SGP_1,
            "lotacao_data_inicial": timezone.localdate(),
            "unidade_vinculada": self.unidade_superior,
            "codigo_integracao": f"COD-{sigla}",
            "ativo": True,
            "criado_por": self.admin_user,
            "alterado_por": self.admin_user,
            "vigencia_inicio": timezone.localdate(),
        }
        defaults.update(kwargs)
        return UnidadeAdministrativa.objects.create(
            descricao=descricao,
            sigla=sigla,
            **defaults,
        )

    def test_pages_load_for_superuser(self):
        unidade = self._create_unidade(descricao="Departamento de Governanca", sigla="DGOV")
        routes = [
            reverse("unidades:unidade-list"),
            reverse("unidades:unidade-create"),
            reverse("unidades:unidade-detail", kwargs={"pk": unidade.pk}),
            reverse("unidades:unidade-update", kwargs={"pk": unidade.pk}),
        ]
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)

    def test_dashboard_aplica_paginacao_nos_cards_com_cinco_registros(self):
        user_model = get_user_model()
        for index in range(1, 7):
            unidade = self._create_unidade(
                descricao=f"Unidade Dashboard {index}",
                sigla=f"UD{index:03d}",
                grupo=UnidadeAdministrativa.GrupoChoices.SGP_1,
            )
            funcionario = user_model.objects.create_user(
                username=f"func_dash_unidade_{index}",
                password=self.password,
                first_name="Func",
                last_name=f"Dash {index}",
            )
            UnidadeFuncionario.objects.create(unidade=unidade, funcionario=funcionario)

        cache.delete(f"unidades:dashboard:u{self.admin_user.pk}")
        response = self.client.get(reverse("unidades:unidade-dashboard"))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        matches = re.findall(
            r'class="[^"]*js-unidades-dashboard-card-paginated[^"]*" data-page-size="5"',
            html,
        )
        self.assertEqual(len(matches), 4)
        self.assertContains(response, "data-page-size=\"5\"")
        self.assertEqual(len(response.context["vinculacoes_recentes"]), 6)

    def test_list_view_hides_inactive_units_by_default(self):
        ativa = self._create_unidade(descricao="Unidade Ativa Status Teste", sigla="ATIV")
        inativa = self._create_unidade(descricao="Unidade Inativa Status Teste", sigla="INAT", ativo=False)

        response = self.client.get(reverse("unidades:unidade-list") + "?q=Status Teste")

        self.assertEqual(response.status_code, 200)
        descricoes = [u.descricao for u in response.context["unidades"]]
        self.assertIn(ativa.descricao, descricoes)
        self.assertNotIn(inativa.descricao, descricoes)

    def test_list_view_shows_inactive_units_with_status_inactive(self):
        ativa = self._create_unidade(descricao="Unidade Ativa Status Teste", sigla="ATIV")
        inativa = self._create_unidade(descricao="Unidade Inativa Status Teste", sigla="INAT", ativo=False)

        response = self.client.get(reverse("unidades:unidade-list") + "?status=inactive&q=Status Teste")

        self.assertEqual(response.status_code, 200)
        descricoes = [u.descricao for u in response.context["unidades"]]
        self.assertNotIn(ativa.descricao, descricoes)
        self.assertIn(inativa.descricao, descricoes)

    def test_list_view_shows_all_units_with_status_all(self):
        ativa = self._create_unidade(descricao="Unidade Ativa Status Teste", sigla="ATIV")
        inativa = self._create_unidade(descricao="Unidade Inativa Status Teste", sigla="INAT", ativo=False)

        response = self.client.get(reverse("unidades:unidade-list") + "?status=all&q=Status Teste")

        self.assertEqual(response.status_code, 200)
        descricoes = [u.descricao for u in response.context["unidades"]]
        self.assertIn(ativa.descricao, descricoes)
        self.assertIn(inativa.descricao, descricoes)

    def test_toggle_status_endpoint_switches_unidade_state(self):
        unidade = self._create_unidade(descricao="Secretaria de Planejamento", sigla="SPLAN")

        response = self.client.post(
            reverse("unidades:unidade-toggle-status", kwargs={"pk": unidade.pk}),
            data={"next": reverse("unidades:unidade-list")},
        )
        self.assertEqual(response.status_code, 302)
        unidade.refresh_from_db()
        self.assertFalse(unidade.ativo)

        response = self.client.post(
            reverse("unidades:unidade-toggle-status", kwargs={"pk": unidade.pk}),
            data={"next": reverse("unidades:unidade-list")},
        )
        self.assertEqual(response.status_code, 302)
        unidade.refresh_from_db()
        self.assertTrue(unidade.ativo)

    def test_create_unidade_sets_auditoria_e_vigencia(self):
        response = self.client.post(
            reverse("unidades:unidade-create"),
            data={
                "descricao": "Secretaria de Pessoas",
                "sigla": "SGP",
                "grupo": UnidadeAdministrativa.GrupoChoices.SGP,
                "lotacao_data_inicial": "2026-01-01",
                "lotacao_data_final": "",
                "unidade_vinculada": self.unidade_superior.pk,
                "telefone": "(11) 2711-1835",
                "ramal": "123456",
                "email_unidade": "secretaria.pessoas@tjsp.jus.br",
                "codigo_integracao": "UNID-EXT-001",
                "ativo": "on",
            },
        )
        self.assertEqual(response.status_code, 302)

        unidade = UnidadeAdministrativa.objects.get(descricao="Secretaria de Pessoas")
        self.assertEqual(unidade.criado_por, self.admin_user)
        self.assertEqual(unidade.alterado_por, self.admin_user)
        self.assertEqual(unidade.sigla, "SGP")
        self.assertEqual(unidade.grupo, UnidadeAdministrativa.GrupoChoices.SGP)
        self.assertEqual(str(unidade.lotacao_data_inicial), "2026-01-01")
        self.assertEqual(unidade.telefone, "(11) 2711-1835")
        self.assertEqual(unidade.ramal, "123456")
        self.assertEqual(unidade.email_unidade, "secretaria.pessoas@tjsp.jus.br")
        self.assertEqual(unidade.unidade_vinculada, self.unidade_superior)
        self.assertEqual(unidade.codigo_integracao, "UNID-EXT-001")
        self.assertEqual(unidade.vigencia_inicio, timezone.localdate())
        self.assertIsNone(unidade.vigencia_fim)
        self.assertIsNone(unidade.encerrado_por)
        self.assertIsNone(unidade.encerrado_em)
        self.assertEqual(UnidadeFuncionario.objects.filter(unidade=unidade).count(), 0)

    def test_create_unidade_requires_mandatory_fields(self):
        response = self.client.post(
            reverse("unidades:unidade-create"),
            data={
                "ativo": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Informe a descrição da unidade administrativa.")
        self.assertContains(response, "Informe a sigla da unidade.")
        self.assertContains(response, "Selecione o grupo da unidade.")
        self.assertContains(response, "Informe a data inicial da lotação.")
        self.assertContains(response, "Selecione a unidade vinculada.")
        self.assertContains(response, "Informe o código de integração da unidade.")

    def test_form_exibe_orientacao_de_vinculos_no_cadastro_de_usuarios(self):
        response = self.client.get(reverse("unidades:unidade-create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A vinculação de funcionários às unidades")
        self.assertContains(response, "Cadastro Corporativo de Usuários")
        self.assertNotContains(response, "Funcionario Um (func_unidade_1)")

    def test_inactivate_unidade_sets_end_fields(self):
        unidade = self._create_unidade(descricao="Nucleo de Apoio", sigla="NAP")
        UnidadeFuncionario.objects.create(unidade=unidade, funcionario=self.funcionario_1)

        response = self.client.post(
            reverse("unidades:unidade-update", kwargs={"pk": unidade.pk}),
            data={
                "descricao": unidade.descricao,
                "sigla": unidade.sigla,
                "grupo": unidade.grupo,
                "lotacao_data_inicial": unidade.lotacao_data_inicial.strftime("%Y-%m-%d"),
                "lotacao_data_final": "",
                "unidade_vinculada": self.unidade_superior.pk,
                "telefone": "",
                "ramal": "",
                "email_unidade": "",
                "codigo_integracao": unidade.codigo_integracao,
            },
        )
        self.assertEqual(response.status_code, 302)

        unidade.refresh_from_db()
        self.assertFalse(unidade.ativo)
        self.assertEqual(unidade.encerrado_por, self.admin_user)
        self.assertIsNotNone(unidade.encerrado_em)
        self.assertEqual(unidade.vigencia_fim, timezone.localdate())

    def test_reactivate_unidade_clears_end_fields(self):
        unidade = self._create_unidade(
            descricao="Gabinete de Apoio Tecnico",
            sigla="GAT",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_2,
            lotacao_data_inicial=timezone.localdate(),
            lotacao_data_final=timezone.localdate(),
            ativo=False,
            encerrado_por=self.admin_user,
            encerrado_em=timezone.now(),
            vigencia_fim=timezone.localdate(),
        )
        UnidadeFuncionario.objects.create(unidade=unidade, funcionario=self.funcionario_1)
        UnidadeFuncionario.objects.create(unidade=unidade, funcionario=self.funcionario_2)

        response = self.client.post(
            reverse("unidades:unidade-update", kwargs={"pk": unidade.pk}),
            data={
                "descricao": unidade.descricao,
                "sigla": unidade.sigla,
                "grupo": unidade.grupo,
                "lotacao_data_inicial": unidade.lotacao_data_inicial.strftime("%Y-%m-%d"),
                "lotacao_data_final": unidade.lotacao_data_final.strftime("%Y-%m-%d"),
                "unidade_vinculada": self.unidade_superior.pk,
                "telefone": "",
                "ramal": "",
                "email_unidade": "",
                "codigo_integracao": unidade.codigo_integracao,
                "ativo": "on",
            },
        )
        self.assertEqual(response.status_code, 302)

        unidade.refresh_from_db()
        self.assertTrue(unidade.ativo)
        self.assertIsNone(unidade.encerrado_por)
        self.assertIsNone(unidade.encerrado_em)
        self.assertIsNone(unidade.vigencia_fim)

    def test_db_enforces_single_unidade_per_funcionario(self):
        unidade_1 = self._create_unidade(descricao="Assessoria Institucional", sigla="AINS")
        unidade_2 = self._create_unidade(descricao="Assessoria Juridica", sigla="AJUR")
        UnidadeFuncionario.objects.create(unidade=unidade_1, funcionario=self.funcionario_2)

        with self.assertRaises(IntegrityError):
            UnidadeFuncionario.objects.create(unidade=unidade_2, funcionario=self.funcionario_2)

    def test_update_unidade_with_same_funcionario_does_not_raise_conflict(self):
        unidade = self._create_unidade(descricao="Coordenadoria de Projetos", sigla="CPROJ")
        UnidadeFuncionario.objects.create(unidade=unidade, funcionario=self.funcionario_1)

        response = self.client.post(
            reverse("unidades:unidade-update", kwargs={"pk": unidade.pk}),
            data={
                "descricao": unidade.descricao,
                "sigla": unidade.sigla,
                "grupo": unidade.grupo,
                "lotacao_data_inicial": unidade.lotacao_data_inicial.strftime("%Y-%m-%d"),
                "lotacao_data_final": "",
                "unidade_vinculada": self.unidade_superior.pk,
                "telefone": "",
                "ramal": "",
                "email_unidade": "",
                "codigo_integracao": unidade.codigo_integracao,
                "ativo": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(UnidadeFuncionario.objects.filter(unidade=unidade).count(), 1)

    def test_list_shows_modal_with_funcionarios_data(self):
        unidade = self._create_unidade(descricao="Coordenadoria de Pessoas", sigla="CPES")
        UnidadeFuncionario.objects.create(unidade=unidade, funcionario=self.funcionario_1)

        perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.funcionario_1)
        perfil.matricula = "MAT-110397"
        perfil.save(update_fields=["matricula"])

        cargo = Cargo.objects.create(
            descricao="Analista de Pessoas",
            ativo=True,
            is_comissionado=False,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        CargoFuncionario.objects.create(cargo=cargo, funcionario=self.funcionario_1)

        response = self.client.get(reverse("unidades:unidade-list") + "?q=CPES")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lista de Unidades Administrativas")
        self.assertContains(response, f'data-modal-id="funcionariosUnidadeModal{unidade.pk}"', html=False)
        self.assertContains(response, "MAT-110397")
        self.assertContains(response, "Funcionario Um")
        self.assertContains(response, format_cargo_display_name(cargo.descricao))
        self.assertContains(response, "js-page-first")


class UnidadeGestorServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.password = "senha-forte-123"
        self.admin_user = user_model.objects.create_superuser(
            username="admin_unidades_gestor",
            password=self.password,
            email="admin.unidades.gestor@example.com",
        )
        self.unidade = UnidadeAdministrativa.objects.create(
            descricao="SGP 3 - Unidade Gestora",
            sigla="SGP3GESTOR",
            grupo=UnidadeAdministrativa.GrupoChoices.SGP_3,
            lotacao_data_inicial=timezone.localdate(),
            unidade_vinculada=None,
            ativo=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        self.cargo_secretario = Cargo.objects.create(
            descricao="Secretário (Teste Gestor Unidade)",
            is_comissionado=True,
            is_comando=True,
            ativo=True,
            vigencia_inicio=timezone.localdate(),
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
        )
        self.cargo_diretor = Cargo.objects.create(
            descricao="Diretor (Teste Gestor Unidade)",
            is_comissionado=True,
            is_comando=True,
            cargo_pai=self.cargo_secretario,
            ativo=True,
            vigencia_inicio=timezone.localdate(),
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
        )
        self.cargo_coordenador = Cargo.objects.create(
            descricao="Coordenador (Teste Gestor Unidade)",
            is_comissionado=True,
            is_comando=True,
            cargo_pai=self.cargo_diretor,
            ativo=True,
            vigencia_inicio=timezone.localdate(),
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
        )

    def _novo_usuario(self, username: str, nascimento: str):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            username=username,
            password=self.password,
            first_name=username.capitalize(),
            last_name="Teste",
        )
        perfil, _ = UsuarioPerfil.objects.get_or_create(user=user)
        perfil.data_nascimento = date.fromisoformat(nascimento)
        perfil.save(update_fields=["data_nascimento"])
        return user

    def test_resolve_gestor_da_unidade_pelo_maior_cargo_em_comissao(self):
        diretor = self._novo_usuario("diretor_unidade", "1980-01-01")
        coordenador = self._novo_usuario("coordenador_unidade", "1975-01-01")

        UnidadeFuncionario.objects.create(unidade=self.unidade, funcionario=coordenador)
        UnidadeFuncionario.objects.create(unidade=self.unidade, funcionario=diretor)
        CargoFuncionario.objects.create(cargo=self.cargo_coordenador, funcionario=coordenador)
        CargoFuncionario.objects.create(cargo=self.cargo_diretor, funcionario=diretor)

        gestor = resolver_gestor_unidade(self.unidade)
        self.assertEqual(gestor, diretor)

    def test_resolve_gestor_desempata_por_antiguidade_na_unidade_e_idade(self):
        coordenador_antigo = self._novo_usuario("coord_antigo", "1985-02-01")
        coordenador_recente = self._novo_usuario("coord_recente", "1970-03-01")

        vinculo_antigo = UnidadeFuncionario.objects.create(unidade=self.unidade, funcionario=coordenador_antigo)
        vinculo_recente = UnidadeFuncionario.objects.create(unidade=self.unidade, funcionario=coordenador_recente)
        CargoFuncionario.objects.create(cargo=self.cargo_coordenador, funcionario=coordenador_antigo)
        CargoFuncionario.objects.create(cargo=self.cargo_coordenador, funcionario=coordenador_recente)

        gestor = resolver_gestor_unidade(self.unidade)
        self.assertEqual(gestor, coordenador_recente)

        timestamp_igual = timezone.now()
        UnidadeFuncionario.objects.filter(pk__in=[vinculo_antigo.pk, vinculo_recente.pk]).update(criado_em=timestamp_igual)
        gestor = resolver_gestor_unidade(self.unidade)
        self.assertEqual(gestor, coordenador_recente)

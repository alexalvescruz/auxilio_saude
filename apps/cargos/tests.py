from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Cargo, CargoFuncionario


class CargoCrudTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.password = "senha-forte-123"
        self.admin_user = user_model.objects.create_superuser(
            username="admin_cargos",
            password=self.password,
            email="admin@example.com",
        )
        self.funcionario_1 = user_model.objects.create_user(
            username="funcionario_1",
            password=self.password,
            first_name="Funcionario",
            last_name="Um",
        )
        self.funcionario_2 = user_model.objects.create_user(
            username="funcionario_2",
            password=self.password,
            first_name="Funcionario",
            last_name="Dois",
        )
        self.client.login(username=self.admin_user.username, password=self.password)

    def test_pages_load_for_superuser(self):
        cargo = Cargo.objects.create(
            descricao="Coordenador de Projetos",
            ativo=True,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )

        routes = [
            reverse("cargos:cargo-list"),
            reverse("cargos:cargo-create"),
            reverse("cargos:cargo-detail", kwargs={"pk": cargo.pk}),
            reverse("cargos:cargo-update", kwargs={"pk": cargo.pk}),
        ]
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)

    def test_toggle_status_endpoint_switches_cargo_state(self):
        cargo = Cargo.objects.create(
            descricao="Gestor de Mudancas",
            ativo=True,
            is_comissionado=False,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )

        response = self.client.post(
            reverse("cargos:cargo-toggle-status", kwargs={"pk": cargo.pk}),
            data={"next": reverse("cargos:cargo-list")},
        )
        self.assertEqual(response.status_code, 302)
        cargo.refresh_from_db()
        self.assertFalse(cargo.ativo)

        response = self.client.post(
            reverse("cargos:cargo-toggle-status", kwargs={"pk": cargo.pk}),
            data={"next": reverse("cargos:cargo-list")},
        )
        self.assertEqual(response.status_code, 302)
        cargo.refresh_from_db()
        self.assertTrue(cargo.ativo)

    def test_create_cargo_sets_auditoria_e_vigencia(self):
        response = self.client.post(
            reverse("cargos:cargo-create"),
            data={
                "descricao": "Analista de Governanca",
                "codigo_integracao": "CARGO-EXT-001",
                "is_comissionado": "on",
                "ativo": "on",
            },
        )
        self.assertEqual(response.status_code, 302)

        cargo = Cargo.objects.get(descricao="ANALISTA DE GOVERNANCA")
        self.assertEqual(cargo.descricao, "ANALISTA DE GOVERNANCA")
        self.assertEqual(cargo.criado_por, self.admin_user)
        self.assertEqual(cargo.alterado_por, self.admin_user)
        self.assertEqual(cargo.codigo_integracao, "CARGO-EXT-001")
        self.assertEqual(cargo.vigencia_inicio, timezone.localdate())
        self.assertIsNone(cargo.vigencia_fim)
        self.assertIsNone(cargo.encerrado_por)
        self.assertIsNone(cargo.encerrado_em)
        self.assertEqual(CargoFuncionario.objects.filter(cargo=cargo).count(), 0)

    def test_model_normaliza_descricao_para_maiusculas(self):
        cargo = Cargo.objects.create(
            descricao="  Gestor   de  Mudancas  ",
            ativo=True,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        self.assertEqual(cargo.descricao, "GESTOR DE MUDANCAS")

    def test_create_cargo_requires_descricao(self):
        response = self.client.post(
            reverse("cargos:cargo-create"),
            data={
                "codigo_integracao": "CARGO-SEM-DESC",
                "ativo": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Informe a descrição do cargo.")

    def test_form_exibe_orientacao_de_vinculos_no_cadastro_de_usuarios(self):
        response = self.client.get(reverse("cargos:cargo-create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A vinculação de funcionários aos cargos")
        self.assertContains(response, "Cadastro Corporativo de Usuários")
        self.assertNotContains(response, "Funcionario Um (funcionario_1)")

    def test_create_form_alinha_botoes_a_direita_e_exibe_salvar_cargo(self):
        response = self.client.get(reverse("cargos:cargo-create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="card-footer d-flex align-items-center flex-wrap"')
        self.assertContains(response, 'class="ml-auto d-flex align-items-center justify-content-end flex-wrap"')
        self.assertContains(response, '<i class="fas fa-arrow-left mr-1"></i>Voltar', html=False)
        self.assertContains(response, '<i class="fas fa-save mr-1"></i>Salvar cargo', html=False)

    def test_inactivate_cargo_sets_end_fields(self):
        cargo = Cargo.objects.create(
            descricao="Assistente Administrativo",
            ativo=True,
            is_comissionado=False,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        CargoFuncionario.objects.create(cargo=cargo, funcionario=self.funcionario_1)

        response = self.client.post(
            reverse("cargos:cargo-update", kwargs={"pk": cargo.pk}),
            data={
                "descricao": cargo.descricao,
                "is_comissionado": "",
            },
        )
        self.assertEqual(response.status_code, 302)

        cargo.refresh_from_db()
        self.assertFalse(cargo.ativo)
        self.assertEqual(cargo.encerrado_por, self.admin_user)
        self.assertIsNotNone(cargo.encerrado_em)
        self.assertEqual(cargo.vigencia_fim, timezone.localdate())

    def test_reactivate_cargo_clears_end_fields(self):
        cargo = Cargo.objects.create(
            descricao="Supervisor de Unidade",
            ativo=False,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            encerrado_por=self.admin_user,
            encerrado_em=timezone.now(),
            vigencia_inicio=timezone.localdate(),
            vigencia_fim=timezone.localdate(),
        )
        CargoFuncionario.objects.create(cargo=cargo, funcionario=self.funcionario_1)
        CargoFuncionario.objects.create(cargo=cargo, funcionario=self.funcionario_2)

        response = self.client.post(
            reverse("cargos:cargo-update", kwargs={"pk": cargo.pk}),
            data={
                "descricao": cargo.descricao,
                "is_comissionado": "on",
                "ativo": "on",
            },
        )
        self.assertEqual(response.status_code, 302)

        cargo.refresh_from_db()
        self.assertTrue(cargo.ativo)
        self.assertIsNone(cargo.encerrado_por)
        self.assertIsNone(cargo.encerrado_em)
        self.assertIsNone(cargo.vigencia_fim)

    def test_db_enforces_single_cargo_per_funcionario(self):
        cargo_1 = Cargo.objects.create(
            descricao="Gestor Regional",
            ativo=True,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        cargo_2 = Cargo.objects.create(
            descricao="Gestor Setorial",
            ativo=True,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        CargoFuncionario.objects.create(cargo=cargo_1, funcionario=self.funcionario_2)

        with self.assertRaises(IntegrityError):
            CargoFuncionario.objects.create(cargo=cargo_2, funcionario=self.funcionario_2)

    def test_update_cargo_with_same_funcionario_does_not_raise_conflict(self):
        cargo = Cargo.objects.create(
            descricao="Coordenador de Gabinete",
            ativo=True,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        CargoFuncionario.objects.create(cargo=cargo, funcionario=self.funcionario_1)

        response = self.client.post(
            reverse("cargos:cargo-update", kwargs={"pk": cargo.pk}),
            data={
                "descricao": cargo.descricao,
                "is_comissionado": "on",
                "ativo": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(CargoFuncionario.objects.filter(cargo=cargo).count(), 1)

    def test_cargo_dashboard_cards_usam_paginacao_padrao(self):
        cargo_ativo = Cargo.objects.create(
            descricao="Especialista de Governanca",
            ativo=True,
            is_comissionado=True,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            vigencia_inicio=timezone.localdate(),
        )
        cargo_inativo = Cargo.objects.create(
            descricao="Assistente de Projetos",
            ativo=False,
            is_comissionado=False,
            criado_por=self.admin_user,
            alterado_por=self.admin_user,
            encerrado_por=self.admin_user,
            encerrado_em=timezone.now(),
            vigencia_inicio=timezone.localdate(),
            vigencia_fim=timezone.localdate(),
        )
        CargoFuncionario.objects.create(cargo=cargo_ativo, funcionario=self.funcionario_1)
        CargoFuncionario.objects.create(cargo=cargo_inativo, funcionario=self.funcionario_2)

        response = self.client.get(reverse("cargos:cargo-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "js-cargos-dashboard-card-paginated")
        self.assertContains(response, "js-cargos-dashboard-card-row")
        self.assertContains(response, "js-cargos-dashboard-card-pager")
        self.assertContains(response, 'class="col-lg-6 col-12"', count=4)
        self.assertContains(response, "js-cargos-dashboard-overview-card")
        self.assertContains(response, '<th class="text-left">Indicador</th>', html=True)
        self.assertContains(response, 'aria-label="Paginação de cargos por tipo"')
        self.assertContains(response, 'aria-label="Paginação de indicadores institucionais"')
        self.assertContains(response, 'aria-label="Paginação de top cargos vinculados"')
        self.assertContains(response, 'aria-label="Paginação de vínculos recentes"')
        self.assertContains(response, 'document.querySelectorAll(".js-cargos-dashboard-overview-card")')
        self.assertContains(response, 'document.querySelectorAll(".js-cargos-dashboard-card-paginated")')
        self.assertContains(response, 'card.querySelectorAll(".js-cargos-dashboard-card-row")')

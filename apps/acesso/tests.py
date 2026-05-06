from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.core.models import ParametroSistema

from .views import mask_email


class AcessoViewsTests(TestCase):
    def setUp(self):
        parametro = ParametroSistema.get_solo()
        parametro.listagens_linhas_por_pagina = 50
        parametro.save()

        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="operador",
            password="senha-forte-123",
        )
        self.user_with_perm = user_model.objects.create_user(
            username="gestor",
            password="senha-forte-123",
        )
        self.user_view_only = user_model.objects.create_user(
            username="auditor_view",
            password="senha-forte-123",
        )
        self.user_change = user_model.objects.create_user(
            username="auditor_change",
            password="senha-forte-123",
        )
        self.user_add_group = user_model.objects.create_user(
            username="gestor_add_group",
            password="senha-forte-123",
        )
        self.target_user = user_model.objects.create_user(
            username="usuario_alvo",
            password="senha-forte-123",
            email="usuario.alvo@institucional.gov.br",
        )
        view_group = Permission.objects.get(codename="view_group")
        add_group = Permission.objects.get(codename="add_group")
        view_user = Permission.objects.get(codename="view_user")
        change_user = Permission.objects.get(codename="change_user")
        self.user_with_perm.user_permissions.add(view_group)
        self.user_view_only.user_permissions.add(view_user)
        self.user_change.user_permissions.add(view_user, change_user)
        self.user_add_group.user_permissions.add(add_group, view_group)

    def test_home_requires_login(self):
        response = self.client.get(reverse("acesso:home"))
        self.assertEqual(response.status_code, 302)

    def test_group_list_forbidden_without_permission(self):
        self.client.login(username="operador", password="senha-forte-123")
        response = self.client.get(reverse("acesso:group-list"))
        self.assertEqual(response.status_code, 403)

    def test_group_list_allowed_with_permission(self):
        self.client.login(username="gestor", password="senha-forte-123")
        response = self.client.get(reverse("acesso:group-list"))
        self.assertEqual(response.status_code, 200)

    def test_group_export_csv_forbidden_without_permission(self):
        self.client.login(username="operador", password="senha-forte-123")
        response = self.client.get(reverse("acesso:group-export-csv"))
        self.assertEqual(response.status_code, 403)

    def test_group_export_csv_applies_filter_and_returns_attachment(self):
        Group.objects.create(name="GRUPO ALFA")
        Group.objects.create(name="GRUPO BETA")
        self.client.login(username="gestor", password="senha-forte-123")
        response = self.client.get(reverse("acesso:group-export-csv"), {"q": "ALFA"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment; filename=", response["Content-Disposition"])
        content = response.content.decode("utf-8-sig")
        self.assertIn("Grupo;Total de permissões", content)
        self.assertIn("GRUPO ALFA", content)
        self.assertNotIn("GRUPO BETA", content)

    def test_user_list_forbidden_without_permission(self):
        self.client.login(username="operador", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-list"))
        self.assertEqual(response.status_code, 403)

    def test_user_export_csv_forbidden_without_permission(self):
        self.client.login(username="operador", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-export-csv"))
        self.assertEqual(response.status_code, 403)

    def test_user_export_csv_applies_filter_and_masks_email_for_view_only(self):
        other_user = get_user_model().objects.create_user(
            username="outro_usuario",
            password="senha-forte-123",
            email="outro.usuario@institucional.gov.br",
        )
        self.client.login(username="auditor_view", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-export-csv"), {"q": self.target_user.username})

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment; filename=", response["Content-Disposition"])
        content = response.content.decode("utf-8-sig")
        self.assertIn("Usuario;Nome completo;E-mail;Status;Perfil;Grupos", content)
        self.assertIn(self.target_user.username, content)
        self.assertIn(mask_email(self.target_user.email), content)
        self.assertNotIn(self.target_user.email, content)
        self.assertNotIn(other_user.username, content)

    def test_user_list_masks_email_for_view_only_permission(self):
        self.client.login(username="auditor_view", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, mask_email(self.target_user.email))
        self.assertNotContains(response, self.target_user.email)

    def test_user_list_shows_full_email_for_change_permission(self):
        self.client.login(username="auditor_change", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.target_user.email)

    def test_user_list_uses_standard_status_combo_without_select2(self):
        self.client.login(username="auditor_view", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "js-no-select2")

    def test_user_detail_forbidden_without_permission(self):
        self.client.login(username="operador", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-detail", args=[self.target_user.pk]))
        self.assertEqual(response.status_code, 403)

    def test_user_detail_allowed_with_permission(self):
        self.client.login(username="auditor_view", password="senha-forte-123")
        response = self.client.get(reverse("acesso:user-detail", args=[self.target_user.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.target_user.username)

    def test_user_status_toggle_forbidden_without_change_permission(self):
        self.client.login(username="auditor_view", password="senha-forte-123")
        response = self.client.post(reverse("acesso:user-toggle-status", args=[self.target_user.pk]))
        self.assertEqual(response.status_code, 403)

    def test_user_status_toggle_allowed_with_change_permission(self):
        self.client.login(username="auditor_change", password="senha-forte-123")
        response = self.client.post(
            reverse("acesso:user-toggle-status", args=[self.target_user.pk]),
            data={"next": reverse("acesso:user-list")},
        )
        self.assertEqual(response.status_code, 302)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_active)

    def test_user_status_toggle_blocks_self_inactivation(self):
        self.client.login(username="auditor_change", password="senha-forte-123")
        response = self.client.post(reverse("acesso:user-toggle-status", args=[self.user_change.pk]))
        self.assertEqual(response.status_code, 302)
        self.user_change.refresh_from_db()
        self.assertTrue(self.user_change.is_active)

    def test_group_create_forbidden_without_permission(self):
        self.client.login(username="operador", password="senha-forte-123")
        response = self.client.get(reverse("acesso:group-create"))
        self.assertEqual(response.status_code, 403)

    def test_group_create_allowed_with_permission(self):
        self.client.login(username="gestor_add_group", password="senha-forte-123")
        response = self.client.post(
            reverse("acesso:group-create"),
            data={"name": "Grupo Teste CRUD"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Group.objects.filter(name="Grupo Teste CRUD").exists())

class BootstrapGruposCommandTests(TestCase):
    def test_bootstrap_grupos_creates_expected_groups(self):
        call_command("bootstrap_grupos")

        self.assertTrue(Group.objects.filter(name="Administradores Institucionais").exists())
        self.assertTrue(Group.objects.filter(name="Gestores de Acesso").exists())
        self.assertTrue(Group.objects.filter(name="Consulta Institucional").exists())

        gestores = Group.objects.get(name="Gestores de Acesso")
        permission_codenames = set(
            gestores.permissions.values_list("content_type__app_label", "codename")
        )
        self.assertIn(("auth", "view_group"), permission_codenames)
        self.assertIn(("auth", "change_group"), permission_codenames)
        self.assertIn(("auth", "view_user"), permission_codenames)
        self.assertIn(("auth", "change_user"), permission_codenames)
        self.assertIn(("auditoria", "view_auditevent"), permission_codenames)

    def test_bootstrap_grupos_is_idempotent(self):
        call_command("bootstrap_grupos")
        call_command("bootstrap_grupos")
        self.assertEqual(Group.objects.filter(name="Gestores de Acesso").count(), 1)

    def test_bootstrap_grupos_dry_run_does_not_write(self):
        out = StringIO()
        before_snapshot = {
            group.name: sorted(
                group.permissions.values_list("content_type__app_label", "codename")
            )
            for group in Group.objects.prefetch_related("permissions").all()
        }
        before_count = Group.objects.count()
        call_command("bootstrap_grupos", "--dry-run", stdout=out)
        after_snapshot = {
            group.name: sorted(
                group.permissions.values_list("content_type__app_label", "codename")
            )
            for group in Group.objects.prefetch_related("permissions").all()
        }
        self.assertEqual(Group.objects.count(), before_count)
        self.assertEqual(after_snapshot, before_snapshot)
        self.assertIn("Dry-run concluído", out.getvalue())


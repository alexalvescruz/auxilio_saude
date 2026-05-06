from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from apps.core.models import ParametroSistema

from .models import AuditEvent


class AuditoriaViewsTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.password = "senha-forte-123"
        self.user_sem_permissao = user_model.objects.create_user(
            username="usuario_sem_auditoria",
            password=self.password,
        )
        self.user_com_permissao = user_model.objects.create_user(
            username="usuario_com_auditoria",
            password=self.password,
        )
        view_permission = Permission.objects.get(codename="view_auditevent")
        self.user_com_permissao.user_permissions.add(view_permission)

        self.evento = AuditEvent.objects.create(
            modulo="usuarios",
            tela="usuario-update",
            acao=AuditEvent.AcaoChoices.UPDATE,
            status=AuditEvent.StatusChoices.SUCCESS,
            entidade_tipo="usuarios.usuarioperfil",
            entidade_id="1",
            entidade_label="Perfil de teste",
            actor_login="admin",
            actor_nome="Administrador",
        )

    def test_event_list_forbidden_without_permission(self):
        self.client.login(username=self.user_sem_permissao.username, password=self.password)
        response = self.client.get(reverse("auditoria:event-list"))
        self.assertEqual(response.status_code, 403)

    def test_dashboard_forbidden_without_permission(self):
        self.client.login(username=self.user_sem_permissao.username, password=self.password)
        response = self.client.get(reverse("auditoria:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_event_list_allowed_with_permission(self):
        self.client.login(username=self.user_com_permissao.username, password=self.password)
        response = self.client.get(reverse("auditoria:event-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Auditoria Corporativa")
        self.assertContains(response, "A listagem inicia vazia por padrão")
        self.assertNotContains(response, self.evento.entidade_tipo)

    def test_event_list_applies_filters_and_returns_results(self):
        self.client.login(username=self.user_com_permissao.username, password=self.password)
        response = self.client.get(
            reverse("auditoria:event-list"),
            data={"acao": AuditEvent.AcaoChoices.UPDATE},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.evento.entidade_tipo)

    def test_dashboard_allowed_with_permission(self):
        self.client.login(username=self.user_com_permissao.username, password=self.password)
        response = self.client.get(reverse("auditoria:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Painel de Auditoria")

    def test_event_detail_allowed_with_permission(self):
        self.client.login(username=self.user_com_permissao.username, password=self.password)
        response = self.client.get(reverse("auditoria:event-detail", args=[self.evento.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"Evento de Auditoria #{self.evento.pk}")


class AuditoriaSignalsTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.password = "senha-forte-123"
        self.user = user_model.objects.create_user(
            username="gestor_parametros",
            password=self.password,
        )
        change_permission = Permission.objects.get(codename="change_parametrosistema")
        self.user.user_permissions.add(change_permission)

    def test_parameter_update_generates_audit_event(self):
        parametro = ParametroSistema.get_solo()
        parametro.timeout_inatividade_minutos = 20
        parametro.save()
        parametro.refresh_from_db()
        AuditEvent.objects.all().delete()

        self.client.login(username=self.user.username, password=self.password)
        response = self.client.post(
            reverse("core:system-parameters"),
            data={
                "timeout_inatividade_minutos": 35,
                "listagens_linhas_por_pagina": parametro.listagens_linhas_por_pagina,
                "mensagens_auto_fechamento_segundos": parametro.mensagens_auto_fechamento_segundos,
                "usuarios_historico_alteracoes_senha_limite": parametro.usuarios_historico_alteracoes_senha_limite,
                "usuarios_sgp_sync_horario_execucao_diaria": (
                    parametro.usuarios_sgp_sync_horario_execucao_diaria.strftime("%H:%M")
                ),
            },
        )
        self.assertEqual(response.status_code, 302)

        evento = (
            AuditEvent.objects.filter(entidade_tipo="core.parametrosistema")
            .order_by("-created_at")
            .first()
        )
        self.assertIsNotNone(evento)
        self.assertIn(evento.acao, [AuditEvent.AcaoChoices.CREATE, AuditEvent.AcaoChoices.UPDATE])
        self.assertIn("timeout_inatividade_minutos", evento.changed_fields)

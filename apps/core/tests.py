from datetime import time
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.cache import cache
from django.core.checks import run_checks
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .auth_backends import (
    ADMIN_GROUP_NAME,
    ActiveDirectoryBackend,
    InstitutionalAdminBackend,
)
from .models import ParametroSistema
from .services.lifecycle import validar_consistencia_vigencia


class SmokeTests(TestCase):
    def setUp(self):
        self.password = "senha-forte-123"
        self.user = get_user_model().objects.create_user(
            username="smoke_user",
            password=self.password,
            email="smoke_user@tjsp.jus.br",
        )

    def test_login_page_loads(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Esqueci minha senha")

    def test_password_reset_page_loads(self):
        response = self.client.get(reverse("password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recuperação de senha")

    def test_password_reset_accepts_corporate_email(self):
        response = self.client.post(
            reverse("password_reset"),
            data={"email": "smoke_user@tjsp.jus.br"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("password_reset_done"), response.url)

    def test_password_reset_rejects_non_corporate_email(self):
        response = self.client.post(
            reverse("password_reset"),
            data={"email": "smoke_user@gmail.com"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Informe um e-mail corporativo válido.")

    def test_home_is_protected_for_anonymous_user(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_home_loads_for_authenticated_user(self):
        self.client.login(username=self.user.username, password=self.password)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)

    def test_logout_requires_post_and_logout_post_works(self):
        self.client.login(username=self.user.username, password=self.password)

        get_response = self.client.get(reverse("logout"))
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post(reverse("logout"))
        self.assertEqual(post_response.status_code, 302)
        self.assertIn(reverse("login"), post_response.url)

        home_response = self.client.get(reverse("core:home"))
        self.assertEqual(home_response.status_code, 302)
        self.assertIn(reverse("login"), home_response.url)

    def test_main_routes_do_not_return_404(self):
        routes = [
            reverse("login"),
            reverse("core:home"),
            reverse("core:health-ready"),
            reverse("acesso:home"),
            "/admin/",
        ]
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertNotEqual(response.status_code, 404)

    def test_health_ready_endpoint_returns_ok(self):
        response = self.client.get(reverse("core:health-ready"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["checks"]["database"], "ok")
        self.assertEqual(payload["checks"]["cache"], "ok")

    def test_session_timeout_uses_system_parameter(self):
        parametro = ParametroSistema.get_solo()
        parametro.timeout_inatividade_minutos = 7
        parametro.save()

        self.client.login(username=self.user.username, password=self.password)
        self.client.get(reverse("core:home"))

        expiry_age = self.client.session.get_expiry_age()
        self.assertLessEqual(expiry_age, 7 * 60)
        self.assertGreaterEqual(expiry_age, (7 * 60) - 5)

    def test_expired_session_redirects_to_login(self):
        self.client.login(username=self.user.username, password=self.password)
        session = self.client.session
        session.set_expiry(-1)
        session.save()

        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_home_displays_institutional_dashboard(self):
        self.client.login(username=self.user.username, password=self.password)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Usuários e acesso")
        self.assertContains(response, "Estrutura institucional")
        self.assertContains(response, "Últimos eventos de auditoria")
        self.assertNotContains(response, "Projetos em foco")
        self.assertNotContains(response, "Chamados em foco")

    def test_authenticated_layout_displays_footer_session_timer(self):
        self.client.login(username=self.user.username, password=self.password)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="sessionTimeoutTimer"')
        self.assertContains(response, "session-timeout-widget is-collapsed")

    def test_authenticated_layout_has_skip_link_and_main_landmark(self):
        self.client.login(username=self.user.username, password=self.password)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="sgp-skip-link"')
        self.assertContains(response, 'id="main-content"')

    def test_home_hides_restricted_menus_for_user_without_permissions(self):
        self.client.login(username=self.user.username, password=self.password)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Governança de Acesso")
        self.assertNotContains(response, "Estrutura de Cargos")
        self.assertNotContains(response, "Unidades Administrativas")
        self.assertNotContains(response, "Lista de Usuários")
        self.assertNotContains(response, "Novo Usuário")
        self.assertContains(response, "Meu perfil")
        self.assertContains(response, "Alterar senha")

    def test_home_shows_only_allowed_submenu_by_permission(self):
        add_unidade_perm = Permission.objects.get(
            content_type__app_label="unidades",
            codename="add_unidadeadministrativa",
        )
        self.user.user_permissions.add(add_unidade_perm)

        self.client.login(username=self.user.username, password=self.password)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unidades Administrativas")
        self.assertContains(response, "Nova Unidade")
        self.assertNotContains(response, "Cadastro de Unidades")

    def test_home_uses_cached_dashboard_payload_on_subsequent_requests(self):
        superuser = get_user_model().objects.create_superuser(
            username="smoke_home_cache_admin",
            password="senha-forte-123",
            email="smoke_home_cache_admin@tjsp.jus.br",
        )
        self.client.force_login(superuser)
        cache.clear()
        url = reverse("core:home")

        with CaptureQueriesContext(connection) as first_ctx:
            first_response = self.client.get(url)
        with CaptureQueriesContext(connection) as second_ctx:
            second_response = self.client.get(url)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertLess(len(second_ctx), len(first_ctx))
        self.assertLessEqual(len(second_ctx), 12)


class LifecycleRulesTests(TestCase):
    def test_ativo_nao_pode_ter_campos_de_encerramento(self):
        entidade = SimpleNamespace(
            ativo=True,
            vigencia_fim="2026-03-07",
            encerrado_por=object(),
            encerrado_em=object(),
        )

        with self.assertRaises(ValidationError):
            validar_consistencia_vigencia(entidade)


class SystemParametersTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.password = "senha-forte-123"
        self.user_sem_permissao = user_model.objects.create_user(
            username="sem_permissao_parametro",
            password=self.password,
        )
        self.user_com_permissao = user_model.objects.create_user(
            username="com_permissao_parametro",
            password=self.password,
        )
        change_permission = Permission.objects.get(codename="change_parametrosistema")
        self.user_com_permissao.user_permissions.add(change_permission)

    def test_system_parameters_forbidden_without_permission(self):
        self.client.login(username=self.user_sem_permissao.username, password=self.password)
        response = self.client.get(reverse("core:system-parameters"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Acesso negado", status_code=403)

    def test_csrf_failure_uses_custom_403_page(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.login(username=self.user_sem_permissao.username, password=self.password)
        response = csrf_client.post(reverse("logout"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Acesso negado", status_code=403)
        self.assertContains(response, "Detalhe técnico", status_code=403)

    def test_system_parameters_update_with_permission(self):
        self.client.login(username=self.user_com_permissao.username, password=self.password)
        response = self.client.post(
            reverse("core:system-parameters"),
            data={
                "timeout_inatividade_minutos": 45,
                "listagens_linhas_por_pagina": 6,
                "mensagens_auto_fechamento_segundos": 20,
                "usuarios_historico_alteracoes_senha_limite": 4,
                "usuarios_sgp_sync_horario_execucao_diaria": "10:00",
            },
        )
        self.assertEqual(response.status_code, 302)

        parametro = ParametroSistema.get_solo()
        self.assertEqual(parametro.timeout_inatividade_minutos, 45)
        self.assertEqual(parametro.listagens_linhas_por_pagina, 6)
        self.assertEqual(parametro.mensagens_auto_fechamento_segundos, 20)
        self.assertEqual(parametro.usuarios_historico_alteracoes_senha_limite, 4)
        self.assertEqual(parametro.usuarios_sgp_sync_horario_execucao_diaria, time(hour=10, minute=0))


class InstitutionalAdminBackendTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="backend_scope_user",
            password="senha-forte-123",
        )
        group, _ = Group.objects.get_or_create(name=ADMIN_GROUP_NAME)
        self.user.groups.add(group)
        self.backend = InstitutionalAdminBackend()

    def test_admin_full_access_uses_request_level_cache(self):
        with CaptureQueriesContext(connection) as first_ctx:
            self.assertTrue(self.backend._has_full_access(self.user))

        with CaptureQueriesContext(connection) as second_ctx:
            self.assertTrue(self.backend._has_full_access(self.user))

        self.assertGreaterEqual(len(first_ctx.captured_queries), 1)
        self.assertEqual(len(second_ctx.captured_queries), 0)

    def test_inativo_deve_ter_campos_de_encerramento(self):
        entidade = SimpleNamespace(
            ativo=False,
            vigencia_fim=None,
            encerrado_por=None,
            encerrado_em=None,
        )

        with self.assertRaises(ValidationError):
            validar_consistencia_vigencia(entidade)

    @override_settings(DEBUG=False)
    def test_not_found_uses_custom_404_page(self):
        response = self.client.get("/rota-inexistente-para-teste/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Página não encontrada", status_code=404)


class UiTemplateAuditCommandTests(TestCase):
    def test_auditar_padrao_ui_reporta_avisos(self):
        with TemporaryDirectory() as tmp_dir:
            sample_path = Path(tmp_dir) / "sample_warn.html"
            sample_path.write_text('<html><body><img src="/media/x.png"></body></html>', encoding="utf-8")
            out = StringIO()
            call_command("auditar_padrao_ui", "--paths", tmp_dir, stdout=out)
            output = out.getvalue()
            self.assertIn("avisos", output.lower())
            self.assertIn("img-sem-alt", output)

    def test_auditar_padrao_ui_fail_on_warning(self):
        with TemporaryDirectory() as tmp_dir:
            sample_path = Path(tmp_dir) / "sample_fail.html"
            sample_path.write_text('<html><body><button><i class="fas fa-search"></i></button></body></html>', encoding="utf-8")
            with self.assertRaises(CommandError):
                call_command("auditar_padrao_ui", "--paths", tmp_dir, "--fail-on-warning")

    def test_auditar_padrao_ui_sem_avisos(self):
        with TemporaryDirectory() as tmp_dir:
            sample_path = Path(tmp_dir) / "sample_ok.html"
            sample_path.write_text(
                """
                <html>
                  <body>
                    <div class="table-responsive">
                      <table class="table">
                        <tr><td>ok</td></tr>
                      </table>
                    </div>
                    <img src="/media/x.png" alt="imagem de exemplo">
                    <button aria-label="Pesquisar"><i class="fas fa-search"></i></button>
                  </body>
                </html>
                """,
                encoding="utf-8",
            )
            out = StringIO()
            call_command("auditar_padrao_ui", "--paths", tmp_dir, stdout=out)
            output = out.getvalue()
            self.assertIn("sem avisos", output.lower())


class EmailConfigurationChecksTests(TestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="",
        EMAIL_PORT=587,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
        EMAIL_USE_TLS=True,
        EMAIL_USE_SSL=False,
        DEFAULT_FROM_EMAIL="nao-responda@tjsp.jus.br",
    )
    def test_check_reporta_host_obrigatorio_para_smtp(self):
        issues = run_checks()
        self.assertTrue(any(issue.id == "core.E201" for issue in issues))

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="smtp.tjsp.jus.br",
        EMAIL_PORT=587,
        EMAIL_HOST_USER="usuario_smtp",
        EMAIL_HOST_PASSWORD="",
        EMAIL_USE_TLS=True,
        EMAIL_USE_SSL=False,
        DEFAULT_FROM_EMAIL="nao-responda@tjsp.jus.br",
    )
    def test_check_reporta_autenticacao_smtp_parcial(self):
        issues = run_checks()
        self.assertTrue(any(issue.id == "core.E204" for issue in issues))

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="smtp.tjsp.jus.br",
        EMAIL_PORT=587,
        EMAIL_HOST_USER="usuario_smtp",
        EMAIL_HOST_PASSWORD="senha",
        EMAIL_USE_TLS=False,
        EMAIL_USE_SSL=False,
        DEFAULT_FROM_EMAIL="nao-responda@tjsp.jus.br",
    )
    def test_check_alerta_quando_smtp_remoto_esta_sem_criptografia(self):
        issues = run_checks()
        self.assertTrue(any(issue.id == "core.W201" for issue in issues))


class TestarEmailCommandTests(TestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="nao-responda@tjsp.jus.br",
    )
    def test_testar_email_envia_mensagem_para_destinatario_informado(self):
        out = StringIO()
        call_command(
            "testar_email",
            "--to",
            "destinatario@tjsp.jus.br",
            stdout=out,
        )

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["destinatario@tjsp.jus.br"])
        self.assertEqual(mail.outbox[0].from_email, "nao-responda@tjsp.jus.br")
        self.assertIn("enviado com sucesso", out.getvalue().lower())

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="",
    )
    def test_testar_email_falha_sem_remetente_configurado(self):
        with self.assertRaises(CommandError):
            call_command(
                "testar_email",
                "--to",
                "destinatario@tjsp.jus.br",
            )


class ActiveDirectoryBackendTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()

    @override_settings(AD_AUTH_ENABLED=False)
    def test_returns_none_when_ad_is_disabled(self):
        backend = ActiveDirectoryBackend()
        self.assertIsNone(backend.authenticate(None, username="usuario", password="senha"))

    @override_settings(
        AD_AUTH_ENABLED=True,
        AD_SERVER_URI="ldaps://ad.tjsp.jus.br",
        AD_DOMAIN="tjsp.jus.br",
        AD_AUTO_CREATE_USER=True,
        AD_UPDATE_USER_FIELDS=True,
        AD_SEARCH_BASE_DN="DC=tjsp,DC=jus,DC=br",
    )
    @patch("apps.core.auth_backends.Connection")
    @patch("apps.core.auth_backends.Server")
    def test_creates_local_user_after_successful_ad_auth(self, server_mock, connection_ctor_mock):
        backend = ActiveDirectoryBackend()

        connection_instance = Mock()
        entry = Mock()
        entry.givenName = "Maria"
        entry.sn = "Silva"
        entry.mail = "maria.silva@tjsp.jus.br"
        connection_instance.entries = [entry]
        connection_ctor_mock.return_value = connection_instance

        user = backend.authenticate(None, username="maria.silva", password="senha-segura")

        self.assertIsNotNone(user)
        self.assertEqual(user.username, "maria.silva")
        self.assertEqual(user.first_name, "Maria")
        self.assertEqual(user.last_name, "Silva")
        self.assertEqual(user.email, "maria.silva@tjsp.jus.br")
        self.assertTrue(self.user_model.objects.filter(username="maria.silva").exists())
        connection_instance.unbind.assert_called_once()
        server_mock.assert_called_once()

    @override_settings(
        AD_AUTH_ENABLED=True,
        AD_SERVER_URI="ldaps://ad.tjsp.jus.br",
        AD_DOMAIN="tjsp.jus.br",
        AD_AUTO_CREATE_USER=False,
        AD_UPDATE_USER_FIELDS=True,
        AD_SEARCH_BASE_DN="DC=tjsp,DC=jus,DC=br",
    )
    @patch("apps.core.auth_backends.Connection")
    @patch("apps.core.auth_backends.Server")
    def test_does_not_create_user_when_disabled(self, _server_mock, connection_ctor_mock):
        backend = ActiveDirectoryBackend()
        connection_instance = Mock()
        connection_instance.entries = []
        connection_ctor_mock.return_value = connection_instance

        user = backend.authenticate(None, username="nao.existe", password="senha-segura")

        self.assertIsNone(user)
        self.assertFalse(self.user_model.objects.filter(username="nao.existe").exists())

    @override_settings(AD_AUTH_ENABLED=True)
    @patch("apps.core.auth_backends.Connection", None)
    def test_raises_when_dependency_missing(self):
        backend = ActiveDirectoryBackend()
        with self.assertRaises(ImproperlyConfigured):
            backend.authenticate(None, username="usuario", password="senha")

    @override_settings(AD_AUTH_ENABLED=True, AD_SERVER_URI="")
    def test_raises_when_server_uri_missing(self):
        backend = ActiveDirectoryBackend()
        with self.assertRaises(ImproperlyConfigured):
            backend.authenticate(None, username="usuario", password="senha")

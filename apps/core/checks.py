from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Warning, register

SMTP_EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
LOCAL_SMTP_HOSTS = {"localhost", "127.0.0.1", "::1"}


@register()
def check_email_configuration(app_configs, **kwargs):
    issues = []
    email_backend = str(getattr(settings, "EMAIL_BACKEND", "") or "").strip()
    email_host = str(getattr(settings, "EMAIL_HOST", "") or "").strip()
    default_from_email = str(getattr(settings, "DEFAULT_FROM_EMAIL", "") or "").strip()
    email_host_user = str(getattr(settings, "EMAIL_HOST_USER", "") or "").strip()
    email_host_password = str(getattr(settings, "EMAIL_HOST_PASSWORD", "") or "").strip()
    email_port = getattr(settings, "EMAIL_PORT", 0)
    email_use_tls = bool(getattr(settings, "EMAIL_USE_TLS", False))
    email_use_ssl = bool(getattr(settings, "EMAIL_USE_SSL", False))

    if email_backend == SMTP_EMAIL_BACKEND:
        if not email_host:
            issues.append(
                Error(
                    "EMAIL_HOST deve ser definido quando EMAIL_BACKEND usa SMTP.",
                    id="core.E201",
                )
            )
        if not isinstance(email_port, int) or email_port <= 0:
            issues.append(
                Error(
                    "EMAIL_PORT deve ser um inteiro positivo quando EMAIL_BACKEND usa SMTP.",
                    id="core.E202",
                )
            )
        if not default_from_email:
            issues.append(
                Error(
                    "DEFAULT_FROM_EMAIL deve ser definido para envio de e-mails via SMTP.",
                    id="core.E203",
                )
            )
        if bool(email_host_user) != bool(email_host_password):
            issues.append(
                Error(
                    "EMAIL_HOST_USER e EMAIL_HOST_PASSWORD devem ser informados juntos.",
                    id="core.E204",
                )
            )
        if email_use_tls and email_use_ssl:
            issues.append(
                Error(
                    "EMAIL_USE_TLS e EMAIL_USE_SSL não podem ser True ao mesmo tempo.",
                    id="core.E205",
                )
            )
        if not email_use_tls and not email_use_ssl and email_host.lower() not in LOCAL_SMTP_HOSTS:
            issues.append(
                Warning(
                    "SMTP remoto configurado sem TLS/SSL. Verifique se isso é intencional.",
                    id="core.W201",
                )
            )

    return issues

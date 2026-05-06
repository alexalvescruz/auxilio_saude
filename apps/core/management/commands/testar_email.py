from __future__ import annotations

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Envia um e-mail de teste usando a configuração atual do projeto."

    def add_arguments(self, parser):
        parser.add_argument(
            "--to",
            nargs="+",
            required=True,
            help="Destinatário(s) do e-mail de teste.",
        )
        parser.add_argument(
            "--subject",
            default="Teste de e-mail - AuxilioSaude",
            help="Assunto do e-mail de teste.",
        )
        parser.add_argument(
            "--message",
            default=(
                "Este é um e-mail de teste enviado pelo comando "
                "`python manage.py testar_email`."
            ),
            help="Corpo em texto simples do e-mail.",
        )
        parser.add_argument(
            "--from-email",
            default="",
            help="Remetente opcional. Quando omitido, usa DEFAULT_FROM_EMAIL.",
        )

    def handle(self, *args, **options):
        recipients = [str(item).strip() for item in options["to"] if str(item).strip()]
        if not recipients:
            raise CommandError("Informe ao menos um destinatário válido em --to.")

        from_email = str(options.get("from_email") or settings.DEFAULT_FROM_EMAIL or "").strip()
        if not from_email:
            raise CommandError("DEFAULT_FROM_EMAIL está vazio. Configure um remetente antes do teste.")

        email = EmailMultiAlternatives(
            subject=str(options["subject"]).strip(),
            body=str(options["message"]),
            from_email=from_email,
            to=recipients,
        )
        sent_count = email.send(fail_silently=False)
        if sent_count < 1:
            raise CommandError("O backend de e-mail não confirmou o envio do teste.")

        self.stdout.write(
            self.style.SUCCESS(
                "E-mail de teste enviado com sucesso "
                f"para {', '.join(recipients)} usando {settings.EMAIL_BACKEND}."
            )
        )

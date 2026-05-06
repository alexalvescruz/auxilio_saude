from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.usuarios.sgp_sync_services import run_scheduled_usuarios_sgp_sync


class Command(BaseCommand):
    help = "Executa a sincronização automática agendada dos usuários SGP."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Força a execução, ignorando a janela diária configurada.",
        )

    def handle(self, *args, **options):
        try:
            result = run_scheduled_usuarios_sgp_sync(force=bool(options.get("force")))
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        status = result.get("status")
        if status == "executado":
            self.stdout.write(
                self.style.SUCCESS(
                    f"Sincronização SGP executada com sucesso. Execução ID {result.get('execucao_id')}."
                )
            )
            return
        if status == "ja_executado_hoje":
            horario = result.get("horario")
            horario_str = horario.strftime("%H:%M") if horario else "--:--"
            self.stdout.write(
                self.style.WARNING(
                    f"Sincronização SGP agendada já executada hoje. Horário configurado: {horario_str}."
                )
            )
            return
        if status == "fora_da_janela":
            horario = result.get("horario")
            horario_str = horario.strftime("%H:%M") if horario else "--:--"
            self.stdout.write(
                self.style.WARNING(
                    f"Sincronização SGP ainda fora da janela diária configurada. Horário parametrizado: {horario_str}."
                )
            )
            return
        self.stdout.write(self.style.WARNING(f"Nenhuma ação executada. Status: {status}"))

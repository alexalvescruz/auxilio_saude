from __future__ import annotations

from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.usuarios.puma_automation import ProjetoPumaPlaywrightService


class Command(BaseCommand):
    help = "Baixa o relatório Projeto Puma no Portal de Relatórios do TJSP."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            dest="reference_date",
            help="Data de referência no formato YYYY-MM-DD. Se omitida, usa a data atual.",
        )
        parser.add_argument(
            "--output",
            help="Caminho completo do arquivo de saída. Se omitido, salva em exports/ usando o nome sugerido pelo portal.",
        )
        parser.add_argument(
            "--visual",
            action="store_true",
            help="Executa a automação em modo visual (não headless).",
        )

    def handle(self, *args, **options):
        reference_date = self._resolve_reference_date(options.get("reference_date"))
        service = ProjetoPumaPlaywrightService(headless_override=False if options.get("visual") else None)
        try:
            result = service.baixar_relatorio_excel(referencia=reference_date)
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        output_path = self._resolve_output_path(options.get("output"), result.filename)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(result.content)

        self.stdout.write(
            self.style.SUCCESS(
                "Relatório Projeto Puma baixado com sucesso em "
                f"{output_path} (sha256={result.sha256})."
            )
        )

    def _resolve_reference_date(self, raw_value: str | None) -> date | None:
        normalized = (raw_value or "").strip()
        if not normalized:
            return None
        try:
            return date.fromisoformat(normalized)
        except ValueError as exc:
            raise CommandError("A data informada em --date deve estar no formato YYYY-MM-DD.") from exc

    def _resolve_output_path(self, raw_value: str | None, filename: str) -> Path:
        normalized = (raw_value or "").strip()
        if normalized:
            return Path(normalized).expanduser().resolve()
        return Path(settings.BASE_DIR) / "exports" / filename

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.usuarios.sgp_sync_models import UsuarioSGPSyncExecucao
from apps.usuarios.sgp_sync_services import (
    sincronizar_usuarios_sgp_arquivo,
    sincronizar_usuarios_sgp_portal,
)


class Command(BaseCommand):
    help = "Sincroniza a base de usuários SGP a partir do Portal Puma ou de um arquivo manual."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            dest="file_path",
            help="Caminho de um arquivo XLS/XLSX do Projeto Puma para processamento manual.",
        )
        parser.add_argument(
            "--visual",
            action="store_true",
            help="Executa a automação do portal em modo visual.",
        )

    def handle(self, *args, **options):
        file_path = (options.get("file_path") or "").strip()
        try:
            if file_path:
                path = Path(file_path).expanduser().resolve()
                if not path.exists():
                    raise CommandError(f"Arquivo não encontrado: {path}")
                execucao = sincronizar_usuarios_sgp_arquivo(
                    referencia_data=self._today(),
                    arquivo_nome=path.name,
                    arquivo_conteudo=path.read_bytes(),
                    solicitado_por=None,
                )
            else:
                execucao = sincronizar_usuarios_sgp_portal(
                    solicitado_por=None,
                    visual_mode=bool(options.get("visual")),
                )
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        if execucao.status == UsuarioSGPSyncExecucao.StatusChoices.ERRO:
            raise CommandError(
                f"Sincronização SGP finalizada com erro na execução #{execucao.pk}: {execucao.mensagem}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Sincronização SGP concluída com sucesso. "
                f"Execução #{execucao.pk}: incluídos={execucao.usuarios_incluidos}, "
                f"atualizados={execucao.usuarios_atualizados}, encerrados={execucao.usuarios_encerrados}, "
                f"erros={execucao.erros_encontrados}."
            )
        )

    def _today(self):
        from django.utils import timezone

        return timezone.localdate()

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

IMG_NO_ALT_RE = re.compile(r"<img\b(?![^>]*\balt=)[^>]*>", re.IGNORECASE)
TABLE_RE = re.compile(r"<table\b[^>]*>", re.IGNORECASE)
ICON_ONLY_INTERACTIVE_RE = re.compile(
    r"<(?P<tag>a|button)\b(?P<attrs>[^>]*)>(?P<body>\s*(?:<i\b[^>]*></i>\s*|<svg\b[^>]*>.*?</svg>\s*)+)</(?P=tag)>",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(slots=True, frozen=True)
class AuditIssue:
    path: Path
    line: int
    rule: str
    snippet: str


class Command(BaseCommand):
    help = "Audita templates HTML para aderencia basica a responsividade e acessibilidade."

    def add_arguments(self, parser):
        parser.add_argument(
            "--paths",
            nargs="+",
            default=["templates"],
            help="Pastas ou arquivos HTML para auditoria (default: templates).",
        )
        parser.add_argument(
            "--fail-on-warning",
            action="store_true",
            help="Retorna erro se houver avisos encontrados.",
        )

    def handle(self, *args, **options):
        roots = [Path(path).resolve() for path in options["paths"]]
        html_files = self._collect_html_files(roots=roots)
        if not html_files:
            self.stdout.write(self.style.WARNING("Nenhum arquivo HTML encontrado para auditoria."))
            return

        issues: list[AuditIssue] = []
        for html_path in html_files:
            issues.extend(self._audit_file(path=html_path))

        if issues:
            self.stdout.write(self.style.WARNING(f"Foram encontrados {len(issues)} avisos de padrao UI:"))
            for issue in issues:
                rel_path = issue.path.as_posix()
                self.stdout.write(f"- {rel_path}:{issue.line} [{issue.rule}] {issue.snippet}")
            if options["fail_on_warning"]:
                raise CommandError("Auditoria de padrao UI falhou devido a avisos.")
        else:
            self.stdout.write(self.style.SUCCESS("Auditoria de padrao UI concluida sem avisos."))

    def _collect_html_files(self, *, roots: list[Path]) -> list[Path]:
        files: list[Path] = []
        for root in roots:
            if root.is_file() and root.suffix.lower() == ".html":
                files.append(root)
                continue
            if root.is_dir():
                files.extend(sorted(root.rglob("*.html")))
        return files

    def _audit_file(self, *, path: Path) -> list[AuditIssue]:
        text = path.read_text(encoding="utf-8")
        issues: list[AuditIssue] = []

        for match in IMG_NO_ALT_RE.finditer(text):
            issues.append(
                AuditIssue(
                    path=path,
                    line=self._line_number(text=text, position=match.start()),
                    rule="img-sem-alt",
                    snippet=self._compact(match.group(0)),
                )
            )

        for match in ICON_ONLY_INTERACTIVE_RE.finditer(text):
            attrs = (match.group("attrs") or "").lower()
            if "aria-label=" in attrs or "title=" in attrs:
                continue
            issues.append(
                AuditIssue(
                    path=path,
                    line=self._line_number(text=text, position=match.start()),
                    rule="controle-icone-sem-rotulo",
                    snippet=self._compact(match.group(0)),
                )
            )

        lines = text.splitlines()
        for line_index, line in enumerate(lines, start=1):
            if not TABLE_RE.search(line):
                continue
            if "table-responsive" in line:
                continue

            context_start = max(0, line_index - 8)
            context = "\n".join(lines[context_start:line_index])
            if "table-responsive" not in context:
                issues.append(
                    AuditIssue(
                        path=path,
                        line=line_index,
                        rule="tabela-sem-wrapper-responsivo",
                        snippet=self._compact(line.strip()),
                    )
                )

        return issues

    @staticmethod
    def _line_number(*, text: str, position: int) -> int:
        return text.count("\n", 0, position) + 1

    @staticmethod
    def _compact(value: str) -> str:
        return " ".join(value.split())[:180]

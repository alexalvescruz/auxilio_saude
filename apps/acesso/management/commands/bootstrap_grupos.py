from __future__ import annotations

from dataclasses import dataclass

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


@dataclass(frozen=True)
class GroupSpec:
    name: str
    permissions: tuple[str, ...]


DEFAULT_GROUP_SPECS = (
    GroupSpec(name="Administradores Institucionais", permissions=("*",)),
    GroupSpec(
        name="Gestores de Acesso",
        permissions=(
            "auth.view_user",
            "auth.change_user",
            "auth.view_group",
            "auth.change_group",
            "auditoria.view_auditevent",
        ),
    ),
    GroupSpec(
        name="Consulta Institucional",
        permissions=(
            "auth.view_user",
            "auth.view_group",
        ),
    ),
)


class Command(BaseCommand):
    help = "Cria/atualiza grupos institucionais padrão e suas permissões."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Exibe o que seria aplicado sem gravar alterações.",
        )
        parser.add_argument(
            "--only",
            nargs="+",
            help="Executa apenas os grupos informados (nome exato).",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        only_names = options.get("only")

        specs = self._select_specs(only_names)
        created_count = 0
        updated_count = 0

        for spec in specs:
            permissions = self._resolve_permissions(spec.permissions)
            existing_group = Group.objects.filter(name=spec.name).first()

            if dry_run:
                action = "CREATE" if existing_group is None else "UPDATE"
                self.stdout.write(
                    f"[DRY-RUN] {action} grupo '{spec.name}' com {permissions.count()} permissões."
                )
                continue

            group, created = Group.objects.get_or_create(name=spec.name)
            group.permissions.set(permissions)

            if created:
                created_count += 1
            else:
                updated_count += 1

            self.stdout.write(
                self.style.SUCCESS(
                    f"Grupo '{group.name}' sincronizado ({permissions.count()} permissões)."
                )
            )

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry-run concluído. Nenhuma alteração aplicada."))
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Bootstrap concluído: {created_count} criados, {updated_count} atualizados."
            )
        )

    def _select_specs(self, only_names: list[str] | None) -> list[GroupSpec]:
        if not only_names:
            return list(DEFAULT_GROUP_SPECS)

        index = {spec.name: spec for spec in DEFAULT_GROUP_SPECS}
        missing = [name for name in only_names if name not in index]
        if missing:
            raise CommandError(f"Grupos inválidos em --only: {', '.join(missing)}")

        return [index[name] for name in only_names]

    def _resolve_permissions(self, permission_refs: tuple[str, ...]):
        if permission_refs == ("*",):
            return Permission.objects.all()

        ids: list[int] = []
        missing: list[str] = []

        for permission_ref in permission_refs:
            if "." not in permission_ref:
                missing.append(permission_ref)
                continue

            app_label, codename = permission_ref.split(".", 1)
            perm = Permission.objects.filter(
                content_type__app_label=app_label,
                codename=codename,
            ).first()
            if perm:
                ids.append(perm.id)
            else:
                missing.append(permission_ref)

        if missing:
            raise CommandError(
                "Permissões não encontradas: " + ", ".join(missing) + ". Rode migrate antes."
            )

        return Permission.objects.filter(id__in=ids)


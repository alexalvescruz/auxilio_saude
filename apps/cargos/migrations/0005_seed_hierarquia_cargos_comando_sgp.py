from datetime import date

from django.db import migrations

HIERARQUIA_CARGOS_SGP = [
    ("Secretário", None),
    ("Diretor", "Secretário"),
    ("Coordenador", "Diretor"),
    ("Supervisor de Serviço", "Coordenador"),
    ("Chefe de Seção", "Supervisor de Serviço"),
]

ALIAS_DESCRICOES = {
    "Secretário": ["Secretário", "Secretario"],
    "Diretor": ["Diretor"],
    "Coordenador": ["Coordenador"],
    "Supervisor de Serviço": ["Supervisor de Serviço", "Supervisor de Servico"],
    "Chefe de Seção": ["Chefe de Seção", "Chefe de Secao"],
}


def _get_or_create_cargo_hierarquico(cargo_model, descricao_canonica):
    for alias in ALIAS_DESCRICOES.get(descricao_canonica, [descricao_canonica]):
        existente = cargo_model.objects.filter(descricao__iexact=alias).first()
        if existente:
            if existente.descricao != descricao_canonica:
                existente.descricao = descricao_canonica
            if not existente.is_comissionado:
                existente.is_comissionado = True
            if not existente.is_comando:
                existente.is_comando = True
            existente.save(update_fields=["descricao", "is_comissionado", "is_comando"])
            return existente

    return cargo_model.objects.create(
        descricao=descricao_canonica,
        is_comissionado=True,
        is_comando=True,
        ativo=True,
        vigencia_inicio=date.today(),
    )


def seed_hierarquia_sgp(apps, schema_editor):
    cargo_model = apps.get_model("cargos", "Cargo")
    cargos_por_nome = {}

    for descricao, _ in HIERARQUIA_CARGOS_SGP:
        cargos_por_nome[descricao] = _get_or_create_cargo_hierarquico(cargo_model, descricao)

    for descricao, descricao_pai in HIERARQUIA_CARGOS_SGP:
        cargo = cargos_por_nome[descricao]
        cargo_pai = cargos_por_nome.get(descricao_pai)
        if cargo.cargo_pai_id != (cargo_pai.id if cargo_pai else None):
            cargo.cargo_pai = cargo_pai
            cargo.save(update_fields=["cargo_pai"])


def unseed_hierarquia_sgp(apps, schema_editor):
    cargo_model = apps.get_model("cargos", "Cargo")
    descricoes = [item[0] for item in HIERARQUIA_CARGOS_SGP]
    cargos = list(cargo_model.objects.filter(descricao__in=descricoes))
    for cargo in cargos:
        if cargo.cargo_pai_id is not None:
            cargo.cargo_pai = None
            cargo.save(update_fields=["cargo_pai"])


class Migration(migrations.Migration):

    dependencies = [
        ("cargos", "0004_cargo_cargo_pai_cargo_is_comando"),
    ]

    operations = [
        migrations.RunPython(seed_hierarquia_sgp, unseed_hierarquia_sgp),
    ]

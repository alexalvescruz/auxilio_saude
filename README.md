# AuxilioSaude

Projeto Django derivado do `sgp_governanca`, mantendo a mesma arquitetura, layout e padrão de código para os apps:

- `acesso`
- `auditoria`
- `cargos`
- `core`
- `unidades`
- `usuarios`

Os apps de `chamados`, `documentos`, `prioridades`, `projetos` e `sistemas` não fazem parte desta versão.

## Estrutura

```text
AuxilioSaude/
├─ apps/
├─ config/
├─ requirements/
├─ static/
├─ templates/
└─ manage.py
```

## Setup rápido (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements/dev.txt
Copy-Item .env.example .env
python manage.py migrate --settings=config.settings.dev
python manage.py runserver --settings=config.settings.dev
```

## Verificações básicas

```powershell
python manage.py check --settings=config.settings.dev
python manage.py test --settings=config.settings.test
```

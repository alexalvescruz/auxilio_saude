from __future__ import annotations

import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import load_workbook

_USUARIO_HEADER_ALIASES = {
    "login_ad": {
        "login",
        "login ad",
        "login do ad",
        "usuario",
        "usuário",
        "usuario ad",
        "usuário ad",
        "usuario rede",
        "usuário rede",
        "login rede",
    },
    "matricula": {"matricula", "matrícula", "registro"},
    "nome_completo": {
        "nome",
        "nome completo",
        "servidor",
        "nome servidor",
        "funcionario",
        "funcionário",
    },
    "email_corporativo": {
        "email",
        "e-mail",
        "email corporativo",
        "e-mail corporativo",
        "email institucional",
        "e-mail institucional",
    },
    "cargo_nome": {"cargo", "cargo efetivo", "descricao cargo", "descrição cargo"},
    "cargo_comissionado": {"cargo comissionado"},
    "unidade_nome": {
        "unidade",
        "unidade administrativa",
        "lotacao",
        "lotação",
        "ua",
        "local",
    },
    "unidade_sigla": {
        "sigla",
        "sigla ua",
        "sigla unidade",
        "sigla da unidade",
    },
    "endereco": {"endereco", "endereço", "logradouro"},
    "bairro": {"bairro"},
    "cep": {"cep"},
    "municipio": {"municipio", "município", "cidade"},
    "estado": {"estado", "uf"},
    "telefone": {"telefone", "telefone celular", "tel celular", "tel. celular", "celular"},
    "data_nascimento": {"data nascimento servidor", "data de nascimento servidor", "data nascimento"},
    "data_ingresso_efetivo": {"início cargo efetivo", "inicio cargo efetivo"},
    "data_ingresso_comissionado": {"início cargo comissionado", "inicio cargo comissionado"},
}

_UNIDADE_HEADER_ALIASES = {
    "codigo_integracao": {
        "codigo da unidade",
        "código da unidade",
        "codigo unidade",
        "código unidade",
    },
    "descricao": {
        "lotacao descr",
        "lotação descr",
        "descricao",
        "descrição",
        "unidade",
        "unidade administrativa",
    },
    "lotacao_data_inicial": {
        "lotacao data ini",
        "lotação data ini",
        "lotacao data inicial",
        "lotação data inicial",
    },
    "lotacao_data_final": {
        "lotacao data fim",
        "lotação data fim",
        "lotacao data final",
        "lotação data final",
    },
    "unidade_vinculada_nome": {
        "ua vinculada",
        "unidade vinculada",
        "ua superior",
    },
    "sigla": {"sigla"},
    "atividade_ua": {"atividade ua"},
    "grau_ua": {"grau ua"},
    "grupo_uadescr": {"grupo uadescr", "grupo ua descr", "grupo"},
    "telefone": {"telefone"},
    "ramal": {"ramal"},
}


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_key(value: Any) -> str:
    normalized = unicodedata.normalize("NFKD", _normalize_text(value))
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.replace("\xa0", " ")
    return " ".join(normalized.casefold().split())


def _get_row_value(row: tuple[Any, ...], index: int) -> str:
    if index < 0 or index >= len(row):
        return ""
    return _normalize_text(row[index])


def _get_raw_row_value(row: tuple[Any, ...], index: int) -> Any:
    if index < 0 or index >= len(row):
        return None
    return row[index]


def _normalize_single_spaces(value: Any) -> str:
    return " ".join(_normalize_text(value).split())


def _join_non_empty(parts: list[str]) -> str:
    return " - ".join(part for part in (_normalize_single_spaces(part) for part in parts) if part)


def _format_date(value: date | None) -> str:
    if value is None:
        return "--"
    return value.strftime("%d/%m/%Y")


def _parse_excel_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    normalized = _normalize_text(value)
    if not normalized:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(normalized, fmt).date()
        except ValueError:
            continue
    return None


def _detect_excel_format(content: bytes, filename: str = "") -> str:
    filename_normalized = _normalize_text(filename).casefold()
    if zipfile.is_zipfile(BytesIO(content)):
        return "xlsx"
    preview = content[:512].lstrip()
    if preview.startswith(b"<") or b"<html" in preview.lower():
        return "html"
    if content.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1") or filename_normalized.endswith(".xls"):
        return "xls"
    return "unknown"


def _iter_xls_rows(content: bytes, sheet_name: str) -> list[tuple[Any, ...]]:
    try:
        import xlrd
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "O relatório do Projeto Puma está no formato XLS legado. "
            "Instale o suporte com: python -m pip install xlrd"
        ) from exc
    workbook = xlrd.open_workbook(file_contents=content)
    worksheet = workbook.sheet_by_name(sheet_name)
    return [tuple(worksheet.row_values(row_index)) for row_index in range(worksheet.nrows)]


def _find_header_mapping(
    rows: list[tuple[Any, ...]],
    *,
    aliases_by_field: dict[str, set[str]],
    required_fields: set[str],
) -> tuple[int | None, dict[str, int] | None]:
    for row_index, row in enumerate(rows[:20]):
        normalized_cells = [_normalize_key(cell) for cell in row]
        mapping: dict[str, int] = {}
        for field_name, aliases in aliases_by_field.items():
            for idx, cell in enumerate(normalized_cells):
                if cell in aliases:
                    mapping[field_name] = idx
                    break
        if required_fields.issubset(mapping.keys()):
            return row_index, mapping
    return None, None


@dataclass(slots=True)
class ParsedSgpRow:
    linha_origem: int
    login_ad: str
    matricula: str
    nome_completo: str
    email_corporativo: str
    cargo_nome: str
    cargo_comissionado: str
    unidade_nome: str
    unidade_sigla: str
    telefone: str
    endereco: str
    data_nascimento: date | None
    data_ingresso_tjsp: date | None
    dados_linha: dict[str, str]

    @property
    def chave_origem(self) -> str:
        matricula = _normalize_text(self.matricula)
        if matricula:
            return f"matricula:{matricula}"
        login_ad = _normalize_text(self.login_ad).casefold()
        if login_ad:
            return f"login:{login_ad}"
        return ""


@dataclass(slots=True)
class ParsedSgpSnapshot:
    rows: list[ParsedSgpRow]
    total_linhas_arquivo: int
    total_linhas_sgp: int
    planilhas_processadas: list[str]


@dataclass(slots=True)
class ParsedSgpUnidadeAdministrativaRow:
    linha_origem: int
    codigo_integracao: str
    descricao: str
    sigla: str
    lotacao_data_inicial: date | None
    lotacao_data_final: date | None
    unidade_vinculada_nome: str
    telefone: str
    ramal: str
    atividade_ua: str
    grau_ua: str
    grupo_uadescr: str
    dados_linha: dict[str, str]

    @property
    def chave_origem(self) -> str:
        codigo_integracao = _normalize_text(self.codigo_integracao)
        if codigo_integracao:
            return f"codigo:{codigo_integracao}"
        descricao = _normalize_key(self.descricao)
        if descricao:
            return f"descricao:{descricao}"
        return ""


@dataclass(slots=True)
class ParsedSgpUnidadeAdministrativaSnapshot:
    rows: list[ParsedSgpUnidadeAdministrativaRow]
    total_linhas_arquivo: int
    total_linhas_sgp: int
    total_linhas_ativas: int
    planilhas_processadas: list[str]


def parse_sgp_usuario_excel(
    content: bytes,
    *,
    filename: str = "",
    unidade_prefixo: str = "SGP",
) -> ParsedSgpSnapshot:
    excel_format = _detect_excel_format(content, filename=filename)
    if excel_format == "html":
        raise RuntimeError(
            "O arquivo recebido do Projeto Puma parece HTML, não um Excel válido. "
            f"Arquivo recebido: {filename or 'desconhecido'}."
        )
    if excel_format == "unknown":
        raise RuntimeError(
            "O arquivo recebido do Projeto Puma não pôde ser reconhecido como XLS ou XLSX. "
            f"Arquivo recebido: {filename or 'desconhecido'}."
        )

    if excel_format == "xlsx":
        workbook = load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
        sheetnames = list(workbook.sheetnames)

        def get_rows(current_sheet_name: str) -> list[tuple[Any, ...]]:
            return list(workbook[current_sheet_name].iter_rows(values_only=True))

    else:
        try:
            import xlrd
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "O relatório do Projeto Puma está no formato XLS legado. "
                "Instale o suporte com: python -m pip install xlrd"
            ) from exc
        workbook = xlrd.open_workbook(file_contents=content)
        sheetnames = list(workbook.sheet_names())

        def get_rows(current_sheet_name: str) -> list[tuple[Any, ...]]:
            return _iter_xls_rows(content, current_sheet_name)

    unidade_prefixo_normalizado = _normalize_key(unidade_prefixo)
    total_linhas_arquivo = 0
    rows: list[ParsedSgpRow] = []
    planilhas_processadas: list[str] = []

    for sheet_name in sheetnames:
        sheet_rows = get_rows(sheet_name)
        if not sheet_rows:
            continue
        header_row_index, header_mapping = _find_header_mapping(
            sheet_rows,
            aliases_by_field=_USUARIO_HEADER_ALIASES,
            required_fields={"unidade_nome"} | {"matricula"},
        )
        if header_row_index is None or header_mapping is None:
            header_row_index, header_mapping = _find_header_mapping(
                sheet_rows,
                aliases_by_field=_USUARIO_HEADER_ALIASES,
                required_fields={"unidade_nome", "login_ad"},
            )
        if header_row_index is None or header_mapping is None:
            header_row_index, header_mapping = _find_header_mapping(
                sheet_rows,
                aliases_by_field=_USUARIO_HEADER_ALIASES,
                required_fields={"unidade_nome", "nome_completo"},
            )
        if header_row_index is None or header_mapping is None:
            continue
        planilhas_processadas.append(sheet_name)
        for idx, raw_row in enumerate(sheet_rows[header_row_index + 1 :], start=header_row_index + 2):
            if not any(_normalize_text(cell) for cell in raw_row):
                continue
            total_linhas_arquivo += 1
            unidade_nome = _get_row_value(raw_row, header_mapping["unidade_nome"])
            if not unidade_nome:
                continue
            if not _normalize_key(unidade_nome).startswith(unidade_prefixo_normalizado):
                continue
            login_ad = (
                _get_row_value(raw_row, header_mapping["login_ad"])
                if "login_ad" in header_mapping
                else ""
            )
            login_ad = login_ad.lower()
            matricula = (
                _get_row_value(raw_row, header_mapping["matricula"])
                if "matricula" in header_mapping
                else ""
            )
            nome_completo = (
                _get_row_value(raw_row, header_mapping["nome_completo"])
                if "nome_completo" in header_mapping
                else ""
            )
            email_corporativo = (
                _get_row_value(raw_row, header_mapping["email_corporativo"])
                if "email_corporativo" in header_mapping
                else ""
            )
            cargo_nome = (
                _get_row_value(raw_row, header_mapping["cargo_nome"])
                if "cargo_nome" in header_mapping
                else ""
            )
            cargo_comissionado = (
                _get_row_value(raw_row, header_mapping["cargo_comissionado"])
                if "cargo_comissionado" in header_mapping
                else ""
            )
            unidade_sigla = (
                _get_row_value(raw_row, header_mapping["unidade_sigla"])
                if "unidade_sigla" in header_mapping
                else ""
            )
            telefone = (
                _get_row_value(raw_row, header_mapping["telefone"])
                if "telefone" in header_mapping
                else ""
            )
            endereco = _join_non_empty(
                [
                    _get_row_value(raw_row, header_mapping["endereco"])
                    if "endereco" in header_mapping
                    else "",
                    _get_row_value(raw_row, header_mapping["bairro"])
                    if "bairro" in header_mapping
                    else "",
                    _get_row_value(raw_row, header_mapping["cep"])
                    if "cep" in header_mapping
                    else "",
                    _get_row_value(raw_row, header_mapping["municipio"])
                    if "municipio" in header_mapping
                    else "",
                    _get_row_value(raw_row, header_mapping["estado"])
                    if "estado" in header_mapping
                    else "",
                ]
            )
            data_nascimento = (
                _parse_excel_date(_get_raw_row_value(raw_row, header_mapping["data_nascimento"]))
                if "data_nascimento" in header_mapping
                else None
            )
            data_ingresso_efetivo = (
                _parse_excel_date(_get_raw_row_value(raw_row, header_mapping["data_ingresso_efetivo"]))
                if "data_ingresso_efetivo" in header_mapping
                else None
            )
            data_ingresso_comissionado = (
                _parse_excel_date(_get_raw_row_value(raw_row, header_mapping["data_ingresso_comissionado"]))
                if "data_ingresso_comissionado" in header_mapping
                else None
            )
            data_ingresso_tjsp = data_ingresso_efetivo or data_ingresso_comissionado
            if not any([login_ad, matricula, nome_completo]):
                continue
            dados_linha = {
                "Login AD": login_ad or "--",
                "Matrícula": matricula or "--",
                "Nome": nome_completo or "--",
                "E-mail corporativo": email_corporativo or "--",
                "Cargo Efetivo": cargo_nome or "--",
                "Cargo Comissionado": cargo_comissionado or "--",
                "Unidade": unidade_nome or "--",
                "Sigla": unidade_sigla or "--",
                "Telefone": telefone or "--",
                "Endereço": endereco or "--",
                "Data de Nascimento": _format_date(data_nascimento),
                "Data de Ingresso TJSP": _format_date(data_ingresso_tjsp),
            }
            rows.append(
                ParsedSgpRow(
                    linha_origem=idx,
                    login_ad=login_ad,
                    matricula=matricula,
                    nome_completo=nome_completo,
                    email_corporativo=email_corporativo,
                    cargo_nome=cargo_nome,
                    cargo_comissionado=cargo_comissionado,
                    unidade_nome=unidade_nome,
                    unidade_sigla=unidade_sigla,
                    telefone=telefone,
                    endereco=endereco,
                    data_nascimento=data_nascimento,
                    data_ingresso_tjsp=data_ingresso_tjsp,
                    dados_linha=dados_linha,
                )
            )

    return ParsedSgpSnapshot(
        rows=rows,
        total_linhas_arquivo=total_linhas_arquivo,
        total_linhas_sgp=len(rows),
        planilhas_processadas=planilhas_processadas,
    )


def parse_sgp_unidades_administrativas_excel(
    content: bytes,
    *,
    filename: str = "",
    grupo_uadescr: str = "SGP",
    grau_ua: str = "Unidade de Apoio",
    atividade_ua: str = "Meio",
) -> ParsedSgpUnidadeAdministrativaSnapshot:
    excel_format = _detect_excel_format(content, filename=filename)
    if excel_format == "html":
        raise RuntimeError(
            "O arquivo recebido do Projeto Puma parece HTML, não um Excel válido. "
            f"Arquivo recebido: {filename or 'desconhecido'}."
        )
    if excel_format == "unknown":
        raise RuntimeError(
            "O arquivo recebido do Projeto Puma não pôde ser reconhecido como XLS ou XLSX. "
            f"Arquivo recebido: {filename or 'desconhecido'}."
        )

    if excel_format == "xlsx":
        workbook = load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
        sheetnames = list(workbook.sheetnames)

        def get_rows(current_sheet_name: str) -> list[tuple[Any, ...]]:
            return list(workbook[current_sheet_name].iter_rows(values_only=True))

    else:
        try:
            import xlrd
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "O relatório do Projeto Puma está no formato XLS legado. "
                "Instale o suporte com: python -m pip install xlrd"
            ) from exc
        workbook = xlrd.open_workbook(file_contents=content)
        sheetnames = list(workbook.sheet_names())

        def get_rows(current_sheet_name: str) -> list[tuple[Any, ...]]:
            return _iter_xls_rows(content, current_sheet_name)

    grupo_uadescr_normalizado = _normalize_key(grupo_uadescr)
    grau_ua_normalizado = _normalize_key(grau_ua)
    atividade_ua_normalizado = _normalize_key(atividade_ua)
    total_linhas_arquivo = 0
    total_linhas_sgp = 0
    rows: list[ParsedSgpUnidadeAdministrativaRow] = []
    planilhas_processadas: list[str] = []

    for sheet_name in sheetnames:
        sheet_rows = get_rows(sheet_name)
        if not sheet_rows:
            continue
        header_row_index, header_mapping = _find_header_mapping(
            sheet_rows,
            aliases_by_field=_UNIDADE_HEADER_ALIASES,
            required_fields={"codigo_integracao", "descricao", "grupo_uadescr"},
        )
        if header_row_index is None or header_mapping is None:
            continue
        planilhas_processadas.append(sheet_name)
        for idx, raw_row in enumerate(sheet_rows[header_row_index + 1 :], start=header_row_index + 2):
            if not any(_normalize_text(cell) for cell in raw_row):
                continue
            total_linhas_arquivo += 1
            descricao = _get_row_value(raw_row, header_mapping["descricao"])
            grupo_uadescr_valor = (
                _get_row_value(raw_row, header_mapping["grupo_uadescr"])
                if "grupo_uadescr" in header_mapping
                else ""
            )
            if _normalize_key(grupo_uadescr_valor) != grupo_uadescr_normalizado:
                continue
            grau_ua_valor = (
                _get_row_value(raw_row, header_mapping["grau_ua"])
                if "grau_ua" in header_mapping
                else ""
            )
            if grau_ua_normalizado and _normalize_key(grau_ua_valor) != grau_ua_normalizado:
                continue
            atividade_ua_valor = (
                _get_row_value(raw_row, header_mapping["atividade_ua"])
                if "atividade_ua" in header_mapping
                else ""
            )
            if atividade_ua_normalizado and _normalize_key(atividade_ua_valor) != atividade_ua_normalizado:
                continue

            total_linhas_sgp += 1
            codigo_integracao = (
                _get_row_value(raw_row, header_mapping["codigo_integracao"])
                if "codigo_integracao" in header_mapping
                else ""
            )
            sigla = _get_row_value(raw_row, header_mapping["sigla"]) if "sigla" in header_mapping else ""
            lotacao_data_inicial = (
                _parse_excel_date(raw_row[header_mapping["lotacao_data_inicial"]])
                if "lotacao_data_inicial" in header_mapping and header_mapping["lotacao_data_inicial"] < len(raw_row)
                else None
            )
            lotacao_data_final = (
                _parse_excel_date(raw_row[header_mapping["lotacao_data_final"]])
                if "lotacao_data_final" in header_mapping and header_mapping["lotacao_data_final"] < len(raw_row)
                else None
            )
            if lotacao_data_final is not None:
                continue
            if not any([codigo_integracao, descricao, sigla]):
                continue
            unidade_vinculada_nome = (
                _get_row_value(raw_row, header_mapping["unidade_vinculada_nome"])
                if "unidade_vinculada_nome" in header_mapping
                else ""
            )
            telefone = _get_row_value(raw_row, header_mapping["telefone"]) if "telefone" in header_mapping else ""
            ramal = _get_row_value(raw_row, header_mapping["ramal"]) if "ramal" in header_mapping else ""
            dados_linha = {
                "Código da Unidade": codigo_integracao or "--",
                "Descrição": descricao or "--",
                "Sigla": sigla or "--",
                "UA Vinculada": unidade_vinculada_nome or "--",
                "Telefone": telefone or "--",
                "Ramal": ramal or "--",
                "Atividade UA": atividade_ua_valor or "--",
                "Grau UA": grau_ua_valor or "--",
                "Grupo UADescr": grupo_uadescr_valor or "--",
                "Lotação Data Ini": (
                    lotacao_data_inicial.strftime("%Y-%m-%d") if lotacao_data_inicial else "--"
                ),
                "Lotação Data Fim": "--",
            }
            rows.append(
                ParsedSgpUnidadeAdministrativaRow(
                    linha_origem=idx,
                    codigo_integracao=codigo_integracao,
                    descricao=descricao,
                    sigla=sigla,
                    lotacao_data_inicial=lotacao_data_inicial,
                    lotacao_data_final=lotacao_data_final,
                    unidade_vinculada_nome=unidade_vinculada_nome,
                    telefone=telefone,
                    ramal=ramal,
                    atividade_ua=atividade_ua_valor,
                    grau_ua=grau_ua_valor,
                    grupo_uadescr=grupo_uadescr_valor,
                    dados_linha=dados_linha,
                )
            )

    return ParsedSgpUnidadeAdministrativaSnapshot(
        rows=rows,
        total_linhas_arquivo=total_linhas_arquivo,
        total_linhas_sgp=total_linhas_sgp,
        total_linhas_ativas=len(rows),
        planilhas_processadas=planilhas_processadas,
    )

from django.core.cache import cache

from apps.core.models import (
    CACHE_KEY_LISTAGENS_LINHAS_POR_PAGINA,
    CACHE_KEY_MENSAGENS_AUTO_FECHAMENTO_SEGUNDOS,
    CACHE_KEY_TIMEOUT_INATIVIDADE,
    CACHE_KEY_USUARIOS_HISTORICO_SENHA_LIMITE,
    CACHE_KEY_USUARIOS_SGP_SYNC_HORARIO_EXECUCAO_DIARIA,
    ParametroSistema,
)


def get_timeout_inatividade_minutos() -> int:
    cached_value = cache.get(CACHE_KEY_TIMEOUT_INATIVIDADE)
    if cached_value is not None:
        return int(cached_value)

    parametro = ParametroSistema.get_solo()
    timeout = int(parametro.timeout_inatividade_minutos)
    cache.set(CACHE_KEY_TIMEOUT_INATIVIDADE, timeout, timeout=60)
    return timeout


def get_listagens_linhas_por_pagina() -> int:
    cached_value = cache.get(CACHE_KEY_LISTAGENS_LINHAS_POR_PAGINA)
    if cached_value is not None:
        return int(cached_value)

    parametro = ParametroSistema.get_solo()
    linhas = int(parametro.listagens_linhas_por_pagina)
    cache.set(CACHE_KEY_LISTAGENS_LINHAS_POR_PAGINA, linhas, timeout=60)
    return linhas


def get_mensagens_auto_fechamento_segundos() -> int:
    cached_value = cache.get(CACHE_KEY_MENSAGENS_AUTO_FECHAMENTO_SEGUNDOS)
    if cached_value is not None:
        return int(cached_value)

    parametro = ParametroSistema.get_solo()
    segundos = int(parametro.mensagens_auto_fechamento_segundos)
    cache.set(CACHE_KEY_MENSAGENS_AUTO_FECHAMENTO_SEGUNDOS, segundos, timeout=60)
    return segundos


def get_usuarios_historico_alteracoes_senha_limite() -> int:
    cached_value = cache.get(CACHE_KEY_USUARIOS_HISTORICO_SENHA_LIMITE)
    if cached_value is not None:
        return int(cached_value)

    parametro = ParametroSistema.get_solo()
    limite = int(parametro.usuarios_historico_alteracoes_senha_limite)
    cache.set(CACHE_KEY_USUARIOS_HISTORICO_SENHA_LIMITE, limite, timeout=60)
    return limite


def get_usuarios_sgp_sync_horario_execucao_diaria():
    cached_value = cache.get(CACHE_KEY_USUARIOS_SGP_SYNC_HORARIO_EXECUCAO_DIARIA)
    if cached_value is not None:
        return cached_value

    parametro = ParametroSistema.get_solo()
    horario = parametro.usuarios_sgp_sync_horario_execucao_diaria
    cache.set(CACHE_KEY_USUARIOS_SGP_SYNC_HORARIO_EXECUCAO_DIARIA, horario, timeout=60)
    return horario

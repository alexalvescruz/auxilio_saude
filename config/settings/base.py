"""
Base Django settings shared across environments.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def load_dotenv(path: Path, *, override: bool = False) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()

        if value and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]

        if override or key not in os.environ:
            os.environ[key] = value


_SETTINGS_MODULE = os.getenv("DJANGO_SETTINGS_MODULE", "").strip()
load_dotenv(
    BASE_DIR / ".env",
    override=_SETTINGS_MODULE in {"config.settings.dev", "config.settings.test", "config.settings"},
)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str] | None = None) -> list[str]:
    value = os.getenv(name)
    if value is None:
        return default or []
    return [item.strip() for item in value.split(",") if item.strip()]


def env_int(name: str, default: int = 0) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def env_str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip()


def _parse_positive_int(value: str, default: int = 0) -> int:
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _build_cache_from_env() -> dict[str, str | int | dict]:
    cache_url = env_str("CACHE_URL", default="")
    cache_timeout = env_int("CACHE_DEFAULT_TIMEOUT", default=300)
    key_prefix = env_str("CACHE_KEY_PREFIX", default="auxilio_saude")
    if cache_url:
        return {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": cache_url,
            "TIMEOUT": cache_timeout,
            "KEY_PREFIX": key_prefix,
            "OPTIONS": {
                "socket_connect_timeout": env_int("CACHE_CONNECT_TIMEOUT_SECONDS", default=5),
                "socket_timeout": env_int("CACHE_SOCKET_TIMEOUT_SECONDS", default=5),
            },
        }
    return {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": env_str("CACHE_LOCATION", default="auxilio-saude-local"),
        "TIMEOUT": cache_timeout,
        "KEY_PREFIX": key_prefix,
    }


def _build_postgres_runtime_options(base_db_config: dict[str, Any]) -> dict[str, Any]:
    raw_options = base_db_config.get("OPTIONS")
    options: dict[str, Any] = dict(raw_options) if isinstance(raw_options, dict) else {}
    options.setdefault(
        "connect_timeout",
        _parse_positive_int(env_str("DB_CONNECT_TIMEOUT_SECONDS"), default=10),
    )
    statement_timeout_ms = _parse_positive_int(env_str("DB_STATEMENT_TIMEOUT_MS"), default=0)
    lock_timeout_ms = _parse_positive_int(env_str("DB_LOCK_TIMEOUT_MS"), default=0)
    runtime_options = []
    existing_options = str(options.get("options") or "").strip()
    if existing_options:
        runtime_options.append(existing_options)
    if statement_timeout_ms:
        runtime_options.append(f"-c statement_timeout={statement_timeout_ms}")
    if lock_timeout_ms:
        runtime_options.append(f"-c lock_timeout={lock_timeout_ms}")
    if runtime_options:
        options["options"] = " ".join(runtime_options)
    return options


def _build_mysql_runtime_options(base_db_config: dict[str, Any]) -> dict[str, Any]:
    raw_options = base_db_config.get("OPTIONS")
    options: dict[str, Any] = dict(raw_options) if isinstance(raw_options, dict) else {}
    options.setdefault(
        "connect_timeout",
        _parse_positive_int(env_str("DB_CONNECT_TIMEOUT_SECONDS"), default=10),
    )
    options.setdefault("charset", env_str("DB_CHARSET", default="utf8mb4"))

    for env_name, option_key in (
        ("DB_READ_TIMEOUT_SECONDS", "read_timeout"),
        ("DB_WRITE_TIMEOUT_SECONDS", "write_timeout"),
    ):
        timeout_value = _parse_positive_int(env_str(env_name), default=0)
        if timeout_value and option_key not in options:
            options[option_key] = timeout_value

    init_commands: list[str] = []
    existing_init_command = str(options.get("init_command") or "").strip()
    if existing_init_command:
        init_commands.append(existing_init_command)

    sql_mode = env_str("DB_SQL_MODE", default="")
    if sql_mode:
        init_commands.append(f"SET sql_mode='{sql_mode}'")

    custom_init_command = env_str("DB_INIT_COMMAND", default="")
    if custom_init_command:
        init_commands.append(custom_init_command)

    if init_commands:
        options["init_command"] = "; ".join(
            dict.fromkeys(command for command in init_commands if command)
        )

    ssl_options = options.get("ssl")
    ssl_dict: dict[str, Any] = dict(ssl_options) if isinstance(ssl_options, dict) else {}
    ssl_ca = env_str("DB_SSL_CA", default="")
    ssl_cert = env_str("DB_SSL_CERT", default="")
    ssl_key = env_str("DB_SSL_KEY", default="")
    if ssl_ca:
        ssl_dict.setdefault("ca", ssl_ca)
    if ssl_cert:
        ssl_dict.setdefault("cert", ssl_cert)
    if ssl_key:
        ssl_dict.setdefault("key", ssl_key)
    if ssl_dict:
        options["ssl"] = ssl_dict

    return options


def _apply_database_runtime_settings(base_db_config: dict[str, Any]) -> dict[str, Any]:
    db_config: dict[str, Any] = dict(base_db_config)
    is_postgres = db_config.get("ENGINE") == "django.db.backends.postgresql"
    is_mysql = db_config.get("ENGINE") == "django.db.backends.mysql"
    is_sqlite = db_config.get("ENGINE") == "django.db.backends.sqlite3"
    db_config["CONN_MAX_AGE"] = env_int("DB_CONN_MAX_AGE", default=0 if is_sqlite else 60)
    db_config["CONN_HEALTH_CHECKS"] = env_bool("DB_CONN_HEALTH_CHECKS", default=not is_sqlite)
    db_config["ATOMIC_REQUESTS"] = env_bool("DB_ATOMIC_REQUESTS", default=False)
    if is_postgres:
        db_config["OPTIONS"] = _build_postgres_runtime_options(db_config)
    elif is_mysql:
        db_config["OPTIONS"] = _build_mysql_runtime_options(db_config)
    return db_config


def _normalize_database_engine(raw_engine: str) -> str:
    normalized = (raw_engine or "").strip().lower()
    engine_map = {
        "postgres": "django.db.backends.postgresql",
        "postgresql": "django.db.backends.postgresql",
        "mysql": "django.db.backends.mysql",
        "mariadb": "django.db.backends.mysql",
        "sqlite": "django.db.backends.sqlite3",
        "sqlite3": "django.db.backends.sqlite3",
        "django.db.backends.postgresql": "django.db.backends.postgresql",
        "django.db.backends.mysql": "django.db.backends.mysql",
        "django.db.backends.sqlite3": "django.db.backends.sqlite3",
    }
    return engine_map.get(normalized, raw_engine.strip())


def database_from_url(url: str) -> dict[str, Any]:
    parsed = urlparse(url)
    engine_map = {
        "postgres": "django.db.backends.postgresql",
        "postgresql": "django.db.backends.postgresql",
        "mysql": "django.db.backends.mysql",
        "mariadb": "django.db.backends.mysql",
        "sqlite": "django.db.backends.sqlite3",
    }
    engine = engine_map.get(parsed.scheme)
    if not engine:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {parsed.scheme}")

    if engine == "django.db.backends.sqlite3":
        db_name = parsed.path or "/db.sqlite3"
        if db_name.lstrip("/") == ":memory:":
            sqlite_name: str | Path = ":memory:"
        else:
            sqlite_name = Path(db_name.lstrip("/") or "db.sqlite3")
            if not sqlite_name.is_absolute():
                sqlite_name = BASE_DIR / sqlite_name
        return {"ENGINE": engine, "NAME": sqlite_name}

    query_params = {key: value for key, value in parse_qsl(parsed.query, keep_blank_values=False)}
    options: dict[str, Any] = {}
    if engine == "django.db.backends.postgresql":
        for option_key in (
            "sslmode",
            "sslrootcert",
            "sslcert",
            "sslkey",
            "target_session_attrs",
            "application_name",
            "options",
        ):
            option_value = query_params.get(option_key)
            if option_value:
                options[option_key] = option_value

        connect_timeout = query_params.get("connect_timeout")
        if connect_timeout:
            options["connect_timeout"] = _parse_positive_int(connect_timeout, default=0)
    elif engine == "django.db.backends.mysql":
        for option_key in ("charset", "init_command"):
            option_value = query_params.get(option_key)
            if option_value:
                options[option_key] = option_value

        for timeout_key in ("connect_timeout", "read_timeout", "write_timeout"):
            timeout_value = query_params.get(timeout_key)
            if timeout_value:
                options[timeout_key] = _parse_positive_int(timeout_value, default=0)

        ssl_dict: dict[str, str] = {}
        for query_key, ssl_key in (
            ("ssl_ca", "ca"),
            ("ssl_cert", "cert"),
            ("ssl_key", "key"),
            ("ssl_cipher", "cipher"),
        ):
            ssl_value = query_params.get(query_key)
            if ssl_value:
                ssl_dict[ssl_key] = ssl_value
        if ssl_dict:
            options["ssl"] = ssl_dict

        unix_socket = query_params.get("unix_socket")
        if unix_socket:
            options["unix_socket"] = unix_socket

    db_name = unquote(parsed.path.lstrip("/"))
    if not db_name:
        raise ValueError("DATABASE_URL must include the database name in the path.")

    config: dict[str, Any] = {
        "ENGINE": engine,
        "NAME": db_name,
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
    }
    if options:
        config["OPTIONS"] = options
    return config


def database_from_env() -> dict[str, Any]:
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return database_from_url(database_url)

    db_engine = _normalize_database_engine(env_str("DB_ENGINE", default=""))
    if db_engine and db_engine not in {
        "django.db.backends.postgresql",
        "django.db.backends.mysql",
        "django.db.backends.sqlite3",
    }:
        raise ImproperlyConfigured(
            "DB_ENGINE must be one of: postgresql, mysql, mariadb, sqlite3."
        )

    discrete_vars = ["DB_ENGINE", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT"]
    if any(os.getenv(var) for var in discrete_vars):
        selected_engine = db_engine or "django.db.backends.postgresql"
        if selected_engine == "django.db.backends.sqlite3":
            db_name = env_str("DB_NAME", default="db.sqlite3")
            sqlite_name = Path(db_name)
            if not sqlite_name.is_absolute():
                sqlite_name = BASE_DIR / sqlite_name
            return {
                "ENGINE": selected_engine,
                "NAME": sqlite_name,
            }

        default_user = "root" if selected_engine == "django.db.backends.mysql" else "postgres"
        default_port = "3306" if selected_engine == "django.db.backends.mysql" else "5432"
        return {
            "ENGINE": selected_engine,
            "NAME": os.getenv("DB_NAME", "auxilio_saude"),
            "USER": os.getenv("DB_USER", default_user),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", default_port),
        }

    # Safe local fallback for first run in dev: no credentials required.
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }


SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-secret-key")

DEBUG = env_bool("DEBUG", default=False)

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", default=["127.0.0.1", "localhost"])

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

LOCAL_APPS = [
    "apps.core.apps.CoreConfig",
    "apps.acesso.apps.AcessoConfig",
    "apps.auditoria.apps.AuditoriaConfig",
    "apps.cargos.apps.CargosConfig",
    "apps.unidades.apps.UnidadesConfig",
    "apps.usuarios.apps.UsuariosConfig",
]

INSTALLED_APPS = DJANGO_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.auditoria.middleware.AuditRequestContextMiddleware",
    "apps.core.middleware.SessionInactivityTimeoutMiddleware",
    "apps.usuarios.middleware.PrimeiroAcessoSenhaMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.session_timeout_context",
                "apps.core.context_processors.ui_feedback_context",
                "apps.core.context_processors.navigation_permissions_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": _apply_database_runtime_settings(database_from_env())}

CACHES = {"default": _build_cache_from_env()}

SESSION_ENGINE = (
    "django.contrib.sessions.backends.cached_db"
    if env_bool("SESSION_USE_CACHED_DB", default=True)
    else "django.contrib.sessions.backends.db"
)
SESSION_CACHE_ALIAS = "default"

AUTHENTICATION_BACKENDS = [
    "apps.core.auth_backends.InstitutionalAdminBackend",
]
if env_bool("AD_AUTH_ENABLED", default=False):
    AUTHENTICATION_BACKENDS.append("apps.core.auth_backends.ActiveDirectoryBackend")
if env_bool("LOCAL_AUTH_FALLBACK_ENABLED", default=True):
    AUTHENTICATION_BACKENDS.append("django.contrib.auth.backends.ModelBackend")

AD_AUTH_ENABLED = env_bool("AD_AUTH_ENABLED", default=False)
LOCAL_AUTH_FALLBACK_ENABLED = env_bool("LOCAL_AUTH_FALLBACK_ENABLED", default=True)
AD_SERVER_URI = env_str("AD_SERVER_URI", default="")
AD_DOMAIN = env_str("AD_DOMAIN", default="")
AD_BIND_USERNAME_TEMPLATE = env_str("AD_BIND_USERNAME_TEMPLATE", default="{username}@{domain}")
AD_AUTH_USE_NTLM = env_bool("AD_AUTH_USE_NTLM", default=False)
AD_USE_SSL = env_bool("AD_USE_SSL", default=True)
AD_CONNECT_TIMEOUT_SECONDS = env_int("AD_CONNECT_TIMEOUT_SECONDS", default=5)
AD_SEARCH_BASE_DN = env_str("AD_SEARCH_BASE_DN", default="")
AD_SEARCH_FILTER_TEMPLATE = env_str(
    "AD_SEARCH_FILTER_TEMPLATE",
    default="(&(objectClass=user)(sAMAccountName={username}))",
)
AD_AUTO_CREATE_USER = env_bool("AD_AUTO_CREATE_USER", default=True)
AD_UPDATE_USER_FIELDS = env_bool("AD_UPDATE_USER_FIELDS", default=True)

USUARIOS_PUMA_AUTOMATION_ENABLED = env_bool("USUARIOS_PUMA_AUTOMATION_ENABLED", default=False)
USUARIOS_SGP_SYNC_STALE_TIMEOUT_MINUTES = env_int("USUARIOS_SGP_SYNC_STALE_TIMEOUT_MINUTES", default=120)
USUARIOS_PUMA_URL = env_str(
    "USUARIOS_PUMA_URL",
    default="https://www.tjsp.jus.br/RHF/Relatorios/RelatoriosWeb/Resolucao76CNJ/RelatorioNomProjetoPuma.aspx",
)
USUARIOS_PUMA_USERNAME = env_str("USUARIOS_PUMA_USERNAME", default="")
USUARIOS_PUMA_PASSWORD = env_str("USUARIOS_PUMA_PASSWORD", default="")
USUARIOS_PUMA_HEADLESS = env_bool("USUARIOS_PUMA_HEADLESS", default=True)
USUARIOS_PUMA_TIMEOUT_MS = env_int("USUARIOS_PUMA_TIMEOUT_MS", default=60000)
USUARIOS_PUMA_LOGIN_USERNAME_SELECTOR = env_str(
    "USUARIOS_PUMA_LOGIN_USERNAME_SELECTOR",
    default=(
        "input[name='txtLogin'], input[id*='txtLogin'], input[name*='Login'], "
        "input[id*='Login'], input[type='text']"
    ),
)
USUARIOS_PUMA_LOGIN_PASSWORD_SELECTOR = env_str(
    "USUARIOS_PUMA_LOGIN_PASSWORD_SELECTOR",
    default="input[name='txtSenha'], input[id*='Senha'], input[name*='Senha'], input[type='password']",
)
USUARIOS_PUMA_LOGIN_SUBMIT_SELECTOR = env_str(
    "USUARIOS_PUMA_LOGIN_SUBMIT_SELECTOR",
    default=(
        "button:has-text('Entrar'), input[type='submit'][value*='Entrar'], "
        "input[type='button'][value*='Entrar'], button[type='submit']"
    ),
)
USUARIOS_PUMA_DATA_REFERENCIA_SELECTOR = env_str(
    "USUARIOS_PUMA_DATA_REFERENCIA_SELECTOR",
    default=(
        "input[name='ctl00$ContentPlaceHolder1$ctlDataReferencia$txtData'], "
        "input[id='ctl00_ContentPlaceHolder1_ctlDataReferencia_txtData'], "
        "input[name='txtDataReferencia'], input[id*='DataReferencia'], input[name*='DataReferencia'], "
        "input[id*='DataRef'], input[name*='DataRef']"
    ),
)
USUARIOS_PUMA_LOCAL_SELECTOR = env_str(
    "USUARIOS_PUMA_LOCAL_SELECTOR",
    default=(
        "select[name='ctl00$ContentPlaceHolder1$ctlTipoLocal$ddlItem'], "
        "select[id='ctl00_ContentPlaceHolder1_ctlTipoLocal_ddlItem'], "
        "select[name='ddlLocal'], select[id*='ddlLocal'], select[name*='TipoLocal'], "
        "select[id*='TipoLocal'], select[name*='Local'], select[id*='Local']"
    ),
)
USUARIOS_PUMA_GRAU_UA_SELECTOR = env_str(
    "USUARIOS_PUMA_GRAU_UA_SELECTOR",
    default=(
        "select[name='ctl00$ContentPlaceHolder1$ctlGrauUA$ddlItem'], "
        "select[id='ctl00_ContentPlaceHolder1_ctlGrauUA_ddlItem'], "
        "select[name*='ddlGrauUA'], select[id*='ddlGrauUA'], select[name*='GrauUA'], select[id*='GrauUA']"
    ),
)
USUARIOS_PUMA_ATIVIDADE_UA_SELECTOR = env_str(
    "USUARIOS_PUMA_ATIVIDADE_UA_SELECTOR",
    default=(
        "select[name='ctl00$ContentPlaceHolder1$ctlAtividadeUA$ddlItem'], "
        "select[id='ctl00_ContentPlaceHolder1_ctlAtividadeUA_ddlItem'], "
        "select[name='ddlAtividadeUA'], select[id*='ddlAtividadeUA'], select[name*='AtividadeUA'], "
        "select[id*='AtividadeUA']"
    ),
)
USUARIOS_PUMA_VISUALIZAR_SELECTOR = env_str(
    "USUARIOS_PUMA_VISUALIZAR_SELECTOR",
    default=(
        "input[name='ctl00$ContentPlaceHolder1$btnVisualizar'], "
        "input[id='ctl00_ContentPlaceHolder1_btnVisualizar'], "
        "input[type='image'][title*='Visualizar'], input[type='submit'][value*='Visualizar'], "
        "input[id*='Visualizar'], "
        "button:has-text('Visualizar'), a:has-text('Visualizar')"
    ),
)
USUARIOS_PUMA_EXPORT_EXCEL_SELECTOR = env_str(
    "USUARIOS_PUMA_EXPORT_EXCEL_SELECTOR",
    default=(
        "input[type='image'][title*='Excel'], input[id*='ItnExcel'], "
        "input[name*='ItnExcel'], input[src*='excel']"
    ),
)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = os.getenv("LANGUAGE_CODE", "pt-br")
TIME_ZONE = os.getenv("TIME_ZONE", "America/Sao_Paulo")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "login"

EMAIL_BACKEND = env_str(
    "EMAIL_BACKEND",
    default=(
        "django.core.mail.backends.console.EmailBackend"
        if DEBUG
        else "django.core.mail.backends.smtp.EmailBackend"
    ),
)
EMAIL_HOST = env_str("EMAIL_HOST", default="localhost")
EMAIL_PORT = env_int("EMAIL_PORT", default=1025 if DEBUG else 587)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", default=not DEBUG)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", default=False)
if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured("EMAIL_USE_TLS e EMAIL_USE_SSL não podem ser True ao mesmo tempo.")
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", default=30)
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", default=EMAIL_HOST_USER or "nao-responda@tjsp.jus.br")
SERVER_EMAIL = env_str("SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)
EMAIL_SUBJECT_PREFIX = env_str("EMAIL_SUBJECT_PREFIX", default="[AuxilioSaude] ")

CORPORATE_EMAIL_DOMAINS = env_list("CORPORATE_EMAIL_DOMAINS", default=["tjsp.jus.br"])
CSRF_FAILURE_VIEW = "apps.core.error_views.csrf_failure_view"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AD_LOG_LEVEL = env_str("AD_LOG_LEVEL", default="INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        }
    },
    "loggers": {
        "apps.core.auth_backends": {
            "handlers": ["console"],
            "level": AD_LOG_LEVEL,
            "propagate": False,
        }
    },
}

from typing import Any

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403,F401

DEBUG = False

if SECRET_KEY == "dev-insecure-secret-key":  # noqa: F405
    raise ImproperlyConfigured("SECRET_KEY must be set in production.")

if DATABASES["default"]["ENGINE"] not in {  # noqa: F405
    "django.db.backends.postgresql",
    "django.db.backends.mysql",
}:
    raise ImproperlyConfigured(
        "Production requires PostgreSQL or MariaDB/MySQL configured via DATABASE_URL or DB_* variables."
    )

default_db = DATABASES["default"]  # noqa: F405
raw_options = default_db.get("OPTIONS") if isinstance(default_db, dict) else None
if not isinstance(raw_options, dict):
    raw_options = {}
    if isinstance(default_db, dict):
        default_db["OPTIONS"] = raw_options
db_options: dict[str, Any] = raw_options
db_engine = default_db.get("ENGINE") if isinstance(default_db, dict) else None
if db_engine == "django.db.backends.postgresql":
    db_options.setdefault("sslmode", os.getenv("DB_SSLMODE", "require"))  # noqa: F405
elif db_engine == "django.db.backends.mysql":
    db_options.setdefault("charset", os.getenv("DB_CHARSET", "utf8mb4"))  # noqa: F405
    ssl_options = db_options.get("ssl")
    ssl_dict: dict[str, str] = dict(ssl_options) if isinstance(ssl_options, dict) else {}
    ssl_ca = os.getenv("DB_SSL_CA", "").strip()  # noqa: F405
    ssl_cert = os.getenv("DB_SSL_CERT", "").strip()  # noqa: F405
    ssl_key = os.getenv("DB_SSL_KEY", "").strip()  # noqa: F405
    if ssl_ca:
        ssl_dict.setdefault("ca", ssl_ca)
    if ssl_cert:
        ssl_dict.setdefault("cert", ssl_cert)
    if ssl_key:
        ssl_dict.setdefault("key", ssl_key)
    if ssl_dict:
        db_options["ssl"] = ssl_dict

if (  # noqa: F405
    CACHES["default"]["BACKEND"] == "django.core.cache.backends.locmem.LocMemCache"  # noqa: F405
    and env_bool("REQUIRE_SHARED_CACHE", default=False)  # noqa: F405
):
    raise ImproperlyConfigured(
        "REQUIRE_SHARED_CACHE=True exige CACHE_URL configurada para backend compartilhado (ex.: Redis)."
    )

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=True)  # noqa: F405
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", default=31536000)  # noqa: F405
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)  # noqa: F405
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", default=True)  # noqa: F405
SECURE_REFERRER_POLICY = os.getenv("SECURE_REFERRER_POLICY", "same-origin")  # noqa: F405
SECURE_CROSS_ORIGIN_OPENER_POLICY = os.getenv("SECURE_CROSS_ORIGIN_OPENER_POLICY", "same-origin")  # noqa: F405

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = env_bool("CSRF_COOKIE_HTTPONLY", default=True)  # noqa: F405
SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")  # noqa: F405
CSRF_COOKIE_SAMESITE = os.getenv("CSRF_COOKIE_SAMESITE", "Lax")  # noqa: F405

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", default=[])  # noqa: F405
if env_bool("USE_X_FORWARDED_PROTO", default=True):  # noqa: F405
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

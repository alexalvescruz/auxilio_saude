from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured

try:
    from ldap3 import NTLM, SIMPLE, SUBTREE, Connection, Server
    from ldap3.core.exceptions import LDAPException
except ImportError:  # pragma: no cover - dependency is optional when AD auth is disabled.
    NTLM = SIMPLE = Connection = Server = SUBTREE = LDAPException = None


ADMIN_GROUP_NAME = "Administradores Institucionais"
logger = logging.getLogger("apps.core.auth_backends")


class InstitutionalAdminBackend(ModelBackend):
    """
    Permite acesso amplo para superusuários e administradores institucionais.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        # A autenticação de credenciais é delegada para backends específicos (ModelBackend ou AD).
        return None

    @staticmethod
    def _is_valid_user_for_scope_check(user_obj) -> bool:
        return bool(user_obj and user_obj.is_authenticated and user_obj.is_active)

    @staticmethod
    def _has_group_membership_cached(user_obj, *, cache_attr: str, group_name: str) -> bool:
        if not InstitutionalAdminBackend._is_valid_user_for_scope_check(user_obj):
            return False
        cached = getattr(user_obj, cache_attr, None)
        if cached is not None:
            return cached
        result = bool(user_obj.groups.filter(name=group_name).exists())
        setattr(user_obj, cache_attr, result)
        return result

    @staticmethod
    def _has_full_access(user_obj) -> bool:
        if not InstitutionalAdminBackend._is_valid_user_for_scope_check(user_obj):
            return False
        if user_obj.is_superuser:
            return True
        return InstitutionalAdminBackend._has_group_membership_cached(
            user_obj,
            cache_attr="_institutional_admin_group_access_cache",
            group_name=ADMIN_GROUP_NAME,
        )

    def has_perm(self, user_obj, perm, obj=None):
        if self._has_full_access(user_obj):
            return True
        return super().has_perm(user_obj, perm, obj=obj)

    def has_module_perms(self, user_obj, app_label):
        if self._has_full_access(user_obj):
            return True
        return super().has_module_perms(user_obj, app_label)

    def get_all_permissions(self, user_obj, obj=None):
        if not self._has_full_access(user_obj):
            return super().get_all_permissions(user_obj, obj=obj)
        if obj is not None:
            return super().get_all_permissions(user_obj, obj=obj)

        cache_name = "_institutional_admin_perm_cache"
        if not hasattr(user_obj, cache_name):
            permissions = Permission.objects.select_related("content_type").values_list(
                "content_type__app_label",
                "codename",
            )
            setattr(user_obj, cache_name, {f"{app_label}.{codename}" for app_label, codename in permissions})
        return getattr(user_obj, cache_name)


class ActiveDirectoryBackend(ModelBackend):
    @staticmethod
    def _build_server_kwargs(ad_server_uri: str) -> dict[str, Any]:
        parsed = urlparse(ad_server_uri)
        if parsed.scheme in {"ldap", "ldaps"} and parsed.hostname:
            return {
                "host": parsed.hostname,
                "port": parsed.port or (636 if parsed.scheme == "ldaps" else 389),
                "use_ssl": parsed.scheme == "ldaps",
            }
        return {"host": ad_server_uri}

    @staticmethod
    def _normalize_local_username(raw_username: str) -> str:
        username = (raw_username or "").strip()
        if "\\" in username:
            username = username.split("\\", 1)[1]
        if "@" in username:
            username = username.split("@", 1)[0]
        return username.strip().lower()

    @staticmethod
    def _build_bind_username(raw_username: str) -> str:
        username = (raw_username or "").strip()
        if "\\" in username or "@" in username:
            return username
        template = getattr(settings, "AD_BIND_USERNAME_TEMPLATE", "{username}@{domain}")
        domain = getattr(settings, "AD_DOMAIN", "").strip()
        return template.format(username=username, domain=domain)

    @staticmethod
    def _extract_ad_attrs(connection: Any, *, username: str) -> dict[str, str]:
        base_dn = getattr(settings, "AD_SEARCH_BASE_DN", "").strip()
        if not base_dn:
            return {}

        filter_template = getattr(
            settings,
            "AD_SEARCH_FILTER_TEMPLATE",
            "(&(objectClass=user)(sAMAccountName={username}))",
        )
        search_filter = filter_template.format(username=username)
        attributes = ["givenName", "sn", "mail"]
        connection.search(
            search_base=base_dn,
            search_filter=search_filter,
            search_scope=SUBTREE,
            attributes=attributes,
        )
        if not getattr(connection, "entries", None):
            return {}

        entry = connection.entries[0]
        first_name = str(getattr(entry, "givenName", "") or "").strip()
        last_name = str(getattr(entry, "sn", "") or "").strip()
        email = str(getattr(entry, "mail", "") or "").strip().lower()
        return {"first_name": first_name, "last_name": last_name, "email": email}

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not getattr(settings, "AD_AUTH_ENABLED", False):
            logger.debug("AD auth disabled; skipping ActiveDirectoryBackend.")
            return None

        if Connection is None or Server is None or LDAPException is None:
            raise ImproperlyConfigured(
                "AD_AUTH_ENABLED=True exige a dependência ldap3 instalada no ambiente."
            )

        raw_username = (username or "").strip()
        raw_password = password or ""
        if not raw_username or not raw_password:
            logger.debug("AD auth skipped: missing username or password.")
            return None

        ad_server_uri = getattr(settings, "AD_SERVER_URI", "").strip()
        if not ad_server_uri:
            raise ImproperlyConfigured("AD_AUTH_ENABLED=True exige AD_SERVER_URI configurado.")

        local_username = self._normalize_local_username(raw_username)
        if not local_username:
            logger.debug("AD auth skipped: could not normalize username '%s'.", raw_username)
            return None

        bind_username = self._build_bind_username(raw_username)
        auth_method = NTLM if getattr(settings, "AD_AUTH_USE_NTLM", False) else SIMPLE
        logger.debug(
            "AD auth attempt started: raw_username=%s local_username=%s bind_username=%s auth_method=%s server=%s",
            raw_username,
            local_username,
            bind_username,
            "NTLM" if auth_method == NTLM else "SIMPLE",
            ad_server_uri,
        )

        server_kwargs = self._build_server_kwargs(ad_server_uri)
        if "use_ssl" not in server_kwargs:
            server_kwargs["use_ssl"] = getattr(settings, "AD_USE_SSL", True)

        server = Server(
            server_kwargs["host"],
            port=server_kwargs.get("port"),
            use_ssl=server_kwargs["use_ssl"],
            connect_timeout=getattr(settings, "AD_CONNECT_TIMEOUT_SECONDS", 5),
            get_info=None,
        )

        connection = None
        try:
            connection = Connection(
                server,
                user=bind_username,
                password=raw_password,
                authentication=auth_method,
                auto_bind=True,
                receive_timeout=getattr(settings, "AD_CONNECT_TIMEOUT_SECONDS", 5),
            )
            ad_attrs = self._extract_ad_attrs(connection, username=local_username)
            logger.info(
                "AD bind successful for local_username=%s. attrs_found=%s",
                local_username,
                bool(ad_attrs),
            )
        except LDAPException:
            logger.warning(
                "AD auth failed for local_username=%s due to LDAPException.",
                local_username,
                exc_info=True,
            )
            return None
        finally:
            if connection is not None:
                connection.unbind()

        user_model = get_user_model()
        user = user_model._default_manager.filter(username__iexact=local_username).first()

        if user is None:
            if not getattr(settings, "AD_AUTO_CREATE_USER", True):
                logger.info(
                    "AD auth succeeded but local user missing and auto-create disabled: local_username=%s",
                    local_username,
                )
                return None
            user = user_model(username=local_username, is_active=True)
            user.set_unusable_password()
            logger.info("Creating local user from AD login: local_username=%s", local_username)

        if getattr(settings, "AD_UPDATE_USER_FIELDS", True):
            if ad_attrs.get("first_name"):
                user.first_name = ad_attrs["first_name"]
            if ad_attrs.get("last_name"):
                user.last_name = ad_attrs["last_name"]
            if ad_attrs.get("email"):
                user.email = ad_attrs["email"]

        if user.pk is None:
            user.save()
        elif getattr(settings, "AD_UPDATE_USER_FIELDS", True):
            user.save(update_fields=["first_name", "last_name", "email"])

        if not self.user_can_authenticate(user):
            logger.info("AD auth rejected because local user is inactive: local_username=%s", local_username)
            return None

        logger.info("AD auth success and user accepted: local_username=%s user_id=%s", local_username, user.pk)
        return user

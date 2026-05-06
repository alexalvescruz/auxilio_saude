from __future__ import annotations

from django.conf import settings
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse

from .models import UsuarioPerfil


class PrimeiroAcessoSenhaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and self._must_change_password(request):
            if not self._is_allowed_view(request):
                return redirect(reverse("usuarios:primeiro-acesso-senha"))
        return self.get_response(request)

    def _must_change_password(self, request) -> bool:
        perfil = getattr(request.user, "perfil", None)
        if perfil is None:
            perfil, _ = UsuarioPerfil.objects.get_or_create(user=request.user)
        return bool(perfil.deve_trocar_senha)

    def _is_allowed_view(self, request) -> bool:
        if request.path.startswith(settings.STATIC_URL) or request.path.startswith(settings.MEDIA_URL):
            return True

        try:
            allowed_paths = {
                reverse("usuarios:primeiro-acesso-senha"),
                reverse("logout"),
                reverse("admin:logout"),
            }
        except NoReverseMatch:
            allowed_paths = {reverse("usuarios:primeiro-acesso-senha"), reverse("logout")}

        return request.path in allowed_paths

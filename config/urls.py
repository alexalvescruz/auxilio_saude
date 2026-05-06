"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.usuarios.views import RecuperacaoSenhaCorporativaView

urlpatterns = [
    path('admin/', admin.site.urls),
    path("accounts/password_reset/", RecuperacaoSenhaCorporativaView.as_view(), name="password_reset"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("acesso/", include("apps.acesso.urls")),
    path("auditoria/", include("apps.auditoria.urls")),
    path("cargos/", include("apps.cargos.urls")),
    path("unidades/", include("apps.unidades.urls")),
    path("usuarios/", include("apps.usuarios.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler400 = "apps.core.error_views.bad_request_view"
handler403 = "apps.core.error_views.permission_denied_view"
handler404 = "apps.core.error_views.page_not_found_view"
handler500 = "apps.core.error_views.server_error_view"

from django.urls import path

from .sgp_sync_views import (
    UsuariosSGPSyncDashboardView,
    UsuariosSGPSyncDetailView,
    UsuariosSGPSyncExportCsvView,
    UsuariosSGPSyncTriggerView,
    UsuariosSGPSyncUploadView,
)
from .views import (
    MeuPerfilDetailView,
    MeuPerfilUpdateView,
    MinhaSenhaAlteracaoView,
    PrimeiroAcessoSenhaView,
    UsuarioCreateView,
    UsuarioDashboardView,
    UsuarioDetailView,
    UsuarioListView,
    UsuarioResetSenhaView,
    UsuarioRowModalPayloadView,
    UsuarioStatusToggleView,
    UsuarioUpdateView,
)

app_name = "usuarios"

urlpatterns = [
    path("", UsuarioListView.as_view(), name="usuario-list"),
    path("dashboard/", UsuarioDashboardView.as_view(), name="usuario-dashboard"),
    path("sincronizacao-sgp/", UsuariosSGPSyncDashboardView.as_view(), name="sgp-sync-dashboard"),
    path("sincronizacao-sgp/executar/", UsuariosSGPSyncTriggerView.as_view(), name="sgp-sync-trigger"),
    path("sincronizacao-sgp/upload/", UsuariosSGPSyncUploadView.as_view(), name="sgp-sync-upload"),
    path(
        "sincronizacao-sgp/execucoes/<int:pk>/",
        UsuariosSGPSyncDetailView.as_view(),
        name="sgp-sync-detail",
    ),
    path(
        "sincronizacao-sgp/execucoes/<int:pk>/exportar-csv/",
        UsuariosSGPSyncExportCsvView.as_view(),
        name="sgp-sync-export-csv",
    ),
    path("modal/<int:pk>/", UsuarioRowModalPayloadView.as_view(), name="usuario-row-modal-payload"),
    path("primeiro-acesso/senha/", PrimeiroAcessoSenhaView.as_view(), name="primeiro-acesso-senha"),
    path("novo/", UsuarioCreateView.as_view(), name="usuario-create"),
    path("<int:pk>/", UsuarioDetailView.as_view(), name="usuario-detail"),
    path("<int:pk>/editar/", UsuarioUpdateView.as_view(), name="usuario-update"),
    path("<int:pk>/status/", UsuarioStatusToggleView.as_view(), name="usuario-toggle-status"),
    path("<int:pk>/resetar-senha/", UsuarioResetSenhaView.as_view(), name="usuario-reset-senha"),
    path("meu-perfil/", MeuPerfilDetailView.as_view(), name="meu-perfil"),
    path("meu-perfil/editar/", MeuPerfilUpdateView.as_view(), name="meu-perfil-update"),
    path("meu-perfil/alterar-senha/", MinhaSenhaAlteracaoView.as_view(), name="minha-senha"),
]

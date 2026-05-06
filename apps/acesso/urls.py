from django.urls import path

from .views import (
    AcessoHomeView,
    GroupCreateView,
    GroupDetailView,
    GroupExportCsvView,
    GroupListView,
    GroupPermissionsUpdateView,
    GroupRowModalPayloadView,
    UserDetailView,
    UserExportCsvView,
    UserGroupsUpdateView,
    UserListView,
    UserRowModalPayloadView,
    UserStatusToggleView,
)

app_name = "acesso"

urlpatterns = [
    path("", AcessoHomeView.as_view(), name="home"),
    path("grupos/", GroupListView.as_view(), name="group-list"),
    path("grupos/exportar-csv/", GroupExportCsvView.as_view(), name="group-export-csv"),
    path("grupos/modal/<int:pk>/", GroupRowModalPayloadView.as_view(), name="group-row-modal-payload"),
    path("grupos/novo/", GroupCreateView.as_view(), name="group-create"),
    path("grupos/<int:pk>/", GroupDetailView.as_view(), name="group-detail"),
    path("grupos/<int:pk>/editar/", GroupPermissionsUpdateView.as_view(), name="group-edit"),
    path("usuarios/", UserListView.as_view(), name="user-list"),
    path("usuarios/exportar-csv/", UserExportCsvView.as_view(), name="user-export-csv"),
    path("usuarios/modal/<int:pk>/", UserRowModalPayloadView.as_view(), name="user-row-modal-payload"),
    path("usuarios/<int:pk>/", UserDetailView.as_view(), name="user-detail"),
    path("usuarios/<int:pk>/status/", UserStatusToggleView.as_view(), name="user-toggle-status"),
    path("usuarios/<int:pk>/grupos/", UserGroupsUpdateView.as_view(), name="user-groups-edit"),
]


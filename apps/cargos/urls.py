from django.urls import path

from .views import (
    CargoCreateView,
    CargoDashboardView,
    CargoDetailView,
    CargoListView,
    CargoRowModalPayloadView,
    CargoStatusToggleView,
    CargoUpdateView,
)

app_name = "cargos"

urlpatterns = [
    path("dashboard/", CargoDashboardView.as_view(), name="cargo-dashboard"),
    path("", CargoListView.as_view(), name="cargo-list"),
    path("modal/<int:pk>/", CargoRowModalPayloadView.as_view(), name="cargo-row-modal-payload"),
    path("novo/", CargoCreateView.as_view(), name="cargo-create"),
    path("<int:pk>/", CargoDetailView.as_view(), name="cargo-detail"),
    path("<int:pk>/editar/", CargoUpdateView.as_view(), name="cargo-update"),
    path("<int:pk>/status/", CargoStatusToggleView.as_view(), name="cargo-toggle-status"),
]

from django.urls import path

from .views import (
    UnidadeCreateView,
    UnidadeDashboardView,
    UnidadeDetailView,
    UnidadeListView,
    UnidadeRowModalPayloadView,
    UnidadeStatusToggleView,
    UnidadeUpdateView,
)

app_name = "unidades"

urlpatterns = [
    path("dashboard/", UnidadeDashboardView.as_view(), name="unidade-dashboard"),
    path("", UnidadeListView.as_view(), name="unidade-list"),
    path("modal/<int:pk>/", UnidadeRowModalPayloadView.as_view(), name="unidade-row-modal-payload"),
    path("nova/", UnidadeCreateView.as_view(), name="unidade-create"),
    path("<int:pk>/", UnidadeDetailView.as_view(), name="unidade-detail"),
    path("<int:pk>/editar/", UnidadeUpdateView.as_view(), name="unidade-update"),
    path("<int:pk>/status/", UnidadeStatusToggleView.as_view(), name="unidade-toggle-status"),
]

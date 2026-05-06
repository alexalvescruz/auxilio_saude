from django.urls import path

from .views import (
    AuditDashboardView,
    AuditEventDetailView,
    AuditEventListView,
    AuditEventRowModalPayloadView,
)

app_name = "auditoria"

urlpatterns = [
    path("dashboard/", AuditDashboardView.as_view(), name="dashboard"),
    path("", AuditEventListView.as_view(), name="event-list"),
    path("modal/<int:pk>/", AuditEventRowModalPayloadView.as_view(), name="event-row-modal-payload"),
    path("<int:pk>/", AuditEventDetailView.as_view(), name="event-detail"),
]

from django.urls import path

from .views import HealthReadyView, HomeView, SystemParametersUpdateView

app_name = "core"

urlpatterns = [
    path("health/ready/", HealthReadyView.as_view(), name="health-ready"),
    path("", HomeView.as_view(), name="home"),
    path("parametros/", SystemParametersUpdateView.as_view(), name="system-parameters"),
]


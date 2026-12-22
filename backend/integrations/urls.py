from django.urls import path

from . import views

app_name = "integrations"
urlpatterns = [
    path("administration/synchronisations/", views.runs, name="runs"),
    path("administration/synchronisations/<int:pk>/", views.run_detail, name="run"),
]

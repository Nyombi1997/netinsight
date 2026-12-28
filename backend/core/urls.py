from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("api/activite/", views.activity, name="activity"),
    path("recherche/", views.search, name="search"),
    path("api/notifications/", views.notifications, name="notifications"),
    path("administration/parametres/", views.settings_view, name="settings"),
]

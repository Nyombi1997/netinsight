from django.urls import path

from . import views

app_name = "configurations"
urlpatterns = [
    path("changements/", views.changes, name="changes"),
    path("changements/<int:pk>/", views.change_detail, name="change"),
    path("versions/<int:pk>/", views.version_view, name="version"),
    path("configurations/services/", views.services, name="services"),
    path("configurations/recherche/", views.search, name="search"),
]

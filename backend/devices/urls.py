from django.urls import path

from . import views

app_name = "devices"
urlpatterns = [
    path("equipements/", views.device_list, name="list"),
    path("equipements/export.csv", views.device_export, name="export"),
    path("equipements/<int:pk>/", views.device_detail, name="detail"),
    path("equipements/<int:pk>/<slug:tab>/", views.device_detail, name="tab"),
    path("sauvegardes/", views.backups, name="backups"),
    path("anomalies/", views.anomalies, name="anomalies"),
    path("zones/", views.zones, name="zones"),
    path("zones/regions/<int:pk>/", views.region_detail, name="region"),
    path("zones/sites/<int:pk>/", views.site_detail, name="site"),
]

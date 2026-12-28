from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import health
from capacities.views import capacity_view
from dashboard.views import dashboard, dashboard_data, latest

urlpatterns = [
    path("health/live/", health.live),
    path("health/ready/", health.ready),
    path("admin/", admin.site.urls),

    path(
        "connexion/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,
        ),
        name="login",
    ),

    path(
        "deconnexion/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),

    path("capacites/", capacity_view, name="capacities"),
    path("capacites/actualiser/", capacity_view, name="capacity_poll"),
    path("", dashboard, name="dashboard"),
    path("api/derniers-changements/", latest, name="dashboard_latest"),
    path("api/tableau-de-bord/", dashboard_data, name="dashboard_data"),
    path("", include("core.urls")),
    path("", include("devices.urls")),
    path("", include("configurations.urls")),
    path("", include("audit.urls")),
    path("", include("accounts.urls")),
    path("", include("integrations.urls")),
]

admin.site.site_header = "NetInsight by Liquid IT — administration technique"
admin.site.site_title = "Administration"
admin.site.index_title = "Administration technique du portail"

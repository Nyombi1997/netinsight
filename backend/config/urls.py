from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path
from dashboard.views import dashboard

urlpatterns = [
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

    path("", dashboard, name="dashboard"),
]

admin.site.site_header = "Config Portal"
admin.site.site_title = "Administration"
admin.site.index_title = "Administration du portail"

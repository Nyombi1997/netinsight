from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("compte/", views.profile, name="profile"),
    path("compte/mot-de-passe/", views.password_change, name="password_change"),
    path("administration/utilisateurs/", views.user_list, name="users"),
    path("administration/utilisateurs/nouveau/", views.user_edit, name="user_add"),
    path("administration/utilisateurs/<int:pk>/", views.user_edit, name="user_edit"),
    path("administration/utilisateurs/<int:pk>/mot-de-passe/", views.user_password, name="user_password"),
    path("administration/utilisateurs/<int:pk>/activite/", views.user_activity, name="user_activity"),
]

from django.urls import path

from . import views

app_name = "audit"
urlpatterns = [
    path("connexions-reseau/", views.network_connections, name="network_connections"),
    path("audit/", views.review_list, name="reviews"),
    path("audit/changements/<int:pk>/justifier/", views.justify, name="justify"),
    path("audit/changements/<int:pk>/decision/", views.decide, name="decide"),
    path("audit/fenetres/", views.window_list, name="windows"),
    path("audit/fenetres/nouvelle/", views.window_edit, name="window_add"),
    path("audit/fenetres/<int:pk>/", views.window_edit, name="window_edit"),
    path("audit/fenetres/<int:pk>/supprimer/", views.window_delete, name="window_delete"),
    path("administration/journal/", views.journal, name="journal"),
    path("administration/connexions/", views.connections, name="connections"),
    path("intervenants/", views.operator_list, name="operators"),
    path("intervenants/<int:pk>/", views.operator_detail, name="operator_detail"),
]

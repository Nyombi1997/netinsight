"""Administration technique (Django Admin) du module d'audit.

Le journal d'audit et l'historique des statuts sont en lecture seule.
Les sources, intervenants et fenêtres restent modifiables par les
administrateurs techniques (permissions Django).
"""

from django.contrib import admin

from core.admin import ReadOnlyAdmin

from .models import (AuditEvent, ChangeAttribution, ChangeReview, ChangeReviewTransition, DeviceAccessEvent,
                     LogSource, MaintenanceWindow, NetworkAccount, Operator)


@admin.register(AuditEvent)
class AuditEventAdmin(ReadOnlyAdmin):
    list_display = ("occurred_at", "username", "role", "action", "outcome", "ip_address", "object_repr")
    list_filter = ("action", "outcome")
    search_fields = ("username", "object_repr", "=ip_address")
    date_hierarchy = "occurred_at"


@admin.register(ChangeReviewTransition)
class ChangeReviewTransitionAdmin(ReadOnlyAdmin):
    list_display = ("occurred_at", "review", "from_status", "to_status", "username")
    list_select_related = ("review",)


@admin.register(ChangeReview)
class ChangeReviewAdmin(ReadOnlyAdmin):
    list_display = ("version", "status", "ticket_reference", "declared_by_name", "decided_by_name", "is_demo")
    list_filter = ("status", "is_demo")
    list_select_related = ("version",)
    search_fields = ("ticket_reference",)


@admin.register(ChangeAttribution)
class ChangeAttributionAdmin(ReadOnlyAdmin):
    list_display = ("version", "level", "method", "operator", "account_name", "intervention_at", "is_demo")
    list_filter = ("level", "method", "is_demo")
    list_select_related = ("version", "operator")


@admin.register(DeviceAccessEvent)
class DeviceAccessEventAdmin(ReadOnlyAdmin):
    list_display = ("occurred_at", "device_name", "account_name", "kind", "source", "is_demo")
    list_filter = ("kind", "source", "is_demo")
    search_fields = ("device_name", "account_name")
    date_hierarchy = "occurred_at"


@admin.register(LogSource)
class LogSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "is_enabled", "is_demo", "last_event_at")
    list_filter = ("kind", "is_enabled", "is_demo")


@admin.register(Operator)
class OperatorAdmin(admin.ModelAdmin):
    list_display = ("display_name", "team", "user", "is_active", "is_demo")
    list_filter = ("is_active", "is_demo", "team")
    search_fields = ("display_name",)


@admin.register(NetworkAccount)
class NetworkAccountAdmin(admin.ModelAdmin):
    list_display = ("username", "operator", "is_demo")
    search_fields = ("username",)


@admin.register(MaintenanceWindow)
class MaintenanceWindowAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "site", "weekdays", "start_time", "end_time", "is_active")
    list_filter = ("is_active",)

from django.contrib import admin

from core.admin import ReadOnlyAdmin, ReadOnlyInline

from .models import (
    CollectionResult,
    OxidizedNode,
    SourceMatch,
    SourceState,
    SyncAnomaly,
    SyncRun,
    SyncStep,
)


@admin.register(OxidizedNode)
class OxidizedNodeAdmin(ReadOnlyAdmin):
    list_display = ("full_name", "ip", "model", "group", "collection_status", "last_attempt_at",
                    "last_success_at", "last_duration", "is_present")
    list_filter = ("collection_status", "is_present", "model", "group")
    search_fields = ("name", "full_name", "ip")


@admin.register(CollectionResult)
class CollectionResultAdmin(ReadOnlyAdmin):
    list_display = ("node", "attempt_at", "raw_status", "outcome", "duration", "observed_at")
    list_filter = ("outcome", "raw_status")
    list_select_related = ("node",)
    search_fields = ("node__name", "node__ip")
    date_hierarchy = "attempt_at"


@admin.register(SourceMatch)
class SourceMatchAdmin(ReadOnlyAdmin):
    list_display = ("node", "device", "method", "status", "is_active", "is_manual", "updated_at")
    list_filter = ("status", "method", "is_active", "is_manual")
    list_select_related = ("node", "device")
    search_fields = ("node__name", "node__ip", "device__name", "device__primary_ip")
    filter_horizontal = ()


@admin.register(SourceState)
class SourceStateAdmin(ReadOnlyAdmin):
    list_display = ("source", "last_status", "last_attempt_at", "last_success_at",
                    "consecutive_failures", "last_error")


class SyncStepInline(ReadOnlyInline):
    model = SyncStep
    fields = ("source", "status", "analysed", "created", "updated", "unchanged", "anomalies",
              "error_message", "started_at", "finished_at")
    readonly_fields = fields
    show_change_link = False


@admin.register(SyncRun)
class SyncRunAdmin(ReadOnlyAdmin):
    list_display = ("id", "started_at", "duration_display", "status", "trigger", "sources",
                    "analysed", "created", "updated", "unchanged", "anomalies", "is_demo")
    list_filter = ("status", "trigger", "is_demo", "full")
    date_hierarchy = "started_at"
    inlines = [SyncStepInline]

    @admin.display(description="durée (s)")
    def duration_display(self, obj):
        return f"{obj.duration:.1f}" if obj.duration is not None else "-"


@admin.register(SyncAnomaly)
class SyncAnomalyAdmin(ReadOnlyAdmin):
    list_display = ("kind", "severity", "message", "is_open", "stage", "occurrences",
                    "last_seen_at")
    list_filter = ("is_open", "severity", "kind", "stage")
    list_select_related = ("device", "node")
    search_fields = ("message", "device__name", "node__name", "config_path")

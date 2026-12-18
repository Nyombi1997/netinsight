from django.contrib import admin

from core.admin import ReadOnlyAdmin

from .models import Device, DeviceType, Manufacturer, Region, Site


@admin.register(Region)
class RegionAdmin(ReadOnlyAdmin):
    list_display = ("name", "slug", "netbox_id", "last_seen_at")
    search_fields = ("name", "slug")


@admin.register(Site)
class SiteAdmin(ReadOnlyAdmin):
    list_display = ("name", "region", "netbox_id", "last_seen_at")
    list_filter = ("region",)
    list_select_related = ("region",)
    search_fields = ("name", "slug")


@admin.register(Manufacturer)
class ManufacturerAdmin(ReadOnlyAdmin):
    list_display = ("name", "slug", "netbox_id")
    search_fields = ("name",)


@admin.register(DeviceType)
class DeviceTypeAdmin(ReadOnlyAdmin):
    list_display = ("model", "manufacturer", "netbox_id")
    list_filter = ("manufacturer",)
    list_select_related = ("manufacturer",)
    search_fields = ("model", "slug")


@admin.register(Device)
class DeviceAdmin(ReadOnlyAdmin):
    list_display = (
        "__str__", "site", "primary_ip", "collection_ip", "status",
        "collection_status", "last_success_at", "last_change_at", "version_count",
        "in_netbox", "in_oxidized", "in_git",
    )
    list_filter = (
        "status", "collection_status", "identification_status",
        ("site__region", admin.RelatedOnlyFieldListFilter),
        ("site", admin.RelatedOnlyFieldListFilter),
        ("device_type__manufacturer", admin.RelatedOnlyFieldListFilter),
        "in_netbox", "in_oxidized", "in_git",
    )
    list_select_related = ("site", "site__region", "device_type", "device_type__manufacturer")
    search_fields = ("name", "primary_ip", "collection_ip", "serial", "=netbox_id")
    ordering = ("name", "id")
    date_hierarchy = None
    fieldsets = (
        ("Identité", {"fields": ("name", "normalized_name", "netbox_id", "source_key", "status",
                                 "identification_status")}),
        ("NetBox", {"fields": ("site", "device_type", "role", "platform", "serial", "primary_ip",
                               "netbox_status_label", "netbox_last_updated")}),
        ("Collecte Oxidized", {"fields": ("collection_ip", "oxidized_model", "collection_status",
                                          "last_attempt_at", "last_attempt_status",
                                          "last_success_at", "last_collection_duration")}),
        ("Historique Git", {"fields": ("last_change_at", "version_count", "lines_added_total",
                                       "lines_removed_total")}),
        ("Présence", {"fields": ("in_netbox", "in_oxidized", "in_git", "first_seen_at",
                                 "last_seen_at", "netbox_missing_since", "archived_at")}),
    )

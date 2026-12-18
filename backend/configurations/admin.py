from django.contrib import admin

from core.admin import ReadOnlyAdmin

from .models import ChangeStatistic, ConfigFile, ConfigVersion, GitCommit


@admin.register(GitCommit)
class GitCommitAdmin(ReadOnlyAdmin):
    list_display = ("short_hash", "committed_at", "files_changed", "is_reachable")
    list_filter = ("is_reachable",)
    search_fields = ("=hash",)
    date_hierarchy = "committed_at"

    @admin.display(description="hash", ordering="hash")
    def short_hash(self, obj):
        return obj.hash[:12]


@admin.register(ConfigFile)
class ConfigFileAdmin(ReadOnlyAdmin):
    list_display = ("path", "node", "is_present", "version_count", "last_commit_at",
                    "lines_added_total", "lines_removed_total", "renamed_from")
    list_filter = ("is_present",)
    list_select_related = ("node", "renamed_from")
    search_fields = ("path", "node__name", "node__ip")


@admin.register(ConfigVersion)
class ConfigVersionAdmin(ReadOnlyAdmin):
    list_display = ("config_file", "commit", "committed_at", "change_type", "lines_added",
                    "lines_removed", "previous_path")
    list_filter = ("change_type",)
    list_select_related = ("config_file", "commit")
    search_fields = ("config_file__path", "=commit__hash")
    date_hierarchy = "committed_at"
    raw_id_fields = ("previous_version",)


@admin.register(ChangeStatistic)
class ChangeStatisticAdmin(ReadOnlyAdmin):
    list_display = ("day", "config_file", "versions", "lines_added", "lines_removed")
    list_select_related = ("config_file",)
    search_fields = ("config_file__path",)
    date_hierarchy = "day"

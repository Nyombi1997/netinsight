from django.contrib import admin

from .models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "job_title", "updated_at")
    search_fields = ("user__username", "job_title")
    filter_horizontal = ("allowed_regions", "allowed_sites")

from django.contrib import admin
from core.permissions import user_scope
from .models import Binding, Rule


class Restricted(admin.ModelAdmin):
    def allowed(self, request):
        return request.user.has_perm(self.permission) and not any(user_scope(request.user))

    def has_module_permission(self, request):
        return self.allowed(request)

    def has_view_permission(self, request, obj=None):
        return self.allowed(request)

    has_change_permission = has_view_permission
    has_add_permission = has_module_permission

    def save_model(self, request, obj, form, change):
        from audit.models import AuditEvent
        from audit.services import require_audit
        super().save_model(request, obj, form, change)
        require_audit(AuditEvent.Action.SETTINGS_CHANGE, request=request, obj=obj,
                      message="Capacités · modification" if change else "Capacités · création")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Binding)
class Validation(Restricted):
    permission = "capacities.validate"
    list_display = ("device", "interface", "service", "reference", "start", "end")

    def allowed(self, request):
        return super().allowed(request) and request.user.has_perm("capacities.identities")


@admin.register(Rule)
class Rules(Restricted):
    permission = "capacities.rules"
    list_display = ("prefix", "category", "threshold", "percent")

from django.contrib import admin

from .models import AuditEvent, CareAssignment


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("at", "username", "method", "path", "status", "milliseconds", "request_id")
    list_filter = ("status", "method")
    search_fields = ("username", "path", "request_id")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CareAssignment)
class CareAssignmentAdmin(admin.ModelAdmin):
    list_display = ("user", "patient", "reason", "expires_at", "created_at")
    list_filter = ("user",)
    list_select_related = ("user", "patient")
    raw_id_fields = ("patient",)

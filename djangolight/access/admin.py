from django.contrib import admin

from access.models import TicketUsage


@admin.register(TicketUsage)
class TicketUsageAdmin(admin.ModelAdmin):
    """Entries are recorded by the entry check only; the admin shows them and never edits them."""
    list_display = ("ticket", "match", "scanned_at")
    list_filter = ("match",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

from django.contrib import admin

from ticketing.models import Purchase, Ticket


class ReadOnlyAdmin(admin.ModelAdmin):
    """Ticketing data is written by the services only; the admin just shows it."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Ticket)
class TicketAdmin(ReadOnlyAdmin):
    list_display = ("ticket_number", "kind", "status", "match", "competition", "customer_type", "price")
    list_filter = ("kind", "status", "customer_type")
    search_fields = ("ticket_number",)


@admin.register(Purchase)
class PurchaseAdmin(ReadOnlyAdmin):
    list_display = ("id", "purchased_at", "channel", "payment_method", "total")
    list_filter = ("channel", "payment_method")

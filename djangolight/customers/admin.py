from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Customer


class CustomerAdmin(UserAdmin):
    model = Customer
    # Account Status and staff flag are set by management commands and seeds only (AGENTS.md), so read-only here
    fieldsets = UserAdmin.fieldsets + (
        (None, {'fields': ('customer_type',)}),
    )
    readonly_fields = ("customer_type", "is_staff")


# Register your custom admin with the Customer model
admin.site.register(Customer, CustomerAdmin)

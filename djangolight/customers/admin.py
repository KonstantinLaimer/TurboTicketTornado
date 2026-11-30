from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Customer


class CustomerAdmin(UserAdmin):
    model = Customer
    # the Account Status is maintained by the management commands; the admin only shows it
    fieldsets = UserAdmin.fieldsets + (
        (None, {'fields': ('customer_type',)}),
    )


# Register your custom admin with the Customer model
admin.site.register(Customer, CustomerAdmin)

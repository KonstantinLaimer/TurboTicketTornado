from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin

from core.domain import CustomerType
from .models import Customer


class CustomerAdmin(UserAdmin):
    model = Customer
    # the Account Status (customer type) may be changed here by an admin with the change permission (AGENTS.md,
    # exception 3); the registration form still creates REGULAR only. The staff flag stays command-only.
    fieldsets = UserAdmin.fieldsets + (
        ("Account Status", {'fields': ('customer_type',)}),
    )
    readonly_fields = ("is_staff",)
    list_display = ("username", "email", "first_name", "last_name", "customer_type", "is_staff")
    list_filter = UserAdmin.list_filter + ("customer_type",)
    actions = ["make_regular", "make_reduced_price", "make_fan_club_member"]

    def _set_customer_type(self, request, queryset, customer_type: CustomerType):
        count = queryset.update(customer_type=customer_type)
        self.message_user(request, f"{count} customer(s) set to {customer_type.label}.", messages.SUCCESS)

    @admin.action(description="Set Account Status: Regular", permissions=["change"])
    def make_regular(self, request, queryset):
        self._set_customer_type(request, queryset, CustomerType.REGULAR)

    @admin.action(description="Set Account Status: Reduced price", permissions=["change"])
    def make_reduced_price(self, request, queryset):
        self._set_customer_type(request, queryset, CustomerType.REDUCED_PRICE)

    @admin.action(description="Set Account Status: Fan club member (Fan Sector)", permissions=["change"])
    def make_fan_club_member(self, request, queryset):
        self._set_customer_type(request, queryset, CustomerType.FAN_CLUB_MEMBER)


admin.site.register(Customer, CustomerAdmin)

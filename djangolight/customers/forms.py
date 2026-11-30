from django.contrib.auth.forms import UserCreationForm

from customers.models import Customer


class SignupForm(UserCreationForm):
    """Registration always creates a REGULAR customer: customer_type and is_staff are not in the form (ADR 0001, AGENTS.md)."""

    class Meta(UserCreationForm.Meta):
        model = Customer
        fields = ("username", "email")

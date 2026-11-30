from django.db import models

from core.domain import CustomerType
from core.models import Customer as CoreCustomer
from customers.managers import CustomerManager


# this is the concrete model that we will use for the project.
# we are using the Customer model for authentication (settings.AUTH_USER_MODEL), so it builds on AbstractUser.
# for this project, only add nullable fields or fields with a default to the customer,
# otherwise you could run into trouble with creating superusers.
class Customer(CoreCustomer):
    objects: CustomerManager = CustomerManager()

    # the Account Status (ADR 0001): decides whether the customer may buy tickets for the Fan Sector.
    # it is set by a management command or the seed, never by the registration form.
    customer_type = models.CharField(max_length=20, choices=CustomerType.choices, default=CustomerType.REGULAR)

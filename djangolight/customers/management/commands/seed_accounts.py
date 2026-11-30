import os

from django.core.management.base import BaseCommand, CommandError

from core.domain import CustomerType
from customers.models import Customer

# one test account per Customer Type, plus a Box Office Clerk. The shared password comes from the .env file
# (TEST_ACCOUNT_PASSWORD), it is for the local test setup only.
TEST_ACCOUNTS = [
    ("alice", CustomerType.REGULAR, False),
    ("bob", CustomerType.REDUCED_PRICE, False),
    ("fan", CustomerType.FAN_CLUB_MEMBER, False),
    ("clerk", CustomerType.REGULAR, True),
]


class Command(BaseCommand):
    help = "Creates the test accounts (one per Customer Type, one Box Office Clerk). Idempotent."

    def handle(self, *args, **options):
        password = os.environ.get("TEST_ACCOUNT_PASSWORD")
        if not password:
            raise CommandError("set TEST_ACCOUNT_PASSWORD in the .env file first (see .env.example)")
        for username, customer_type, is_staff in TEST_ACCOUNTS:
            customer, created = Customer.objects.get_or_create(username=username)
            customer.customer_type = customer_type
            customer.is_staff = is_staff
            if created:
                customer.set_password(password)
            customer.save()
            self.stdout.write(f"{username}: {customer_type}{' (box office clerk)' if is_staff else ''}")

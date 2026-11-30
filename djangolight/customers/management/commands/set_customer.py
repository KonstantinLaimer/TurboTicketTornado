from django.core.management.base import BaseCommand, CommandError

from core.domain import CustomerType
from customers.models import Customer


class Command(BaseCommand):
    help = ("Sets the Account Status (customer type) and the staff flag of a customer. Registration always creates "
            "REGULAR customers, so these values are only changed here.")

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--type", choices=[t.value for t in CustomerType], dest="customer_type")
        staff = parser.add_mutually_exclusive_group()
        staff.add_argument("--staff", action="store_true", help="make the customer a Box Office Clerk")
        staff.add_argument("--no-staff", action="store_true", help="remove the Box Office Clerk role")

    def handle(self, *args, **options):
        customer = Customer.objects.filter(username=options["username"]).first()
        if customer is None:
            raise CommandError(f"no customer named {options['username']!r}")
        if options["customer_type"]:
            customer.customer_type = options["customer_type"]
        if options["staff"]:
            customer.is_staff = True
        if options["no_staff"]:
            customer.is_staff = False
        customer.save()
        self.stdout.write(f"{customer.username}: type={customer.customer_type} staff={customer.is_staff}")

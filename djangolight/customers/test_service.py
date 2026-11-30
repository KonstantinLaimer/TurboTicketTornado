from django.test import TestCase

from core.domain import CustomerType
from core.interfaces import Customers
from customers.models import Customer
from customers.services import CustomerService


class TestCustomerService(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(username="alice", email="alice@example.com")
        self.customer_service = CustomerService()

    def test_satisfies_customers(self):
        self.assertIsInstance(self.customer_service, Customers)

    def test_new_customer_is_regular(self):
        self.assertEqual(self.customer.customer_type, CustomerType.REGULAR)

    def test_find_customer_returns_the_account_status(self):
        Customer.objects.filter(pk=self.customer.pk).update(customer_type=CustomerType.FAN_CLUB_MEMBER)

        info = self.customer_service.find_customer("alice")

        self.assertEqual(info.customer_type, CustomerType.FAN_CLUB_MEMBER)
        self.assertEqual(info.username, "alice")
        self.assertFalse(info.is_staff)

    def test_find_unknown_customer_returns_none(self):
        self.assertIsNone(self.customer_service.find_customer("nobody"))

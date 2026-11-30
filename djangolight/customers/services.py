from typing import Optional

from core.domain import CustomerInfo
from customers.models import Customer


# adapter for the Customers interface, backed by the customers app's model
class CustomerService:
    def __init__(self, repo=None):
        # default to Customer.objects, but allow tests to pass a fake
        self.repo = repo or Customer.objects

    def get_by_username(self, username: str) -> Optional[Customer]:
        return self.repo.get_by_username(username=username)

    def find_customer(self, username: str) -> Optional[CustomerInfo]:
        customer: Optional[Customer] = self.get_by_username(username=username)
        return self._info(customer) if customer else None

    def get_customer(self, customer_id: int) -> Optional[CustomerInfo]:
        customer = self.repo.filter(pk=customer_id).first()
        return self._info(customer) if customer else None

    def lock_customer(self, customer_id: int) -> CustomerInfo:
        # ADR 0003: the customer row is locked first, so that the ticket limit check is serialized per customer.
        # Must run inside transaction.atomic(), otherwise the lock is released immediately.
        return self._info(self.repo.select_for_update().get(pk=customer_id))

    @staticmethod
    def _info(customer: Customer) -> CustomerInfo:
        return CustomerInfo(id=customer.id, username=customer.username, email=customer.email,
                            first_name=customer.first_name, last_name=customer.last_name,
                            customer_type=customer.customer_type, is_staff=customer.is_staff)

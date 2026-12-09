from django.test import TestCase
from django.urls import reverse

from core.domain import CustomerType
from customers.models import Customer


class CustomerAdminTests(TestCase):
    def setUp(self):
        self.admin_user = Customer.objects.create_superuser("root", "root@example.com", "pw")
        self.client.force_login(self.admin_user)
        self.alice = Customer.objects.create_user("alice", "alice@example.com", "pw")
        self.bob = Customer.objects.create_user("bob", "bob@example.com", "pw")

    def run_action(self, action: str, *customers: Customer):
        return self.client.post(reverse("admin:customers_customer_changelist"),
                                {"action": action, "_selected_action": [c.pk for c in customers]}, follow=True)

    def test_action_sets_fan_club_member(self):
        self.run_action("make_fan_club_member", self.alice, self.bob)

        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.customer_type, CustomerType.FAN_CLUB_MEMBER)
        self.assertEqual(self.bob.customer_type, CustomerType.FAN_CLUB_MEMBER)

    def test_actions_set_reduced_price_and_back_to_regular(self):
        self.run_action("make_reduced_price", self.alice)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.customer_type, CustomerType.REDUCED_PRICE)

        self.run_action("make_regular", self.alice)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.customer_type, CustomerType.REGULAR)

    def test_customer_type_is_editable_in_the_change_form(self):
        url = reverse("admin:customers_customer_change", args=[self.alice.pk])
        form = self.client.get(url).context["adminform"].form

        self.assertIn("customer_type", form.fields)
        self.assertNotIn("is_staff", form.fields)

    def test_staff_without_change_permission_cannot_change_the_type(self):
        clerk = Customer.objects.create_user("clerk", "clerk@example.com", "pw", is_staff=True)
        self.client.force_login(clerk)

        self.run_action("make_fan_club_member", self.alice)

        self.alice.refresh_from_db()
        self.assertEqual(self.alice.customer_type, CustomerType.REGULAR)

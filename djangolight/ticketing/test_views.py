from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from core.domain import PaymentMethod, TicketStatus
from customers.models import Customer
from swd_django_demo.fixtures import NOW, build_stadium, seat_ids
from ticketing.models import Purchase, Ticket


class ChannelEntryTests(TestCase):
    """The URL fixes the Sales Channel, and the channel fixes who may enter (AGENTS.md, Kanal-Matrix)."""

    def setUp(self):
        self.data = build_stadium()
        patcher = mock.patch("django.utils.timezone.now", return_value=NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_online_channels_send_anonymous_visitors_to_the_login(self):
        for prefix in ("/shop/", "/app/", "/kiosk/"):
            response = self.client.get(prefix)
            self.assertRedirects(response, "/accounts/login/?next=" + prefix, fetch_redirect_response=False)

    def test_the_box_office_needs_a_login_and_a_staff_flag(self):
        self.assertEqual(self.client.get("/box-office/").status_code, 302)

        self.client.force_login(self.data.customers["alice"])
        self.assertEqual(self.client.get("/box-office/").status_code, 403)

        self.client.force_login(self.data.customers["clerk"])
        self.assertEqual(self.client.get("/box-office/").status_code, 200)

    def test_the_match_list_shows_the_planned_matches(self):
        self.client.force_login(self.data.customers["alice"])

        response = self.client.get("/shop/")

        self.assertContains(response, "Home FC")
        self.assertContains(response, reverse("web:select_match", kwargs={"match_id": self.data.match.pk}))


class WebSalesFlowTests(TestCase):
    def setUp(self):
        self.data = build_stadium()
        patcher = mock.patch("django.utils.timezone.now", return_value=NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hold(self, username, channel_prefix, seats, buyer=None):
        self.client.force_login(self.data.customers[username])
        data = {"seat": seats}
        if buyer is not None:
            data["buyer"] = buyer
        return self.client.post(f"{channel_prefix}matches/{self.data.match.pk}/", data)

    def test_a_customer_holds_seats_and_checks_out_with_card_on_the_web(self):
        seats = seat_ids(self.data.sectors["A"])[:2]
        response = self.hold("alice", "/shop/", [str(s) for s in seats])
        self.assertRedirects(response, "/shop/checkout/", fetch_redirect_response=False)

        response = self.client.post("/shop/checkout/", {"payment": PaymentMethod.CARD})

        purchase = Purchase.objects.get()
        self.assertRedirects(response, f"/shop/purchases/{purchase.pk}/", fetch_redirect_response=False)
        page = self.client.get(response.url)
        self.assertContains(page, "TTT-")
        self.assertContains(page, "<svg")  # the QR code
        self.assertEqual(Ticket.objects.filter(status=TicketStatus.SOLD, purchase=purchase).count(), 2)

    def test_cash_is_refused_on_the_web_and_nothing_is_sold(self):
        seats = seat_ids(self.data.sectors["A"])[:1]
        self.hold("alice", "/shop/", [str(s) for s in seats])

        response = self.client.post("/shop/checkout/", {"payment": PaymentMethod.CASH})

        self.assertRedirects(response, "/shop/checkout/", fetch_redirect_response=False)
        self.assertFalse(Purchase.objects.exists())
        self.assertEqual(Ticket.objects.get().status, TicketStatus.RESERVED)

    def test_the_app_entry_point_uses_the_same_flow_and_the_app_channel(self):
        seats = seat_ids(self.data.sectors["A"])[:1]
        self.hold("alice", "/app/", [str(s) for s in seats])
        self.client.post("/app/checkout/", {"payment": PaymentMethod.CARD})

        self.assertEqual(Purchase.objects.get().channel, "APP")

    def test_a_customer_cannot_open_the_purchase_of_another_customer(self):
        seats = seat_ids(self.data.sectors["A"])[:1]
        self.hold("alice", "/shop/", [str(s) for s in seats])
        self.client.post("/shop/checkout/", {"payment": PaymentMethod.CARD})
        purchase = Purchase.objects.get()

        self.client.force_login(self.data.customers["bob"])
        response = self.client.get(f"/shop/purchases/{purchase.pk}/")

        self.assertEqual(response.status_code, 403)

    def test_the_fan_sector_is_refused_for_a_regular_customer_with_a_message(self):
        seats = seat_ids(self.data.sectors["C"])[:1]
        response = self.hold("alice", "/shop/", [str(s) for s in seats])

        self.assertRedirects(response, f"/shop/matches/{self.data.match.pk}/", fetch_redirect_response=False)
        self.assertFalse(Ticket.objects.exists())

    def test_the_box_office_sells_cash_to_an_anonymous_buyer(self):
        self.client.force_login(self.data.customers["clerk"])
        seats = seat_ids(self.data.sectors["A"])[:1]
        self.client.post(f"/box-office/matches/{self.data.match.pk}/", {"seat": [str(seats[0])]})
        self.client.post("/box-office/checkout/", {"payment": PaymentMethod.CASH})

        purchase = Purchase.objects.get()
        self.assertEqual((purchase.channel, purchase.payment_method), ("BOX_OFFICE", PaymentMethod.CASH))
        self.assertIsNone(Ticket.objects.get().customer_id)

    def test_the_box_office_sells_for_a_named_customer_and_rejects_unknown_names(self):
        self.client.force_login(self.data.customers["clerk"])
        seats = seat_ids(self.data.sectors["A"])[:1]

        response = self.client.post(f"/box-office/matches/{self.data.match.pk}/",
                                    {"seat": [str(seats[0])], "buyer": "nobody"})
        self.assertRedirects(response, f"/box-office/matches/{self.data.match.pk}/", fetch_redirect_response=False)
        self.assertFalse(Ticket.objects.exists())

        self.client.post(f"/box-office/matches/{self.data.match.pk}/",
                         {"seat": [str(seats[0])], "buyer": "alice"})
        self.assertEqual(Ticket.objects.get().customer, self.data.customers["alice"])

    @override_settings(ACCESS_DEVICE_TOKEN="test-device")
    def test_the_turnstile_simulator_and_its_endpoint_grant_a_sold_ticket(self):
        seats = seat_ids(self.data.sectors["A"])[:1]
        self.hold("alice", "/shop/", [str(s) for s in seats])
        self.client.post("/shop/checkout/", {"payment": PaymentMethod.CARD})
        number = Ticket.objects.get().ticket_number
        self.data.match.status = "ACTIVE"
        self.data.match.save(update_fields=["status"])

        # the simulator is for staff only: a logged-in customer gets 403
        self.assertEqual(self.client.get("/access/").status_code, 403)
        response = self.client.post("/api/access/check", {"ticket_number": number}, content_type="application/json",
                                    HTTP_X_DEVICE_TOKEN="test-device")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["result"], "GRANTED")

    @override_settings(ACCESS_DEVICE_TOKEN="test-device")
    def test_the_entry_endpoint_denies_an_invalid_request(self):
        response = self.client.post("/api/access/check", {}, content_type="application/json",
                                    HTTP_X_DEVICE_TOKEN="test-device")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["result"], "DENIED")

    @override_settings(ACCESS_DEVICE_TOKEN="test-device")
    def test_the_entry_endpoint_refuses_devices_without_the_token(self):
        response = self.client.post("/api/access/check", {"ticket_number": "TTT-AAAA-AAAA-AAAA"},
                                    content_type="application/json")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["result"], "DENIED")

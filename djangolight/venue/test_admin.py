from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from core.domain import MatchStatus
from customers.models import Customer
from swd_django_demo.fixtures import build_stadium
from venue.models import Match


class MatchAdminActionTests(TestCase):
    def setUp(self):
        self.data = build_stadium()
        self.match = self.data.match
        self.later = self.data.later
        self.admin_user = Customer.objects.create_superuser("root", "root@example.com", "pw")
        self.client.force_login(self.admin_user)
        self.url = reverse("admin:venue_match_changelist")

    def run_action(self, action: str, *matches: Match):
        return self.client.post(self.url, {"action": action, "_selected_action": [m.pk for m in matches]},
                                follow=True)

    def test_activate_sets_the_match_to_active(self):
        self.run_action("activate", self.match)

        self.match.refresh_from_db()
        self.assertEqual(self.match.status, MatchStatus.ACTIVE)

    def test_only_one_match_may_be_active(self):
        self.run_action("activate", self.match)
        response = self.run_action("activate", self.later)

        self.later.refresh_from_db()
        self.assertEqual(self.later.status, MatchStatus.PLANNED)
        texts = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any("already ACTIVE" in t for t in texts), texts)

    def test_conduct_is_refused_for_a_planned_match(self):
        self.run_action("conduct", self.match)

        self.match.refresh_from_db()
        self.assertEqual(self.match.status, MatchStatus.PLANNED)

    def test_a_planned_match_can_be_cancelled(self):
        self.run_action("cancel", self.later)

        self.later.refresh_from_db()
        self.assertEqual(self.later.status, MatchStatus.CANCELLED)

    def test_status_cannot_be_changed_through_the_form(self):
        change_url = reverse("admin:venue_match_change", args=[self.match.pk])
        response = self.client.get(change_url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="status"')

    def test_non_staff_users_cannot_run_the_action(self):
        self.client.force_login(self.data.customers["alice"])

        self.run_action("activate", self.match)

        self.match.refresh_from_db()
        self.assertEqual(self.match.status, MatchStatus.PLANNED)

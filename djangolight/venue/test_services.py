import os
from datetime import timedelta
from unittest import mock
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from core.domain import CompetitionType, MatchStatistics, MatchStatus, MatchStatusError
from swd_django_demo.fixtures import KICKOFF, NOW, build_stadium
from venue.models import Competition, Match, Seat
from venue.services import VenueService


class FixedStatistics:
    """Stands in for the composition root's adapter: 3 tickets sold, 2 used, whatever the match."""

    def counts(self, match_id: int) -> tuple[int, int]:
        return 3, 2


class StadiumSeedTests(TestCase):
    @mock.patch.dict(os.environ, {"TEST_ACCOUNT_PASSWORD": "test-only-password"})
    def test_seed_creates_the_full_stadium_and_is_safe_to_run_twice(self):
        call_command("seed_stadium", stdout=StringIO())
        call_command("seed_stadium", stdout=StringIO())

        self.assertEqual(Seat.objects.count(), 32000)
        self.assertEqual(Match.objects.count(), 6)
        self.assertEqual(Competition.objects.count(), 2)


class MatchStatusTests(TestCase):
    def setUp(self):
        self.data = build_stadium()
        self.venue = VenueService(statistics=FixedStatistics())

    def test_planned_to_active_and_active_to_conducted_are_allowed(self):
        self.venue.set_match_status(self.data.match.pk, MatchStatus.ACTIVE)
        self.venue.set_match_status(self.data.match.pk, MatchStatus.CONDUCTED)

        self.assertEqual(Match.objects.get(pk=self.data.match.pk).status, MatchStatus.CONDUCTED)

    def test_other_transitions_are_refused(self):
        with self.assertRaises(MatchStatusError):
            self.venue.set_match_status(self.data.match.pk, MatchStatus.CONDUCTED)  # PLANNED -> CONDUCTED
        self.venue.set_match_status(self.data.match.pk, MatchStatus.ACTIVE)
        with self.assertRaises(MatchStatusError):
            self.venue.set_match_status(self.data.match.pk, MatchStatus.PLANNED)  # back is not allowed

    def test_a_planned_match_can_be_cancelled(self):
        self.venue.set_match_status(self.data.match.pk, MatchStatus.CANCELLED)

        self.assertEqual(Match.objects.get(pk=self.data.match.pk).status, MatchStatus.CANCELLED)

    def test_only_one_match_may_be_active(self):
        self.venue.set_match_status(self.data.match.pk, MatchStatus.ACTIVE)

        with self.assertRaises(MatchStatusError):
            self.venue.set_match_status(self.data.later.pk, MatchStatus.ACTIVE)

    def test_conducting_a_match_writes_the_snapshot_and_adds_it_to_the_competition(self):
        self.venue.set_match_status(self.data.match.pk, MatchStatus.ACTIVE)
        self.venue.set_match_status(self.data.match.pk, MatchStatus.CONDUCTED)

        match = Match.objects.get(pk=self.data.match.pk)
        self.assertEqual((match.tickets_sold, match.tickets_used), (3, 2))
        self.assertEqual(match.occupancy_percent, round(2 * 100 / 30, 2))  # 30 seats in the test stadium
        competition = Competition.objects.get(pk=self.data.competition.pk)
        self.assertEqual((competition.tickets_sold, competition.tickets_used), (3, 2))

    def test_live_statistics_are_computed_until_the_match_is_conducted(self):
        stats = self.venue.match_statistics(self.data.match.pk)

        self.assertEqual(stats, MatchStatistics(tickets_sold=3, tickets_used=2,
                                                occupancy_percent=round(2 * 100 / 30, 2)))

    def test_a_cancelled_match_is_skipped_for_the_first_kickoff(self):
        Match.objects.filter(pk=self.data.match.pk).update(status=MatchStatus.CANCELLED)

        self.assertEqual(self.venue.first_kickoff(self.data.competition.pk), self.data.later.kickoff)
        self.assertNotEqual(self.venue.first_kickoff(self.data.competition.pk), KICKOFF)

    def test_price_list_is_looked_up_by_day(self):
        sector = self.data.sectors["A"]
        quote = self.venue.price_for(sector.pk, CompetitionType.LEAGUE, NOW.date() + timedelta(days=1))

        self.assertEqual(quote.single_match_price, Decimal("50.00"))
        self.assertEqual(quote.season_ticket_price, Decimal("500.00"))
        self.assertIsNone(self.venue.price_for(sector.pk, CompetitionType.CUP, NOW.date()))


class ContainerWiringTests(TestCase):
    def test_the_real_container_gives_venue_its_statistics_source(self):
        # regression: without this, ACTIVE -> CONDUCTED fails with RuntimeError in the command and the admin
        from django.apps import apps
        container = apps.get_app_config("swd_django_demo").container
        self.assertIsNotNone(container.venue_service().statistics)

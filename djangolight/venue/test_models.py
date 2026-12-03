from django.db import IntegrityError, transaction
from django.test import TestCase

from core.domain import CompetitionType, MatchStatus
from venue.models import Competition, Match, Seat, Sector, Stadium, Team


class VenueModelTests(TestCase):
    def setUp(self):
        self.stadium = Stadium.objects.create(name="Test Stadium", street="Street 1", postal_code="5020", city="Salzburg")
        self.sector = Sector.objects.create(stadium=self.stadium, name="A", capacity=2, is_fan_sector=False)

    def test_a_sector_holds_its_seats_and_knows_its_stadium(self):
        Seat.objects.create(sector=self.sector, row=1, number=1)
        Seat.objects.create(sector=self.sector, row=1, number=2)

        self.assertEqual(self.sector.seats.count(), 2)
        self.assertEqual(self.sector.stadium, self.stadium)

    def test_the_same_seat_cannot_exist_twice_in_a_sector(self):
        Seat.objects.create(sector=self.sector, row=1, number=1)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Seat.objects.create(sector=self.sector, row=1, number=1)

    def test_a_match_starts_as_planned_and_links_teams_and_competition(self):
        from datetime import datetime, timezone as dt_timezone
        home = Team.objects.create(name="Home FC")
        away = Team.objects.create(name="Away FC")
        competition = Competition.objects.create(name="League", season="2026/27", type=CompetitionType.LEAGUE)
        match = Match.objects.create(competition=competition, home_team=home, away_team=away, stadium=self.stadium,
                                     kickoff=datetime(2027, 1, 1, 15, 0, tzinfo=dt_timezone.utc))

        self.assertEqual(match.status, MatchStatus.PLANNED)
        self.assertEqual(match.competition.matches.count(), 1)

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from core.domain import CompetitionType, MatchStatus
from venue.models import Competition, Match, Stadium, Team
from venue.services import MatchEditError, VenueService


class MatchEditRulesTests(TestCase):
    def setUp(self):
        self.stadium = Stadium.objects.create(name="Arena", street="s", postal_code="5020", city="Salzburg")
        self.other_stadium = Stadium.objects.create(name="Other", street="s", postal_code="1010", city="Wien")
        self.a, self.b, self.c = (Team.objects.create(name=n) for n in ("Team A", "Team B", "Team C"))
        self.league = Competition.objects.create(name="League", season="2027/28", type=CompetitionType.LEAGUE)
        self.kickoff = timezone.now() + timedelta(days=10)
        self.service = VenueService()

    def create(self, **over):
        args = dict(match_id=None, competition_id=self.league.pk, home_team_id=self.a.pk, away_team_id=self.b.pk,
                    stadium_id=self.stadium.pk, kickoff=self.kickoff)
        args.update(over)
        return self.service.save_match(**args)

    def test_a_planned_match_can_be_created(self):
        match = self.create()
        self.assertEqual(match.status, MatchStatus.PLANNED)
        self.assertEqual(Match.objects.count(), 1)

    def test_home_and_away_must_differ(self):
        with self.assertRaisesMessage(MatchEditError, "different"):
            self.create(away_team_id=self.a.pk)

    def test_kickoff_must_be_in_the_future(self):
        with self.assertRaisesMessage(MatchEditError, "future"):
            self.create(kickoff=timezone.now() - timedelta(hours=1))

    def test_a_stadium_cannot_host_two_matches_at_the_same_time(self):
        self.create()
        with self.assertRaisesMessage(MatchEditError, "stadium"):
            self.create(home_team_id=self.c.pk, away_team_id=self.b.pk)

    def test_a_team_cannot_play_twice_within_two_hours(self):
        self.create()
        with self.assertRaisesMessage(MatchEditError, "within two hours"):
            self.create(home_team_id=self.a.pk, away_team_id=self.c.pk, stadium_id=self.other_stadium.pk,
                        kickoff=self.kickoff + timedelta(hours=1))

    def test_a_planned_match_can_be_edited(self):
        match = self.create()
        new_kickoff = self.kickoff + timedelta(days=1)
        edited = self.create(match_id=match.pk, kickoff=new_kickoff)
        self.assertEqual(edited.pk, match.pk)
        self.assertEqual(edited.kickoff, new_kickoff)

    def test_teams_stadium_and_kickoff_are_fixed_once_tickets_exist(self):
        match = self.create()
        with self.assertRaisesMessage(MatchEditError, "fixed"):
            self.create(match_id=match.pk, kickoff=self.kickoff + timedelta(days=1), has_tickets=True)

    def test_saving_without_changes_is_allowed_even_with_tickets(self):
        match = self.create()
        self.create(match_id=match.pk, has_tickets=True)

    def test_an_active_or_conducted_match_cannot_be_edited(self):
        match = self.create()
        Match.objects.filter(pk=match.pk).update(status=MatchStatus.ACTIVE)
        with self.assertRaisesMessage(MatchEditError, "cannot be edited"):
            self.create(match_id=match.pk, kickoff=self.kickoff + timedelta(days=1))

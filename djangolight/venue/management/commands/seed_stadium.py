import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.domain import CompetitionType
from venue.models import Competition, Match, PriceListEntry, Seat, Sector, Stadium, Team

VIENNA = ZoneInfo("Europe/Vienna")
HOME_TEAM = "FC Red Bull Salzburg"
SEASON = "2026/27"
SEATS_PER_ROW = 80  # seats per row; sector capacity / 80 = number of rows

# name, capacity, fan sector, single match price, season ticket price (None = no season tickets)
SECTORS = [
    ("A", 8000, False, Decimal("95.00"), Decimal("1500.00")),
    ("B", 8000, False, Decimal("95.00"), Decimal("1500.00")),
    ("C", 4000, True, Decimal("45.00"), Decimal("600.00")),
    ("D", 4000, False, Decimal("65.00"), Decimal("1000.00")),
    ("E", 2000, False, Decimal("35.00"), Decimal("500.00")),
    ("F", 2000, False, Decimal("35.00"), Decimal("500.00")),
    ("G", 2000, False, Decimal("35.00"), None),
    ("H", 2000, False, Decimal("35.00"), None),
]
# Champions League tickets cost more; the factor applies to the league prices
CHAMPIONS_LEAGUE_FACTOR = Decimal("1.50")
PRICE_VALID_FROM = date(2026, 7, 1)

OPPONENTS = ["SK Rapid Wien", "SK Sturm Graz", "LASK", "WSG Tirol", "Wolfsberger AC", "FK Austria Wien"]


class Command(BaseCommand):
    help = "Creates the stadium master data: sectors and seats, teams, competitions, matches, prices and test accounts. Idempotent."

    @transaction.atomic
    def handle(self, *args, **options):
        # checked first: a missing password must not roll back (or half-build) the whole stadium
        if not os.environ.get("TEST_ACCOUNT_PASSWORD"):
            raise CommandError("set TEST_ACCOUNT_PASSWORD in the .env file first (see .env.example)")
        stadium, _ = Stadium.objects.get_or_create(
            name="RB Salzburg Stadion",
            defaults={"street": "Stadionstraße 1", "postal_code": "5020", "city": "Salzburg"},
        )
        self._seed_sectors_and_seats(stadium)
        teams = self._seed_teams()
        competitions = self._seed_competitions()
        self._seed_matches(stadium, teams, competitions)
        self._seed_prices()
        call_command("seed_accounts", stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS(
            f"stadium ready: {Seat.objects.filter(sector__stadium=stadium).count()} seats in "
            f"{Sector.objects.filter(stadium=stadium).count()} sectors"))

    def _seed_sectors_and_seats(self, stadium: Stadium) -> None:
        for name, capacity, is_fan, _, _ in SECTORS:
            sector, _ = Sector.objects.update_or_create(
                stadium=stadium, name=name, defaults={"capacity": capacity, "is_fan_sector": is_fan})
            rows = capacity // SEATS_PER_ROW
            seats = [Seat(sector=sector, row=row, number=number)
                     for row in range(1, rows + 1) for number in range(1, SEATS_PER_ROW + 1)]
            # ignore_conflicts: the unique (sector, row, number) makes the command safe to run again
            Seat.objects.bulk_create(seats, batch_size=2000, ignore_conflicts=True)

    def _seed_teams(self) -> dict[str, Team]:
        return {name: Team.objects.get_or_create(name=name)[0] for name in [HOME_TEAM, *OPPONENTS]}

    def _seed_competitions(self) -> dict[str, Competition]:
        return {
            "league": Competition.objects.get_or_create(name="Bundesliga", season=SEASON,
                                                        defaults={"type": CompetitionType.LEAGUE})[0],
            "cl": Competition.objects.get_or_create(name="Champions League", season=SEASON,
                                                    defaults={"type": CompetitionType.CHAMPIONS_LEAGUE})[0],
        }

    def _seed_matches(self, stadium: Stadium, teams: dict[str, Team], competitions: dict[str, Competition]) -> None:
        home = teams[HOME_TEAM]
        # kickoffs are relative to today, so the demo data never lies in the past
        today = timezone.now().astimezone(VIENNA).replace(hour=0, minute=0, second=0, microsecond=0)
        league = [("SK Rapid Wien", 7, 18, 30), ("LASK", 45, 15, 0),
                  ("SK Sturm Graz", 75, 17, 0), ("WSG Tirol", 110, 15, 0)]
        cl = [("Wolfsberger AC", 80, 21, 0), ("FK Austria Wien", 100, 21, 0)]
        for competition, fixtures in ((competitions["league"], league), (competitions["cl"], cl)):
            for opponent, days, hour, minute in fixtures:
                kickoff = (today + timedelta(days=days)).replace(hour=hour, minute=minute)
                # kickoff is not part of the lookup: re-running the seed must not create duplicates
                Match.objects.get_or_create(
                    competition=competition, home_team=home, away_team=teams[opponent],
                    defaults={"stadium": stadium, "kickoff": kickoff})

    def _seed_prices(self) -> None:
        for name, _, _, single, season in SECTORS:
            sector = Sector.objects.get(name=name, stadium__name="RB Salzburg Stadion")
            for competition_type, factor in ((CompetitionType.LEAGUE, Decimal("1")),
                                             (CompetitionType.CHAMPIONS_LEAGUE, CHAMPIONS_LEAGUE_FACTOR)):
                PriceListEntry.objects.update_or_create(
                    sector=sector, competition_type=competition_type, valid_from=PRICE_VALID_FROM,
                    defaults={"single_match_price": (single * factor).quantize(Decimal("0.01")),
                              "season_ticket_price": (season * factor).quantize(Decimal("0.01"))
                              if season is not None else None,
                              "valid_until": None})

"""
Shared test fixtures: a small stadium (two sectors, a fan sector, two matches of one competition) and services
built with a fixed clock, so that holds, expiry and kickoff rules are deterministic.

Not named test*.py on purpose: this module is imported by the tests, it contains no tests itself.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from access.services import AccessService
from core.domain import CompetitionType, CustomerType
from customers.models import Customer
from customers.services import CustomerService
from ticketing.services import TicketingService
from venue.models import Competition, Match, PriceListEntry, Seat, Sector, Stadium, Team
from venue.services import VenueService

VIENNA = ZoneInfo("Europe/Vienna")
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=VIENNA)
KICKOFF = datetime(2026, 12, 10, 18, 0, tzinfo=VIENNA)  # first match of the competition
LATER_KICKOFF = datetime(2027, 1, 20, 18, 0, tzinfo=VIENNA)


def build_stadium() -> SimpleNamespace:
    stadium = Stadium.objects.create(name="Test Arena", street="Teststraße 1", postal_code="5020", city="Salzburg")
    sectors = {}
    for name, is_fan, season_price in (("A", False, Decimal("500.00")), ("C", True, Decimal("300.00")),
                                       ("B", False, None)):
        sector = Sector.objects.create(stadium=stadium, name=name, capacity=10, is_fan_sector=is_fan)
        Seat.objects.bulk_create([Seat(sector=sector, row=row, number=number)
                                  for row in (1, 2) for number in range(1, 6)])
        PriceListEntry.objects.create(sector=sector, competition_type=CompetitionType.LEAGUE,
                                      single_match_price=Decimal("50.00") if name != "C" else Decimal("30.00"),
                                      season_ticket_price=season_price, valid_from=datetime(2026, 1, 1).date())
        sectors[name] = sector
    home, away = Team.objects.create(name="Home FC"), Team.objects.create(name="Away SK")
    competition = Competition.objects.create(name="Liga", type=CompetitionType.LEAGUE, season="2026/27")
    match = Match.objects.create(competition=competition, stadium=stadium, home_team=home, away_team=away,
                                 kickoff=KICKOFF)
    later = Match.objects.create(competition=competition, stadium=stadium, home_team=home, away_team=away,
                                 kickoff=LATER_KICKOFF)
    customers = {
        "alice": Customer.objects.create(username="alice", customer_type=CustomerType.REGULAR),
        "bob": Customer.objects.create(username="bob", customer_type=CustomerType.REDUCED_PRICE),
        "fan": Customer.objects.create(username="fan", customer_type=CustomerType.FAN_CLUB_MEMBER),
        "clerk": Customer.objects.create(username="clerk", is_staff=True),
    }
    return SimpleNamespace(stadium=stadium, sectors=sectors, competition=competition, match=match, later=later,
                           customers=customers)


def seat_ids(sector: Sector, row: int = 1) -> list[int]:
    return list(Seat.objects.filter(sector=sector, row=row).order_by("number").values_list("pk", flat=True))


def build_services(now: datetime = NOW, statistics=None):
    """The real adapters, with the clock fixed to `now`. Returns (venue, customers, ticketing, access)."""
    venue = VenueService(statistics=statistics)
    customers = CustomerService()
    ticketing = TicketingService(venue=venue, customers=customers, clock=lambda: now)
    access = AccessService(venue=venue, tickets=ticketing, clock=lambda: now)
    return venue, customers, ticketing, access


def later(minutes: int) -> datetime:
    return NOW + timedelta(minutes=minutes)

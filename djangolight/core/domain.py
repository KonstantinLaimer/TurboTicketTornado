from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from django.db import models

"""
The records, enumerations and errors that cross the seams between the apps.

Why not pass Django models around? A model instance is an Active Record: it is bound to the database,
its id is unset until saved, and foreign keys cannot be followed before saving. Views and templates
only need to *read* data, so the apps exchange these plain records instead. Only the adapters
(venue, ticketing, access, customers) touch models.

Why `frozen=True`? Once a record has crossed a seam it must not change under the caller's feet.
Frozen dataclasses raise on attribute assignment, so accidental mutation fails loudly instead of
silently leaking across apps.

Why `slots=True`? Fixed attributes, no per-instance __dict__: a typo like `item.pric = 1` raises
instead of creating a new attribute.

Why `TextChoices`? The enumerations are stored as plain strings in the database and in the
templates, and they are shared by all apps without any app having to import another app's models.
"""


class CustomerType(models.TextChoices):
    REGULAR = "REGULAR", "Regular"
    REDUCED_PRICE = "REDUCED_PRICE", "Reduced price"
    FAN_CLUB_MEMBER = "FAN_CLUB_MEMBER", "Fan club member"


class MatchStatus(models.TextChoices):
    PLANNED = "PLANNED", "Planned"
    ACTIVE = "ACTIVE", "Active"
    CONDUCTED = "CONDUCTED", "Conducted"
    CANCELLED = "CANCELLED", "Cancelled"


class CompetitionType(models.TextChoices):
    LEAGUE = "LEAGUE", "League"
    CUP = "CUP", "Cup"
    EUROPA_LEAGUE = "EUROPA_LEAGUE", "Europa League"
    CHAMPIONS_LEAGUE = "CHAMPIONS_LEAGUE", "Champions League"
    FRIENDLY = "FRIENDLY", "Friendly"


class TicketKind(models.TextChoices):
    SINGLE_MATCH = "SINGLE_MATCH", "Single-match ticket"
    SEASON = "SEASON", "Season ticket"


class TicketStatus(models.TextChoices):
    RESERVED = "RESERVED", "Reserved"
    SOLD = "SOLD", "Sold"
    CANCELLED = "CANCELLED", "Cancelled"


class SalesChannel(models.TextChoices):
    WEB = "WEB", "Web"
    APP = "APP", "App"
    KIOSK = "KIOSK", "Kiosk"
    BOX_OFFICE = "BOX_OFFICE", "Box office"


class PaymentMethod(models.TextChoices):
    CASH = "CASH", "Cash"
    CARD = "CARD", "Card"


class EntryResult(models.TextChoices):
    GRANTED = "GRANTED", "Granted"
    DENIED = "DENIED", "Denied"


# ---------------------------------------------------------------- records


@dataclass(frozen=True, slots=True)
class CustomerInfo:
    id: int
    username: str
    email: str
    first_name: str
    last_name: str
    customer_type: CustomerType
    is_staff: bool

    def __str__(self) -> str:
        return self.username


@dataclass(frozen=True, slots=True)
class SectorInfo:
    id: int
    name: str
    capacity: int
    is_fan_sector: bool


@dataclass(frozen=True, slots=True)
class SeatInfo:
    id: int
    sector_id: int
    sector_name: str
    is_fan_sector: bool
    row: int
    number: int


@dataclass(frozen=True, slots=True)
class CompetitionInfo:
    id: int
    name: str
    type: CompetitionType
    season: str


@dataclass(frozen=True, slots=True)
class MatchInfo:
    id: int
    competition_id: int
    competition_type: CompetitionType
    home_team: str
    away_team: str
    kickoff: datetime
    status: MatchStatus

    def __str__(self) -> str:
        return f"{self.home_team} - {self.away_team}"


@dataclass(frozen=True, slots=True)
class PriceQuote:
    """Base prices of a sector for one competition type; season_ticket_price None = no season ticket there."""
    single_match_price: Decimal
    season_ticket_price: Optional[Decimal]


@dataclass(frozen=True, slots=True)
class TicketInfo:
    """What access control needs to know about a ticket; nothing else leaves the ticketing app."""
    id: int
    ticket_number: str
    kind: TicketKind
    status: TicketStatus
    match_id: Optional[int]
    competition_id: Optional[int]


@dataclass(frozen=True, slots=True)
class MatchStatistics:
    tickets_sold: int
    tickets_used: int
    occupancy_percent: float


# ---------------------------------------------------------------- errors


class TicketingError(Exception):
    """Base class for the business reasons a hold, purchase or cancellation is refused. Views catch this name."""


class SeatUnavailable(TicketingError):
    def __init__(self, seat_ids) -> None:
        self.seat_ids = list(seat_ids)
        super().__init__(f"seats {self.seat_ids} are not available")


class TicketLimitExceeded(TicketingError):
    def __init__(self, limit: int) -> None:
        self.limit = limit
        super().__init__(f"at most {limit} active tickets per customer and match or competition")


class FanSectorRestricted(TicketingError):
    def __init__(self) -> None:
        super().__init__("the fan sector is only sold to customers with the fan club membership")


class HoldExpired(TicketingError):
    def __init__(self) -> None:
        super().__init__("the seat hold has expired, the seats must be selected again")


class ChannelNotAllowed(TicketingError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)


class SeasonTicketSaleClosed(TicketingError):
    def __init__(self) -> None:
        super().__init__("season tickets can only be bought until the first kickoff of the competition")


class SeasonTicketNotOffered(TicketingError):
    def __init__(self) -> None:
        super().__init__("no season tickets are offered in this sector")


class MatchNotOnSale(TicketingError):
    def __init__(self, status: str) -> None:
        super().__init__(f"tickets cannot be sold for a match with status {status}")


class CancellationNotAllowed(TicketingError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)


class InvalidSelection(TicketingError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)


class MatchStatusError(Exception):
    """A match status transition that AGENTS.md does not allow (set_match_status)."""


TICKET_NUMBER_PREFIX = "TTT"


def normalize_ticket_number(raw: str) -> str:
    """Turns what a scanner or a person typed into the stored form TTT-XXXX-XXXX-XXXX (see AGENTS.md, Ticket Number)."""
    compact = "".join(raw.split()).replace("-", "").upper()
    if len(compact) == 15 and compact.startswith(TICKET_NUMBER_PREFIX):
        compact = compact[len(TICKET_NUMBER_PREFIX):]
        return f"{TICKET_NUMBER_PREFIX}-{compact[0:4]}-{compact[4:8]}-{compact[8:12]}"
    return raw.strip().upper()

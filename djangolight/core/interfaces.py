from datetime import date, datetime
from typing import Optional, Protocol, runtime_checkable

from core.domain import (CompetitionInfo, CompetitionType, CustomerInfo, MatchInfo, MatchStatistics, MatchStatus, PriceQuote, SectorInfo, SeatInfo, TicketInfo)

"""
The interfaces at the seams between the apps. They are Protocols (PEP 544): an adapter satisfies
an interface by having the right methods, no inheritance needed. Callers depend only on these
and on the records in core.domain, never on a concrete app's models.

Dependency direction: access -> ticketing -> venue, ticketing -> customers. The statistics of a match
need data from ticketing and access, which venue must not import; venue gets them through
MatchStatisticsSource, and the composition root (swd_django_demo.containers) wires the adapters.
"""


@runtime_checkable
class Customers(Protocol):
    def find_customer(self, username: str) -> Optional[CustomerInfo]: ...

    def get_customer(self, customer_id: int) -> Optional[CustomerInfo]: ...

    def lock_customer(self, customer_id: int) -> CustomerInfo:
        """Locks the customer row until the surrounding transaction ends. Must run inside transaction.atomic()."""


@runtime_checkable
class Venue(Protocol):
    def get_match(self, match_id: int) -> Optional[MatchInfo]: ...

    def active_matches(self) -> list[MatchInfo]: ...

    def planned_matches(self) -> list[MatchInfo]: ...

    def competitions(self) -> list[CompetitionInfo]: ...

    def get_competition(self, competition_id: int) -> Optional[CompetitionInfo]: ...

    def first_kickoff(self, competition_id: int) -> Optional[datetime]:
        """Kickoff of the earliest match that is not CANCELLED, None if there is no such match."""

    def competition_has_active_match(self, competition_id: int) -> bool: ...

    def price_for(self, sector_id: int, competition_type: CompetitionType, on: date) -> Optional[PriceQuote]:
        """The price list entry valid on the given day, None if there is none."""

    def sectors(self) -> list[SectorInfo]: ...

    def rows(self, sector_id: int) -> list[int]: ...

    def seats_in_row(self, sector_id: int, row: int) -> list[SeatInfo]: ...

    def lock_seats(self, seat_ids: list[int]) -> list[SeatInfo]:
        """Locks the seat rows in ascending primary-key order. Must run inside transaction.atomic()."""

    def set_match_status(self, match_id: int, status: MatchStatus) -> None: ...

    def record_statistics(self, match_id: int, stats: MatchStatistics) -> None:
        """Writes the final statistics of a CONDUCTED match and adds them to its competition."""


@runtime_checkable
class TicketLookup(Protocol):
    """Implemented by ticketing, used by access: only SOLD tickets are found."""

    def find_sold_ticket(self, ticket_number: str) -> Optional[TicketInfo]: ...


@runtime_checkable
class MatchStatisticsSource(Protocol):
    """Implemented by the composition root: (tickets sold, tickets used) of a match, from ticketing and access."""

    def counts(self, match_id: int) -> tuple[int, int]: ...

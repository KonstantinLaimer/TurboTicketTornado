import logging
import secrets
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Optional

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.domain import (CancellationNotAllowed, ChannelNotAllowed, CompetitionInfo, CustomerInfo, CustomerType,
                         FanSectorRestricted, normalize_ticket_number, HoldExpired, InvalidSelection, MatchInfo, MatchNotOnSale, MatchStatus,
                         PaymentMethod, SalesChannel, SeasonTicketNotOffered, SeasonTicketSaleClosed, SeatUnavailable,
                         TicketInfo, TicketKind, TicketLimitExceeded, TicketStatus)
from core.interfaces import Customers, Venue
from ticketing.models import Purchase, Ticket

logger = logging.getLogger("ticketing")

HOLD_MINUTES = 10  # AGENTS.md, Seat Hold
TICKET_LIMIT = 4  # AGENTS.md, Ticket Limit (also the maximum seats per request)
REDUCED_FACTOR = Decimal("0.5")  # AGENTS.md, Preis: REDUCED_PRICE = 50 %
ONLINE_CHANNELS = {SalesChannel.WEB, SalesChannel.APP, SalesChannel.KIOSK}
TICKET_NUMBER_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"  # Base32, no ambiguous 0/1/8/9 issues for reading out


def _new_ticket_number() -> str:
    while True:
        code = "".join(secrets.choice(TICKET_NUMBER_ALPHABET) for _ in range(12))
        number = f"TTT-{code[0:4]}-{code[4:8]}-{code[8:12]}"
        if not Ticket.objects.filter(ticket_number=number).exists():
            return number


# Business rules for holds, purchases and cancellations (AGENTS.md, Fachregeln and Concurrency).
# Every write to a ticket goes through this service, inside transaction.atomic() with the row locks of ADR 0003.
class TicketingService:
    def __init__(self, venue: Venue, customers: Customers, clock: Optional[Callable[[], datetime]] = None):
        self.venue = venue
        self.customers = customers
        # injected in tests to control "now" without waiting 10 minutes; the default reads the clock on every call
        self.clock = clock or (lambda: timezone.now())

    # ------------------------------------------------------------ channel rules (ADR 0004)

    @staticmethod
    def _check_channel(channel: str, actor: Optional[CustomerInfo], payment: Optional[str]) -> None:
        if channel == SalesChannel.BOX_OFFICE:
            if actor is None or not actor.is_staff:
                raise ChannelNotAllowed("the box office is only operated by a Box Office Clerk")
            return
        if channel in ONLINE_CHANNELS:
            if actor is None:
                raise ChannelNotAllowed("online sales require a customer login")
            if payment is not None and payment != PaymentMethod.CARD:
                raise ChannelNotAllowed("only card payment is possible online")
            return
        raise ChannelNotAllowed(f"unknown sales channel {channel!r}")

    @staticmethod
    def _buyer_for(channel: str, actor: Optional[CustomerInfo], buyer: Optional[CustomerInfo]) -> Optional[CustomerInfo]:
        """Online the buyer is always the logged-in customer; at the box office it may be anonymous (None)."""
        if channel == SalesChannel.BOX_OFFICE:
            return buyer
        if buyer is not None and actor is not None and buyer.id != actor.id:
            raise ChannelNotAllowed("online, a customer can only buy for their own account")
        return actor

    # ------------------------------------------------------------ availability and limits

    def _blocked_for_match(self, match: MatchInfo, seat_ids: list[int], now: datetime) -> set[int]:
        """Seats that are not free for a single-match ticket: an active single ticket for this match or an
        active season ticket for its competition blocks the seat (AGENTS.md, Verfügbarkeit)."""
        return set(Ticket.objects.active(now).filter(seat_id__in=seat_ids).filter(
            Q(kind=TicketKind.SINGLE_MATCH, match_id=match.id) |
            Q(kind=TicketKind.SEASON, competition_id=match.competition_id)
        ).values_list("seat_id", flat=True))

    def _blocked_for_season(self, competition_id: int, seat_ids: list[int], now: datetime) -> set[int]:
        """A season ticket needs a seat without any season ticket and without any single ticket of the competition."""
        return set(Ticket.objects.active(now).filter(seat_id__in=seat_ids).filter(
            Q(kind=TicketKind.SEASON, competition_id=competition_id) |
            Q(kind=TicketKind.SINGLE_MATCH, match__competition_id=competition_id)
        ).values_list("seat_id", flat=True))

    @staticmethod
    def _release_expired_holds(seat_ids: list[int], now: datetime) -> None:
        # ADR 0002: an expired hold is set to CANCELLED only when its seat is reserved again
        Ticket.objects.filter(seat_id__in=seat_ids, status=TicketStatus.RESERVED,
                              reserved_until__lte=now).update(status=TicketStatus.CANCELLED)

    @staticmethod
    def _category_for(is_fan_sector: bool, requested: CustomerType, buyer: Optional[CustomerInfo]) -> CustomerType:
        if is_fan_sector:
            # AGENTS.md, Customer Type: sector C only for an account with the fan club membership
            if buyer is None or buyer.customer_type != CustomerType.FAN_CLUB_MEMBER:
                raise FanSectorRestricted()
            return CustomerType.FAN_CLUB_MEMBER
        if requested == CustomerType.FAN_CLUB_MEMBER:
            raise InvalidSelection("the fan club price only applies to the fan sector")
        return requested

    @staticmethod
    def _price(base: Decimal, category: CustomerType) -> Decimal:
        if category == CustomerType.REDUCED_PRICE:
            return (base * REDUCED_FACTOR).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return base

    @staticmethod
    def _validate_selection(seat_ids: list[int]) -> None:
        if not 1 <= len(seat_ids) <= TICKET_LIMIT:
            raise InvalidSelection(f"select between 1 and {TICKET_LIMIT} seats")
        if len(set(seat_ids)) != len(seat_ids):
            raise InvalidSelection("a seat can only be selected once")

    def _ensure_match_on_sale(self, match: Optional[MatchInfo]) -> MatchInfo:
        if match is None:
            raise InvalidSelection("unknown match")
        if match.status != MatchStatus.PLANNED or match.kickoff <= timezone.now():
            raise MatchNotOnSale(match.status)
        return match

    def _ensure_season_on_sale(self, competition_id: int, now: datetime) -> None:
        first = self.venue.first_kickoff(competition_id)
        if first is None or now >= first:
            raise SeasonTicketSaleClosed()

    # ------------------------------------------------------------ UC-01 and UC-03: seat holds

    def hold_single_match(self, actor: Optional[CustomerInfo], channel: str, match_id: int, seat_ids: list[int],
                          categories: Optional[dict[int, CustomerType]] = None,
                          buyer: Optional[CustomerInfo] = None) -> list[Ticket]:
        """Reserves 1-4 seats for one match for 10 minutes. Returns the RESERVED tickets."""
        self._check_channel(channel, actor, None)
        buyer = self._buyer_for(channel, actor, buyer)
        self._validate_selection(seat_ids)
        categories = categories or {}
        now = self.clock()
        with transaction.atomic():
            customer = self.customers.lock_customer(buyer.id) if buyer else None
            seats = self.venue.lock_seats(seat_ids)
            if len(seats) != len(seat_ids):
                raise InvalidSelection("unknown seat")
            match = self._ensure_match_on_sale(self.venue.get_match(match_id))
            self._release_expired_holds(seat_ids, now)
            blocked = self._blocked_for_match(match, seat_ids, now)
            if blocked:
                raise SeatUnavailable(sorted(blocked))
            if customer is not None:
                held = Ticket.objects.active(now).filter(kind=TicketKind.SINGLE_MATCH, customer_id=customer.id,
                                                         match_id=match.id).count()
                if held + len(seat_ids) > TICKET_LIMIT:
                    raise TicketLimitExceeded(TICKET_LIMIT)

            tickets = []
            for seat in seats:
                category = self._category_for(seat.is_fan_sector,
                                              categories.get(seat.id, CustomerType.REGULAR), customer)
                quote = self.venue.price_for(seat.sector_id, match.competition_type, timezone.localdate(now))
                if quote is None:
                    raise InvalidSelection(f"no price for sector {seat.sector_name}")
                tickets.append(Ticket(kind=TicketKind.SINGLE_MATCH, seat_id=seat.id, match_id=match.id,
                                      customer_id=customer.id if customer else None,
                                      status=TicketStatus.RESERVED, customer_type=category,
                                      price=self._price(quote.single_match_price, category),
                                      reserved_until=now + timedelta(minutes=HOLD_MINUTES)))
            Ticket.objects.bulk_create(tickets)
        return tickets

    def hold_season(self, actor: Optional[CustomerInfo], channel: str, competition_id: int, seat_ids: list[int],
                    categories: Optional[dict[int, CustomerType]] = None,
                    buyer: Optional[CustomerInfo] = None) -> list[Ticket]:
        """Reserves 1-4 seats for all matches of a competition. Season tickets always need a customer account."""
        self._check_channel(channel, actor, None)
        buyer = self._buyer_for(channel, actor, buyer)
        if buyer is None:
            raise ChannelNotAllowed("season tickets are only sold to registered customers")
        self._validate_selection(seat_ids)
        categories = categories or {}
        now = self.clock()
        with transaction.atomic():
            customer = self.customers.lock_customer(buyer.id)
            seats = self.venue.lock_seats(seat_ids)
            if len(seats) != len(seat_ids):
                raise InvalidSelection("unknown seat")
            if self.venue.get_competition(competition_id) is None:
                raise InvalidSelection("unknown competition")
            self._ensure_season_on_sale(competition_id, now)
            self._release_expired_holds(seat_ids, now)
            blocked = self._blocked_for_season(competition_id, seat_ids, now)
            if blocked:
                raise SeatUnavailable(sorted(blocked))
            held = Ticket.objects.active(now).filter(kind=TicketKind.SEASON, customer_id=customer.id,
                                                     competition_id=competition_id).count()
            if held + len(seat_ids) > TICKET_LIMIT:
                raise TicketLimitExceeded(TICKET_LIMIT)

            competition = self.venue.get_competition(competition_id)
            tickets = []
            for seat in seats:
                category = self._category_for(seat.is_fan_sector,
                                              categories.get(seat.id, CustomerType.REGULAR), customer)
                quote = self.venue.price_for(seat.sector_id, competition.type, timezone.localdate(now))
                if quote is None or quote.season_ticket_price is None:
                    raise SeasonTicketNotOffered()
                tickets.append(Ticket(kind=TicketKind.SEASON, seat_id=seat.id, competition_id=competition_id,
                                      customer_id=customer.id, status=TicketStatus.RESERVED,
                                      customer_type=category,
                                      price=self._price(quote.season_ticket_price, category),
                                      reserved_until=now + timedelta(minutes=HOLD_MINUTES)))
            Ticket.objects.bulk_create(tickets)
        return tickets

    # ------------------------------------------------------------ checkout

    def checkout(self, actor: Optional[CustomerInfo], channel: str, payment_method: str, ticket_ids: list[int],
                 buyer: Optional[CustomerInfo] = None) -> Purchase:
        """Turns the holds of one buyer into a Purchase. Refuses expired holds (ADR 0002)."""
        self._check_channel(channel, actor, payment_method)
        if channel == SalesChannel.BOX_OFFICE and payment_method not in (PaymentMethod.CASH, PaymentMethod.CARD):
            raise ChannelNotAllowed("the box office accepts cash or card")
        if channel in ONLINE_CHANNELS and payment_method != PaymentMethod.CARD:
            raise ChannelNotAllowed("only card payment is possible online")
        buyer = self._buyer_for(channel, actor, buyer)
        if not ticket_ids:
            raise InvalidSelection("no tickets to check out")
        if actor is None and len(ticket_ids) > 4:
            raise InvalidSelection("at most 4 tickets per anonymous purchase")
        now = self.clock()
        with transaction.atomic():
            customer = self.customers.lock_customer(buyer.id) if buyer else None
            held = list(Ticket.objects.filter(pk__in=ticket_ids))
            if len(held) != len(set(ticket_ids)):
                raise InvalidSelection("unknown tickets")
            self.venue.lock_seats([t.seat_id for t in held])  # ADR 0003: seats after the customer, by primary key
            tickets = list(Ticket.objects.select_for_update().filter(pk__in=ticket_ids).order_by("pk"))
            owner_id = customer.id if customer else None
            for ticket in tickets:
                if ticket.status != TicketStatus.RESERVED:
                    raise InvalidSelection(f"ticket is {ticket.status}, only holds can be checked out")
                if ticket.customer_id != owner_id:
                    raise InvalidSelection("the hold belongs to another buyer")
                if ticket.reserved_until is None or ticket.reserved_until <= now:
                    raise HoldExpired()
                self._ensure_still_on_sale(ticket, now)

            total = sum((t.price for t in tickets), Decimal("0.00"))
            purchase = Purchase.objects.create(purchased_at=now, channel=channel, payment_method=payment_method,
                                               total=total)
            for ticket in tickets:
                ticket.status = TicketStatus.SOLD
                ticket.purchase = purchase
                ticket.reserved_until = None
                ticket.ticket_number = _new_ticket_number()
                ticket.save(update_fields=["status", "purchase", "reserved_until", "ticket_number"])
        logger.info("purchase %s: %d ticket(s) sold via %s", purchase.pk, len(tickets), channel)
        return purchase

    def _ensure_still_on_sale(self, ticket: Ticket, now: datetime) -> None:
        if ticket.kind == TicketKind.SINGLE_MATCH:
            self._ensure_match_on_sale(self.venue.get_match(ticket.match_id))
        else:
            self._ensure_season_on_sale(ticket.competition_id, now)

    # ------------------------------------------------------------ cancellation

    def cancel(self, actor: CustomerInfo, ticket_id: int) -> Ticket:
        """Customers cancel their own holds. Box Office Clerks also cancel sold tickets while the match is not ACTIVE."""
        with transaction.atomic():
            try:
                ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
            except Ticket.DoesNotExist:
                raise InvalidSelection("unknown ticket")
            if ticket.status == TicketStatus.CANCELLED:
                raise CancellationNotAllowed("the ticket is already cancelled")
            if actor.is_staff:
                if ticket.status == TicketStatus.SOLD:
                    self._ensure_not_active(ticket)
            else:
                if ticket.customer_id != actor.id:
                    raise CancellationNotAllowed("customers can only cancel their own tickets")
                if ticket.status != TicketStatus.RESERVED:
                    raise CancellationNotAllowed("customers can only cancel seat holds, sold tickets need the box office")
            ticket.status = TicketStatus.CANCELLED
            ticket.save(update_fields=["status"])
        logger.info("ticket %s cancelled by %s", ticket.pk, "box office" if actor.is_staff else "customer")
        return ticket

    def _ensure_not_active(self, ticket: Ticket) -> None:
        if ticket.kind == TicketKind.SINGLE_MATCH:
            match = self.venue.get_match(ticket.match_id)
            if match and match.status == MatchStatus.ACTIVE:
                raise CancellationNotAllowed("the match is ACTIVE, tickets cannot be cancelled now")
        elif self.venue.competition_has_active_match(ticket.competition_id):
            raise CancellationNotAllowed("a match of this competition is ACTIVE, tickets cannot be cancelled now")

    # ------------------------------------------------------------ reads

    def seats_taken_for_match(self, match_id: int, seat_ids: list[int]) -> set[int]:
        match = self.venue.get_match(match_id)
        if match is None:
            return set(seat_ids)
        return self._blocked_for_match(match, seat_ids, self.clock())

    def seats_taken_for_competition(self, competition_id: int, seat_ids: list[int]) -> set[int]:
        return self._blocked_for_season(competition_id, seat_ids, self.clock())

    def count_sold_for_match(self, match_id: int) -> int:
        """SOLD tickets that are valid for the match: single tickets for it and season tickets of its competition."""
        match = self.venue.get_match(match_id)
        if match is None:
            return 0
        return Ticket.objects.filter(status=TicketStatus.SOLD).filter(
            Q(kind=TicketKind.SINGLE_MATCH, match_id=match_id) |
            Q(kind=TicketKind.SEASON, competition_id=match.competition_id)
        ).count()

    def find_sold_ticket(self, ticket_number: str) -> Optional[TicketInfo]:
        """TicketLookup for access control: only SOLD tickets are returned."""
        ticket = Ticket.objects.filter(ticket_number=normalize_ticket_number(ticket_number),
                                       status=TicketStatus.SOLD).first()
        if ticket is None:
            return None
        return TicketInfo(id=ticket.id, ticket_number=ticket.ticket_number, kind=ticket.kind, status=ticket.status,
                          match_id=ticket.match_id, competition_id=ticket.competition_id)

    def match_has_tickets(self, match_id: int) -> bool:
        """True if a sold or held ticket exists; then the match master data is fixed (see VenueService.save_match)."""
        return Ticket.objects.active().filter(match_id=match_id).exists()

    def holds_of(self, customer_id: int) -> list[Ticket]:
        """The customer's own seat holds that have not expired yet (active() defines what 'active' means)."""
        return list(Ticket.objects.active().filter(customer_id=customer_id, status=TicketStatus.RESERVED)
                    .select_related("seat__sector", "match", "competition").order_by("reserved_until"))

    def find_ticket_by_number(self, ticket_number: str) -> Optional[Ticket]:
        """Box office lookup of a sold or held ticket by its Ticket Number (exact match, normalised to upper case)."""
        return (Ticket.objects.filter(ticket_number=ticket_number.strip().upper())
                .select_related("purchase", "seat__sector", "match", "competition").first())

    def tickets_of(self, customer_id: int) -> list[Ticket]:
        return list(Ticket.objects.filter(customer_id=customer_id, status=TicketStatus.SOLD)
                    .select_related("seat__sector", "match", "competition").order_by("-purchase__purchased_at"))

    def competition_info(self, competition_id: int) -> Optional[CompetitionInfo]:
        return self.venue.get_competition(competition_id)

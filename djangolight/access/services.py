import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.domain import EntryResult, TicketKind
from core.interfaces import TicketLookup, Venue
from access.models import TicketUsage

logger = logging.getLogger("access")


@dataclass(frozen=True, slots=True)
class EntryDecision:
    result: str  # EntryResult.GRANTED or EntryResult.DENIED
    reason: str


# Entry Check (UC-02, ADR 0008). Fail-closed: every unexpected error is answered with DENIED.
class AccessService:
    def __init__(self, venue: Venue, tickets: TicketLookup, clock: Optional[Callable[[], datetime]] = None):
        self.venue = venue
        self.tickets = tickets
        self.clock = clock or (lambda: timezone.now())

    def check_entry(self, ticket_number: Optional[str]) -> EntryDecision:
        try:
            decision = self._decide(ticket_number or "")
        except Exception:
            logger.exception("entry check failed, denying entry")
            decision = EntryDecision(EntryResult.DENIED, "system error")
        if decision.result == EntryResult.DENIED:
            # ADR 0008: denied scans are logged only, they are not stored
            logger.info("entry denied for %r: %s", ticket_number, decision.reason)
        else:
            logger.info("entry granted for %r", ticket_number)
        return decision

    def _decide(self, ticket_number: str) -> EntryDecision:
        active = self.venue.active_matches()
        if not active:
            return EntryDecision(EntryResult.DENIED, "no match is active")
        if len(active) > 1:
            return EntryDecision(EntryResult.DENIED, "several matches are active")
        match = active[0]

        ticket = self.tickets.find_sold_ticket(ticket_number)
        if ticket is None:
            return EntryDecision(EntryResult.DENIED, "ticket is unknown or not sold")
        valid_for_match = (
            (ticket.kind == TicketKind.SINGLE_MATCH and ticket.match_id == match.id) or
            (ticket.kind == TicketKind.SEASON and ticket.competition_id == match.competition_id)
        )
        if not valid_for_match:
            return EntryDecision(EntryResult.DENIED, "ticket is not valid for this match")

        try:
            with transaction.atomic():
                TicketUsage.objects.create(ticket_id=ticket.id, match_id=match.id, scanned_at=self.clock())
        except IntegrityError:
            return EntryDecision(EntryResult.DENIED, "ticket already used for this match")
        return EntryDecision(EntryResult.GRANTED, "entry granted")

    def count_used_for_match(self, match_id: int) -> int:
        return TicketUsage.objects.filter(match_id=match_id).count()

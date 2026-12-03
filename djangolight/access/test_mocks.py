from unittest.mock import Mock

from django.test import SimpleTestCase

from access.services import AccessService
from core.domain import EntryResult
from core.interfaces import TicketLookup, Venue


class EntryCheckWithMocksTests(SimpleTestCase):
    """The ticketing side is replaced by a mock (LB-05): the test checks the calls, not the database."""

    def test_an_unknown_ticket_is_looked_up_once_and_denied(self):
        # spec=TicketLookup: the mock only accepts methods that the real interface has
        tickets = Mock(spec=TicketLookup)
        tickets.find_sold_ticket.return_value = None
        venue = Mock(spec=Venue)
        venue.active_matches.return_value = [Mock(id=1)]
        service = AccessService(venue, tickets)

        decision = service.check_entry("TTT-AAAA-AAAA-AAAA")

        tickets.find_sold_ticket.assert_called_once_with("TTT-AAAA-AAAA-AAAA")
        self.assertEqual(decision.result, EntryResult.DENIED)

    def test_a_missing_ticket_number_is_denied_without_a_valid_lookup(self):
        tickets = Mock(spec=TicketLookup)
        tickets.find_sold_ticket.return_value = None
        venue = Mock(spec=Venue)
        venue.active_matches.return_value = [Mock(id=1)]
        service = AccessService(venue, tickets)

        decision = service.check_entry(None)

        self.assertEqual(decision.result, EntryResult.DENIED)
        self.assertEqual(decision.reason, "ticket is unknown or not sold")

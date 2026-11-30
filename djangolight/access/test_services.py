from unittest import mock

from django.test import TestCase

from access.models import TicketUsage
from core.domain import EntryResult, MatchStatus, PaymentMethod, SalesChannel
from swd_django_demo.fixtures import NOW, build_services, build_stadium, seat_ids
from ticketing.models import Ticket
from venue.models import Match


class EntryCheckTests(TestCase):
    def setUp(self):
        self.data = build_stadium()
        self.venue, self.customers, self.ticketing, self.access = build_services(NOW)
        self.alice = self.customers.get_customer(self.data.customers["alice"].pk)

    def sell_single(self, match=None, seat_index=0):
        seat = seat_ids(self.data.sectors["A"])[seat_index]
        holds = self.ticketing.hold_single_match(self.alice, SalesChannel.WEB, (match or self.data.match).pk, [seat])
        self.ticketing.checkout(self.alice, SalesChannel.WEB, PaymentMethod.CARD, [t.pk for t in holds])
        return Ticket.objects.get(pk=holds[0].pk)

    def sell_season(self, seat_index=0):
        seat = seat_ids(self.data.sectors["A"])[seat_index]
        holds = self.ticketing.hold_season(self.alice, SalesChannel.WEB, self.data.competition.pk, [seat])
        self.ticketing.checkout(self.alice, SalesChannel.WEB, PaymentMethod.CARD, [t.pk for t in holds])
        return Ticket.objects.get(pk=holds[0].pk)

    def set_active(self, match):
        Match.objects.filter(status=MatchStatus.ACTIVE).update(status=MatchStatus.PLANNED)
        Match.objects.filter(pk=match.pk).update(status=MatchStatus.ACTIVE)

    def test_a_sold_single_ticket_is_granted_once_for_its_match(self):
        ticket = self.sell_single()
        self.set_active(self.data.match)

        first = self.access.check_entry(ticket.ticket_number)
        second = self.access.check_entry(ticket.ticket_number)

        self.assertEqual(first.result, EntryResult.GRANTED)
        self.assertEqual((second.result, second.reason), (EntryResult.DENIED, "ticket already used for this match"))
        self.assertEqual(self.access.count_used_for_match(self.data.match.pk), 1)

    def test_a_season_ticket_is_used_once_per_match_of_the_competition(self):
        ticket = self.sell_season()

        self.set_active(self.data.match)
        self.assertEqual(self.access.check_entry(ticket.ticket_number).result, EntryResult.GRANTED)
        self.assertEqual(self.access.check_entry(ticket.ticket_number).result, EntryResult.DENIED)

        self.set_active(self.data.later)
        self.assertEqual(self.access.check_entry(ticket.ticket_number).result, EntryResult.GRANTED)
        self.assertEqual(TicketUsage.objects.filter(ticket=ticket).count(), 2)

    def test_no_active_match_denies_entry(self):
        ticket = self.sell_single()

        decision = self.access.check_entry(ticket.ticket_number)

        self.assertEqual((decision.result, decision.reason), (EntryResult.DENIED, "no match is active"))

    def test_several_active_matches_deny_entry(self):
        ticket = self.sell_single()
        Match.objects.filter(pk__in=[self.data.match.pk, self.data.later.pk]).update(status=MatchStatus.ACTIVE)

        self.assertEqual(self.access.check_entry(ticket.ticket_number).reason, "several matches are active")

    def test_an_unknown_or_unpaid_ticket_is_denied(self):
        seat = seat_ids(self.data.sectors["A"])[3]
        self.ticketing.hold_single_match(self.alice, SalesChannel.WEB, self.data.match.pk, [seat])
        self.set_active(self.data.match)

        self.assertEqual(self.access.check_entry("TTT-AAAA-AAAA-AAAA").reason, "ticket is unknown or not sold")
        self.assertEqual(self.access.check_entry(None).result, EntryResult.DENIED)
        self.assertEqual(self.access.check_entry("").result, EntryResult.DENIED)

    def test_a_ticket_for_another_match_is_denied(self):
        ticket = self.sell_single(match=self.data.later)
        self.set_active(self.data.match)

        decision = self.access.check_entry(ticket.ticket_number)

        self.assertEqual((decision.result, decision.reason), (EntryResult.DENIED, "ticket is not valid for this match"))

    def test_a_cancelled_ticket_is_denied(self):
        ticket = self.sell_single()
        self.set_active(self.data.match)
        Ticket.objects.filter(pk=ticket.pk).update(status="CANCELLED")

        self.assertEqual(self.access.check_entry(ticket.ticket_number).result, EntryResult.DENIED)

    def test_unexpected_errors_fail_closed(self):
        ticket = self.sell_single()
        self.set_active(self.data.match)

        with mock.patch.object(self.venue, "active_matches", side_effect=RuntimeError("database gone")):
            decision = self.access.check_entry(ticket.ticket_number)

        self.assertEqual((decision.result, decision.reason), (EntryResult.DENIED, "system error"))

    def test_denied_scans_are_not_stored(self):
        self.set_active(self.data.match)

        self.access.check_entry("TTT-AAAA-AAAA-AAAA")

        self.assertEqual(TicketUsage.objects.count(), 0)

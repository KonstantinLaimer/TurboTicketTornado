import re
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase

from core.domain import (CancellationNotAllowed, ChannelNotAllowed, CustomerType, FanSectorRestricted, HoldExpired,
                         InvalidSelection, MatchNotOnSale, PaymentMethod, SalesChannel, SeasonTicketNotOffered, SeasonTicketSaleClosed,
                         SeatUnavailable, TicketLimitExceeded, TicketStatus)
from core.interfaces import TicketLookup, Venue
from swd_django_demo.fixtures import KICKOFF, NOW, build_services, build_stadium, later, seat_ids
from ticketing.models import Ticket
from ticketing.services import TicketingService
from venue.models import Match
from core.domain import MatchStatus

TICKET_NUMBER = re.compile(r"^TTT-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}$")


class TicketingRulesTestCase(TestCase):
    def setUp(self):
        self.data = build_stadium()
        self.venue, self.customers, self.ticketing, self.access = build_services(NOW)
        self.sector_a = self.data.sectors["A"]
        self.sector_c = self.data.sectors["C"]
        self.match = self.data.match
        self.competition_id = self.data.competition.pk

    def info(self, name):
        return self.customers.get_customer(self.data.customers[name].pk)

    def clerk(self):
        return self.info("clerk")

    def hold(self, buyer_name, seats, match=None, categories=None, channel=SalesChannel.WEB):
        buyer = self.info(buyer_name)
        return self.ticketing.hold_single_match(buyer, channel, (match or self.match).pk, seats, categories)

    def sold(self, buyer_name, seats, channel=SalesChannel.WEB):
        holds = self.hold(buyer_name, seats)
        return self.ticketing.checkout(self.info(buyer_name), channel, PaymentMethod.CARD, [t.pk for t in holds])


class SingleMatchHoldTests(TicketingRulesTestCase):
    def test_hold_reserves_seats_for_ten_minutes_at_the_list_price(self):
        tickets = self.hold("alice", seat_ids(self.sector_a)[:2])

        self.assertEqual(len(tickets), 2)
        for ticket in tickets:
            self.assertEqual(ticket.status, TicketStatus.RESERVED)
            self.assertIsNone(ticket.purchase_id)
            self.assertEqual(ticket.reserved_until, NOW + timedelta(minutes=10))
            self.assertEqual(ticket.price, Decimal("50.00"))
            self.assertEqual(ticket.customer_type, CustomerType.REGULAR)

    def test_reduced_price_is_half_of_the_list_price(self):
        seat = seat_ids(self.sector_a)[0]
        ticket = self.hold("bob", [seat], categories={seat: CustomerType.REDUCED_PRICE})[0]

        self.assertEqual(ticket.price, Decimal("25.00"))
        self.assertEqual(ticket.customer_type, CustomerType.REDUCED_PRICE)

    def test_half_price_rounds_half_up_to_the_cent(self):
        self.assertEqual(TicketingService._price(Decimal("33.33"), CustomerType.REDUCED_PRICE), Decimal("16.67"))

    def test_a_taken_seat_cannot_be_held_again(self):
        seat = seat_ids(self.sector_a)[0]
        self.hold("alice", [seat])

        with self.assertRaises(SeatUnavailable):
            self.hold("bob", [seat])

    def test_an_expired_hold_frees_its_seat_for_the_next_customer(self):
        seat = seat_ids(self.sector_a)[0]
        first = self.hold("alice", [seat])[0]

        _, _, later_ticketing, _ = build_services(later(11))
        later_ticketing.hold_single_match(self.info("bob"), SalesChannel.WEB, self.match.pk, [seat])

        first.refresh_from_db()
        self.assertEqual(first.status, TicketStatus.CANCELLED)

    def test_an_expired_hold_no_longer_counts_as_taken(self):
        seat = seat_ids(self.sector_a)[0]
        self.hold("alice", [seat])

        _, _, later_ticketing, _ = build_services(later(11))
        self.assertEqual(later_ticketing.seats_taken_for_match(self.match.pk, [seat]), set())

    def test_one_customer_holds_at_most_four_seats_per_match(self):
        row_one = seat_ids(self.sector_a, row=1)
        self.hold("alice", row_one[:4])

        with self.assertRaises(TicketLimitExceeded):
            self.hold("alice", seat_ids(self.sector_a, row=2)[:1])

    def test_the_limit_is_counted_per_match(self):
        self.hold("alice", seat_ids(self.sector_a, row=1)[:4])

        # a different match of the same competition has its own limit
        tickets = self.hold("alice", seat_ids(self.sector_a, row=2)[:1], match=self.data.later)
        self.assertEqual(len(tickets), 1)

    def test_more_than_four_seats_or_duplicates_are_refused(self):
        seats = seat_ids(self.sector_a)
        with self.assertRaises(InvalidSelection):
            self.hold("alice", seats[:4] + seat_ids(self.sector_a, row=2)[:1])
        with self.assertRaises(InvalidSelection):
            self.hold("alice", [seats[0], seats[0]])

    def test_a_match_that_is_not_planned_is_not_on_sale(self):
        Match.objects.filter(pk=self.match.pk).update(status=MatchStatus.ACTIVE)

        with self.assertRaises(MatchNotOnSale):
            self.hold("alice", seat_ids(self.sector_a)[:1])


class FanSectorAndPriceCategoryTests(TicketingRulesTestCase):
    def test_fan_sector_is_only_sold_to_fan_club_members(self):
        seat = seat_ids(self.sector_c)[0]

        with self.assertRaises(FanSectorRestricted):
            self.hold("alice", [seat])
        ticket = self.hold("fan", [seat])[0]
        self.assertEqual(ticket.customer_type, CustomerType.FAN_CLUB_MEMBER)
        self.assertEqual(ticket.price, Decimal("30.00"))

    def test_anonymous_box_office_buyers_cannot_get_the_fan_sector(self):
        with self.assertRaises(FanSectorRestricted):
            self.ticketing.hold_single_match(self.clerk(), SalesChannel.BOX_OFFICE, self.match.pk,
                                             seat_ids(self.sector_c)[:1], buyer=None)

    def test_fan_club_price_category_is_only_valid_in_the_fan_sector(self):
        seat = seat_ids(self.sector_a)[0]

        with self.assertRaises(InvalidSelection):
            self.hold("fan", [seat], categories={seat: CustomerType.FAN_CLUB_MEMBER})


class SeasonTicketConflictTests(TicketingRulesTestCase):
    def test_a_season_ticket_blocks_single_tickets_of_every_match(self):
        seat = seat_ids(self.sector_a)[0]
        self.ticketing.checkout(self.info("alice"), SalesChannel.WEB, PaymentMethod.CARD,
                                [t.pk for t in self.ticketing.hold_season(self.info("alice"), SalesChannel.WEB,
                                                                          self.competition_id, [seat])])

        for match in (self.match, self.data.later):
            with self.assertRaises(SeatUnavailable):
                self.hold("bob", [seat], match=match)

    def test_a_single_ticket_blocks_a_season_ticket_for_the_competition(self):
        seat = seat_ids(self.sector_a)[1]
        self.sold("alice", [seat])

        with self.assertRaises(SeatUnavailable):
            self.ticketing.hold_season(self.info("bob"), SalesChannel.WEB, self.competition_id, [seat])

    def test_a_single_ticket_for_one_match_leaves_the_seat_free_for_other_matches(self):
        seat = seat_ids(self.sector_a)[2]
        self.sold("alice", [seat])

        tickets = self.hold("bob", [seat], match=self.data.later)
        self.assertEqual(len(tickets), 1)

    def test_a_season_ticket_needs_a_customer_account(self):
        with self.assertRaises(ChannelNotAllowed):
            self.ticketing.hold_season(self.clerk(), SalesChannel.BOX_OFFICE, self.competition_id,
                                       seat_ids(self.sector_a)[:1], buyer=None)

    def test_season_sale_closes_at_the_first_kickoff(self):
        _, _, ticketing, _ = build_services(KICKOFF + timedelta(minutes=1))

        with self.assertRaises(SeasonTicketSaleClosed):
            ticketing.hold_season(self.info("alice"), SalesChannel.WEB, self.competition_id,
                                  seat_ids(self.sector_a)[:1])

    def test_season_limit_is_four_per_competition(self):
        self.ticketing.hold_season(self.info("alice"), SalesChannel.WEB, self.competition_id,
                                   seat_ids(self.sector_a)[:4])

        with self.assertRaises(TicketLimitExceeded):
            self.ticketing.hold_season(self.info("alice"), SalesChannel.WEB, self.competition_id,
                                       seat_ids(self.sector_a, row=2)[:1])

    def test_a_block_without_season_price_refuses_season_tickets(self):
        with self.assertRaises(SeasonTicketNotOffered):
            self.ticketing.hold_season(self.info("alice"), SalesChannel.WEB, self.competition_id,
                                       seat_ids(self.data.sectors["B"])[:1])


class CheckoutTests(TicketingRulesTestCase):
    def test_checkout_sells_the_held_seats_and_issues_ticket_numbers(self):
        holds = self.hold("alice", seat_ids(self.sector_a)[:2])

        purchase = self.ticketing.checkout(self.info("alice"), SalesChannel.WEB, PaymentMethod.CARD,
                                           [t.pk for t in holds])

        self.assertEqual(purchase.total, Decimal("100.00"))
        self.assertEqual(purchase.channel, SalesChannel.WEB)
        for ticket in Ticket.objects.filter(purchase=purchase):
            self.assertEqual(ticket.status, TicketStatus.SOLD)
            self.assertIsNone(ticket.reserved_until)
            self.assertRegex(ticket.ticket_number, TICKET_NUMBER)

    def test_an_expired_hold_cannot_be_checked_out(self):
        holds = self.hold("alice", seat_ids(self.sector_a)[:1])
        _, _, late, _ = build_services(later(11))

        with self.assertRaises(HoldExpired):
            late.checkout(self.info("alice"), SalesChannel.WEB, PaymentMethod.CARD, [t.pk for t in holds])

    def test_a_customer_cannot_check_out_someone_elses_hold(self):
        holds = self.hold("bob", seat_ids(self.sector_a)[:1])

        with self.assertRaises(InvalidSelection):
            self.ticketing.checkout(self.info("alice"), SalesChannel.WEB, PaymentMethod.CARD, [t.pk for t in holds])

    def test_online_sales_accept_card_only(self):
        holds = self.hold("alice", seat_ids(self.sector_a)[:1])

        with self.assertRaises(ChannelNotAllowed):
            self.ticketing.checkout(self.info("alice"), SalesChannel.WEB, PaymentMethod.CASH, [t.pk for t in holds])

    def test_the_box_office_takes_cash_for_an_anonymous_single_ticket(self):
        clerk = self.clerk()
        holds = self.ticketing.hold_single_match(clerk, SalesChannel.BOX_OFFICE, self.match.pk,
                                                 seat_ids(self.sector_a)[:1], buyer=None)
        self.assertIsNone(holds[0].customer_id)

        purchase = self.ticketing.checkout(clerk, SalesChannel.BOX_OFFICE, PaymentMethod.CASH,
                                           [t.pk for t in holds])
        self.assertEqual(purchase.payment_method, PaymentMethod.CASH)
        self.assertEqual(Ticket.objects.get(pk=holds[0].pk).status, TicketStatus.SOLD)


class ChannelRuleTests(TicketingRulesTestCase):
    def test_anonymous_visitors_cannot_buy_online(self):
        with self.assertRaises(ChannelNotAllowed):
            self.ticketing.hold_single_match(None, SalesChannel.WEB, self.match.pk, seat_ids(self.sector_a)[:1])

    def test_only_box_office_clerks_operate_the_box_office(self):
        with self.assertRaises(ChannelNotAllowed):
            self.ticketing.hold_single_match(self.info("alice"), SalesChannel.BOX_OFFICE, self.match.pk,
                                             seat_ids(self.sector_a)[:1])

    def test_anonymous_season_tickets_are_refused_at_the_box_office(self):
        with self.assertRaises(ChannelNotAllowed):
            self.ticketing.hold_season(self.clerk(), SalesChannel.BOX_OFFICE, self.competition_id,
                                       seat_ids(self.sector_a)[:1], buyer=None)

    def test_online_a_customer_cannot_buy_for_another_account(self):
        with self.assertRaises(ChannelNotAllowed):
            self.ticketing.hold_single_match(self.info("alice"), SalesChannel.WEB, self.match.pk,
                                             seat_ids(self.sector_a)[:1], buyer=self.info("bob"))


class CancellationTests(TicketingRulesTestCase):
    def test_customers_cancel_their_own_holds(self):
        ticket = self.hold("alice", seat_ids(self.sector_a)[:1])[0]

        cancelled = self.ticketing.cancel(self.info("alice"), ticket.pk)

        self.assertEqual(cancelled.status, TicketStatus.CANCELLED)

    def test_customers_cannot_cancel_other_holds_or_sold_tickets(self):
        hold = self.hold("alice", seat_ids(self.sector_a)[:1])[0]
        with self.assertRaises(CancellationNotAllowed):
            self.ticketing.cancel(self.info("bob"), hold.pk)

        sold = self.sold("alice", seat_ids(self.sector_a)[1:2])
        sold_ticket = Ticket.objects.filter(purchase=sold).first()
        with self.assertRaises(CancellationNotAllowed):
            self.ticketing.cancel(self.info("alice"), sold_ticket.pk)

    def test_the_box_office_cancels_sold_tickets_until_the_match_is_active(self):
        sold = self.sold("alice", seat_ids(self.sector_a)[:1])
        ticket = Ticket.objects.filter(purchase=sold).first()

        self.assertEqual(self.ticketing.cancel(self.clerk(), ticket.pk).status, TicketStatus.CANCELLED)

    def test_sold_tickets_cannot_be_cancelled_while_the_match_is_active(self):
        sold = self.sold("alice", seat_ids(self.sector_a)[:1])
        ticket = Ticket.objects.filter(purchase=sold).first()
        Match.objects.filter(pk=self.match.pk).update(status=MatchStatus.ACTIVE)

        with self.assertRaises(CancellationNotAllowed):
            self.ticketing.cancel(self.clerk(), ticket.pk)


class SeatStateTests(TicketingRulesTestCase):
    def test_sold_tickets_are_counted_for_the_match_and_the_competition(self):
        self.sold("alice", seat_ids(self.sector_a)[:2])
        self.ticketing.checkout(self.info("fan"), SalesChannel.WEB, PaymentMethod.CARD, [
            t.pk for t in self.ticketing.hold_season(self.info("fan"), SalesChannel.WEB, self.competition_id,
                                                     seat_ids(self.sector_c)[:1])])

        # two single tickets for the first match, and the season ticket counts for every match of the competition
        self.assertEqual(self.ticketing.count_sold_for_match(self.match.pk), 3)
        self.assertEqual(self.ticketing.count_sold_for_match(self.data.later.pk), 1)

    def test_find_sold_ticket_accepts_typed_numbers_and_ignores_holds(self):
        sold = self.sold("alice", seat_ids(self.sector_a)[:1])
        number = Ticket.objects.get(purchase=sold).ticket_number
        typed = number.lower().replace("-", " ")

        self.assertEqual(self.ticketing.find_sold_ticket(typed).ticket_number, number)
        self.hold("bob", seat_ids(self.sector_a)[1:2])
        self.assertIsNone(self.ticketing.find_sold_ticket("TTT-AAAA-AAAA-AAAA"))

    def test_protocols_are_satisfied(self):
        self.assertIsInstance(self.venue, Venue)
        self.assertIsInstance(self.ticketing, TicketLookup)

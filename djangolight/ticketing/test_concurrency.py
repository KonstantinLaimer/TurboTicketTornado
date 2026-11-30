import threading

from django.db import OperationalError, connection
from django.test import TransactionTestCase, skipUnlessDBFeature

from core.domain import PaymentMethod, SalesChannel, SeatUnavailable, TicketLimitExceeded
from customers.models import Customer
from swd_django_demo.fixtures import NOW, build_services, build_stadium, seat_ids
from ticketing.models import Ticket

"""
Concurrency guarantees of ADR 0003 (0 % double bookings).

TransactionTestCase, because every thread opens its own database connection and must see committed rows.
The tests that need real row locks are skipped where the database has none (SQLite). Their MariaDB run is
`just test-mariadb`, which is the proof required by AGENTS.md. The invariant that does not depend on locks
(never more than one winner) runs everywhere.
"""

THREADS = 8


def _is_lock_error(error: Exception) -> bool:
    return isinstance(error, OperationalError)


class RaceHarness(TransactionTestCase):
    def race(self, attempts):
        """Runs every callable at the same moment; returns (results, errors)."""
        start = threading.Barrier(len(attempts))
        lock = threading.Lock()
        results, errors = [], []

        def run(attempt):
            try:
                start.wait()
                value = attempt()
                with lock:
                    results.append(value)
            except Exception as e:
                with lock:
                    errors.append(e)
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=(attempt,)) for attempt in attempts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results, errors


class SeatRaceTests(RaceHarness):
    def setUp(self):
        self.data = build_stadium()
        self.seat = seat_ids(self.data.sectors["A"])[0]
        self.customers = [Customer.objects.create(username=f"racer{i}") for i in range(THREADS)]

    def _hold_for(self, customer, match=None, seats=None):
        _, customer_service, ticketing, _ = build_services(NOW)
        info = customer_service.get_customer(customer.pk)
        return lambda: ticketing.hold_single_match(info, SalesChannel.WEB, (match or self.data.match).pk,
                                                   seats or [self.seat])

    def test_threads_reserving_the_same_seat_leave_exactly_one_winner(self):
        results, errors = self.race([self._hold_for(c) for c in self.customers])

        self.assertLessEqual(len(results), 1)
        for error in errors:
            self.assertTrue(isinstance(error, SeatUnavailable) or _is_lock_error(error), repr(error))
        if not errors:
            self.assertEqual(len(results), 1)
        self.assertEqual(Ticket.objects.filter(seat_id=self.seat).exclude(status="CANCELLED").count(), len(results))

    def test_a_single_ticket_and_a_season_ticket_for_the_same_seat_never_both_win(self):
        _, customer_service, ticketing, _ = build_services(NOW)
        attempts = []
        for customer in self.customers[:THREADS // 2]:
            info = customer_service.get_customer(customer.pk)
            attempts.append(lambda info=info: ticketing.hold_single_match(info, SalesChannel.WEB,
                                                                          self.data.match.pk, [self.seat]))
        for customer in self.customers[THREADS // 2:]:
            info = customer_service.get_customer(customer.pk)
            attempts.append(lambda info=info: ticketing.hold_season(info, SalesChannel.WEB,
                                                                    self.data.competition.pk, [self.seat]))

        results, errors = self.race(attempts)

        self.assertLessEqual(len(results), 1)
        self.assertEqual(Ticket.objects.filter(seat_id=self.seat).exclude(status="CANCELLED").count(), len(results))

    @skipUnlessDBFeature("has_select_for_update")
    def test_one_customer_cannot_exceed_the_limit_in_parallel(self):
        # eight parallel requests of the same customer, each for a different seat of row 1 and 2
        seats = seat_ids(self.data.sectors["A"])
        customer = self.customers[0]
        attempts = [self._hold_for(customer, seats=[seat]) for seat in seats[:THREADS]]

        results, errors = self.race(attempts)

        self.assertEqual(len(results), 4)
        self.assertTrue(all(isinstance(e, TicketLimitExceeded) for e in errors), errors)


class EntryRaceTests(RaceHarness):
    def setUp(self):
        from venue.models import Match
        self.data = build_stadium()
        _, customer_service, ticketing, _ = build_services(NOW)
        alice = customer_service.get_customer(self.data.customers["alice"].pk)
        seat = seat_ids(self.data.sectors["A"])[0]
        holds = ticketing.hold_single_match(alice, SalesChannel.WEB, self.data.match.pk, [seat])
        ticketing.checkout(alice, SalesChannel.WEB, PaymentMethod.CARD, [t.pk for t in holds])
        self.number = Ticket.objects.get(pk=holds[0].pk).ticket_number
        # the match starts only after the sale: entry is possible while it is ACTIVE
        Match.objects.filter(pk=self.data.match.pk).update(status="ACTIVE")

    def test_parallel_scans_of_one_ticket_grant_entry_exactly_once(self):
        from access.models import TicketUsage
        _, _, _, access = build_services(NOW)

        results, errors = self.race([lambda: access.check_entry(self.number) for _ in range(THREADS)])

        granted = [r for r in results if r.result == "GRANTED"]
        self.assertLessEqual(len(granted), 1)
        self.assertEqual(TicketUsage.objects.count(), len(granted))
        self.assertEqual(errors, [])
        if not any(r.reason == "system error" for r in results):
            self.assertEqual(len(granted), 1)

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.domain import CustomerType, PaymentMethod, SalesChannel, TicketKind, TicketStatus


class TicketQuerySet(models.QuerySet):
    def active(self, now=None):
        """The one place that defines an Active Ticket (ADR 0002): sold, or a hold that has not expired yet."""
        now = now or timezone.now()
        return self.filter(Q(status=TicketStatus.SOLD) | Q(status=TicketStatus.RESERVED, reserved_until__gt=now))


class Purchase(models.Model):
    purchased_at = models.DateTimeField(default=timezone.now)
    channel = models.CharField(max_length=10, choices=SalesChannel.choices)
    payment_method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    total = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self) -> str:
        return f"Purchase {self.pk} ({self.channel})"


class Ticket(models.Model):
    """One table for both kinds of tickets (ADR 0007). The proxies SingleMatchTicket and SeasonTicket add behaviour."""

    objects = TicketQuerySet.as_manager()

    kind = models.CharField(max_length=20, choices=TicketKind.choices)
    seat = models.ForeignKey("venue.Seat", on_delete=models.PROTECT, related_name="tickets")
    match = models.ForeignKey("venue.Match", on_delete=models.PROTECT, null=True, blank=True, related_name="tickets")
    competition = models.ForeignKey("venue.Competition", on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="season_tickets")
    # None only for anonymous single-match tickets sold at the box office (AGENTS.md, Kanal-Matrix)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="tickets")
    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, null=True, blank=True, related_name="tickets")
    status = models.CharField(max_length=10, choices=TicketStatus.choices, default=TicketStatus.RESERVED)
    # Price Category (ADR 0001): the customer type this ticket was priced with
    customer_type = models.CharField(max_length=20, choices=CustomerType.choices, default=CustomerType.REGULAR)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    reserved_until = models.DateTimeField(null=True, blank=True)
    ticket_number = models.CharField(max_length=19, unique=True, null=True, blank=True)

    class Meta:
        constraints = [
            # exactly the foreign key that matches the kind is set (ADR 0007)
            models.CheckConstraint(
                condition=(Q(kind=TicketKind.SINGLE_MATCH, match__isnull=False, competition__isnull=True) |
                           Q(kind=TicketKind.SEASON, competition__isnull=False, match__isnull=True)),
                name="ticket_kind_matches_reference",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.ticket_number or 'hold'} {self.kind} seat={self.seat_id} {self.status}"


class SingleMatchTicket(Ticket):
    objects = TicketQuerySet.as_manager()

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.kind = TicketKind.SINGLE_MATCH
        super().save(*args, **kwargs)


class SeasonTicket(Ticket):
    objects = TicketQuerySet.as_manager()

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.kind = TicketKind.SEASON
        super().save(*args, **kwargs)

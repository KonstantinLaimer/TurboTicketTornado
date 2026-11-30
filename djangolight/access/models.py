from django.db import models
from django.utils import timezone


class TicketUsage(models.Model):
    """Proof that a ticket was admitted to a match. Only GRANTED scans are stored (ADR 0008).

    The unconditional unique constraint works on every database, MariaDB included, so two turnstiles that scan
    the same ticket at the same moment admit it only once.
    """
    ticket = models.ForeignKey("ticketing.Ticket", on_delete=models.PROTECT, related_name="usages")
    match = models.ForeignKey("venue.Match", on_delete=models.PROTECT, related_name="usages")
    scanned_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["ticket", "match"], name="unique_usage_per_ticket_and_match")]

    def __str__(self) -> str:
        return f"ticket {self.ticket_id} entered match {self.match_id}"

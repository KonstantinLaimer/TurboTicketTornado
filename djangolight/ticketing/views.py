from decimal import Decimal
from functools import wraps
from typing import Optional

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST
import segno

from core.domain import (CustomerInfo, CustomerType, PaymentMethod, SalesChannel, SeatInfo, TicketingError,
                         TicketStatus)
from ticketing.models import Purchase, Ticket


def _container():
    return apps.get_app_config("swd_django_demo").container


def _actor(request: HttpRequest) -> Optional[CustomerInfo]:
    """The logged-in customer as the ticketing service sees it; None for anonymous visitors."""
    if not request.user.is_authenticated:
        return None
    return _container().customer_service().get_customer(request.user.pk)


def staff_required(view):
    """The box office is only operated by a Box Office Clerk (AGENTS.md, Kanal-Matrix)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if kwargs.get("channel") == SalesChannel.BOX_OFFICE and not (request.user.is_authenticated and request.user.is_staff):
            if not request.user.is_authenticated:
                return redirect(f"/accounts/login/?next={request.path}")
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def sales_view(view):
    """Online channels need a customer login; the box office needs a staff login. Both are enforced here, once."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if kwargs.get("channel") == SalesChannel.BOX_OFFICE:
            return staff_required(view)(request, *args, **kwargs)
        return login_required(view)(request, *args, **kwargs)
    return wrapper


def _ns(request: HttpRequest) -> str:
    """URL namespace of the current channel, e.g. 'web', so that redirects stay on the same entry point."""
    return request.resolver_match.namespace


# ------------------------------------------------------------------ catalog pages

@sales_view
def match_list(request: HttpRequest, channel: str) -> HttpResponse:
    matches = _container().venue_service().planned_matches()
    return render(request, "ticketing/match_list.html", {"matches": matches, "channel": channel})


@sales_view
def competition_list(request: HttpRequest, channel: str) -> HttpResponse:
    competitions = _container().venue_service().competitions()
    return render(request, "ticketing/competition_list.html", {"competitions": competitions, "channel": channel})


# ------------------------------------------------------------------ seat selection (UC-01 and UC-03)

def _grid(venue, sector_id: Optional[int], row: Optional[int]) -> tuple[list, list, list[SeatInfo]]:
    sectors = venue.sectors()
    if sector_id is None and sectors:
        sector_id = sectors[0].id
    rows = venue.rows(sector_id) if sector_id is not None else []
    if row is None and rows:
        row = rows[0]
    seats = venue.seats_in_row(sector_id, row) if sector_id is not None and row is not None else []
    return sectors, rows, seats


def _seat_request(request: HttpRequest) -> tuple[list[int], dict[int, CustomerType]]:
    seat_ids = [int(x) for x in request.POST.getlist("seat")]
    categories = {}
    for seat_id in seat_ids:
        category = request.POST.get(f"category_{seat_id}", CustomerType.REGULAR)
        categories[seat_id] = CustomerType(category)
    return seat_ids, categories


def _buyer_from_form(request: HttpRequest, channel: str) -> tuple[Optional[CustomerInfo], Optional[str]]:
    """Box office only: staff may sell for a registered customer; the username is looked up, never trusted as a flag."""
    if channel != SalesChannel.BOX_OFFICE:
        return None, None
    username = request.POST.get("buyer", "").strip()
    if not username:
        return None, None
    buyer = _container().customer_service().find_customer(username)
    if buyer is None:
        return None, f"no customer named {username!r}"
    return buyer, None


def _select(request: HttpRequest, channel: str, *, match_id: Optional[int] = None,
            competition_id: Optional[int] = None) -> HttpResponse:
    container = _container()
    venue, ticketing = container.venue_service(), container.ticketing_service()
    actor = _actor(request)
    if match_id is not None:
        target = venue.get_match(match_id)
        if target is None:
            raise PermissionDenied
        taken_for = ticketing.seats_taken_for_match
        competition_name = str(target)
    else:
        target = venue.get_competition(competition_id)
        if target is None:
            raise PermissionDenied
        taken_for = ticketing.seats_taken_for_competition
        competition_name = str(target)

    if request.method == "POST":
        seat_ids, categories = _seat_request(request)
        buyer, buyer_error = _buyer_from_form(request, channel)
        if buyer_error:
            messages.error(request, buyer_error)
            return redirect(request.get_full_path())
        try:
            if match_id is not None:
                tickets = ticketing.hold_single_match(actor, channel, match_id, seat_ids, categories, buyer=buyer)
            else:
                tickets = ticketing.hold_season(actor, channel, competition_id, seat_ids, categories, buyer=buyer)
        except TicketingError as e:
            messages.error(request, str(e))
            return redirect(request.get_full_path())
        request.session["holds"] = [t.pk for t in tickets]
        return redirect(f"{_ns(request)}:checkout")

    sector_id = request.GET.get("sector")
    row = request.GET.get("row")
    sectors, rows, seats = _grid(venue, int(sector_id) if sector_id else None, int(row) if row else None)
    taken = taken_for(target.id, [s.id for s in seats])
    return render(request, "ticketing/select_seats.html", {
        "target_name": competition_name, "channel": channel, "sectors": sectors, "rows": rows,
        "seats": seats, "taken": taken, "categories": CustomerType.choices,
        "sector_id": int(sector_id) if sector_id else (sectors[0].id if sectors else None),
        "row": int(row) if row else (rows[0] if rows else None),
        "is_season": match_id is None,
        "back": f"{_ns(request)}:{'match_list' if match_id is not None else 'competition_list'}",
    })


@sales_view
def select_match_seats(request: HttpRequest, channel: str, match_id: int) -> HttpResponse:
    return _select(request, channel, match_id=match_id)


@sales_view
def select_season_seats(request: HttpRequest, channel: str, competition_id: int) -> HttpResponse:
    return _select(request, channel, competition_id=competition_id)


# ------------------------------------------------------------------ checkout (holds with countdown)

@sales_view
def checkout(request: HttpRequest, channel: str) -> HttpResponse:
    container = _container()
    ticketing = container.ticketing_service()
    actor = _actor(request)
    hold_ids = request.session.get("holds", [])
    holds = list(Ticket.objects.filter(pk__in=hold_ids, status=TicketStatus.RESERVED)
                 .select_related("seat__sector", "match", "competition").order_by("seat_id"))

    if request.method == "POST":
        payment = request.POST.get("payment", PaymentMethod.CARD)
        buyer, buyer_error = _buyer_from_form(request, channel)
        if buyer_error:
            messages.error(request, buyer_error)
            return redirect(f"{_ns(request)}:checkout")
        try:
            purchase = ticketing.checkout(actor, channel, payment, [t.pk for t in holds], buyer=buyer)
        except TicketingError as e:
            messages.error(request, str(e))
            return redirect(f"{_ns(request)}:checkout")
        request.session.pop("holds", None)
        return redirect(f"{_ns(request)}:purchase", purchase_id=purchase.pk)

    seconds_left = 0
    if holds and holds[0].reserved_until:
        seconds_left = max(0, int((holds[0].reserved_until - timezone.now()).total_seconds()))
    total = sum((t.price for t in holds), Decimal("0.00"))
    payments = [PaymentMethod.CASH, PaymentMethod.CARD] if channel == SalesChannel.BOX_OFFICE else [PaymentMethod.CARD]
    return render(request, "ticketing/checkout.html", {
        "holds": holds, "seconds_left": seconds_left, "total": total, "payments": payments, "channel": channel,
    })


@sales_view
def purchase_detail(request: HttpRequest, channel: str, purchase_id: int) -> HttpResponse:
    purchase = get_object_or_404(Purchase.objects.prefetch_related("tickets__seat__sector", "tickets__match",
                                                                  "tickets__competition"), pk=purchase_id)
    tickets = list(purchase.tickets.all())
    # a ticket is shown to its buyer and to the box office; anonymous box office tickets are staff only
    if not request.user.is_staff and not any(t.customer_id == request.user.pk for t in tickets):
        raise PermissionDenied
    # the QR code contains only the ticket number (AGENTS.md, Ticket Number)
    entries = [{"ticket": t, "qr": mark_safe(segno.make(t.ticket_number, error="m").svg_inline(scale=4))}
               for t in tickets if t.ticket_number]
    return render(request, "ticketing/purchase_detail.html", {
        "purchase": purchase, "entries": entries, "channel": channel,
    })


@sales_view
@require_POST
def cancel_ticket(request: HttpRequest, channel: str, ticket_id: int) -> HttpResponse:
    actor = _actor(request)
    try:
        _container().ticketing_service().cancel(actor, ticket_id)
        messages.success(request, "Ticket cancelled.")
    except TicketingError as e:
        messages.error(request, str(e))
    return redirect(f"{_ns(request)}:my_tickets" if not actor.is_staff else f"{_ns(request)}:match_list")


@sales_view
def my_tickets(request: HttpRequest, channel: str) -> HttpResponse:
    tickets = _container().ticketing_service().tickets_of(request.user.pk)
    return render(request, "ticketing/my_tickets.html", {"tickets": tickets, "channel": channel})

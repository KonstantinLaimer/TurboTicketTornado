from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import wraps
from typing import Optional

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST
import segno

from core.domain import (CompetitionType, CustomerInfo, CustomerType, PaymentMethod, SalesChannel, SeatInfo,
                         TicketingError, TicketStatus)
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


def _int_param(value: Optional[str]) -> Optional[int]:
    """Parses a query or form value; malformed input becomes None instead of a server error (HTTP 500)."""
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _seat_request(request: HttpRequest) -> tuple[list[int], dict[int, CustomerType]]:
    seat_ids = [s for s in (_int_param(x) for x in request.POST.getlist("seat")) if s is not None]
    categories = {}
    for seat_id in seat_ids:
        try:
            categories[seat_id] = CustomerType(request.POST.get(f"category_{seat_id}", CustomerType.REGULAR))
        except ValueError:
            raise TicketingError("unknown price category")
    return seat_ids, categories


def _safe_next(request: HttpRequest, fallback: str) -> str:
    """Redirect target taken from a form field, accepted only if it points to this host."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return target
    return fallback


def _buyer_from_form(request: HttpRequest, channel: str, *, from_session: bool = False
                     ) -> tuple[Optional[CustomerInfo], Optional[str]]:
    """Box office only: staff may sell for a registered customer; the username is looked up, never trusted as a flag.

    At checkout the buyer chosen during seat selection (kept in the session) is used when the form field is empty.
    """
    if channel != SalesChannel.BOX_OFFICE:
        return None, None
    username = request.POST.get("buyer", "").strip()
    if not username and from_session:
        username = request.session.get("buyer", "")
    if not username:
        return None, None
    buyer = _container().customer_service().find_customer(username)
    if buyer is None:
        return None, f"no customer named {username!r}"
    return buyer, None


def _price_table(venue, target, is_match: bool, sectors) -> list[dict]:
    """Base price per category for every sector, as the customer will be charged (REDUCED_PRICE = 50 %)."""
    today = timezone.localdate()
    competition_type = target.competition_type if is_match else target.type
    rows = []
    for sector in sectors:
        quote = venue.price_for(sector.id, competition_type, today)
        price = None
        if quote is not None:
            price = quote.single_match_price if is_match else quote.season_ticket_price
        rows.append({
            "sector": sector, "regular": price,
            "reduced": (price * Decimal("0.5")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if price is not None else None,
        })
    return rows


def _select(request: HttpRequest, channel: str, *, match_id: Optional[int] = None,
            competition_id: Optional[int] = None) -> HttpResponse:
    container = _container()
    venue, ticketing = container.venue_service(), container.ticketing_service()
    actor = _actor(request)
    if match_id is not None:
        target = venue.get_match(match_id)
        if target is None:
            raise Http404("match not found")
        taken_for = ticketing.seats_taken_for_match
        competition_name = str(target)
    else:
        target = venue.get_competition(competition_id)
        if target is None:
            raise Http404("competition not found")
        taken_for = ticketing.seats_taken_for_competition
        competition_name = str(target)

    if request.method == "POST":
        buyer, buyer_error = _buyer_from_form(request, channel)
        if buyer_error:
            messages.error(request, buyer_error)
            return redirect(request.get_full_path())
        try:
            seat_ids, categories = _seat_request(request)
            if match_id is not None:
                tickets = ticketing.hold_single_match(actor, channel, match_id, seat_ids, categories, buyer=buyer)
            else:
                tickets = ticketing.hold_season(actor, channel, competition_id, seat_ids, categories, buyer=buyer)
        except TicketingError as e:
            messages.error(request, str(e))
            return redirect(request.get_full_path())
        request.session["buyer"] = buyer.username if buyer else ""
        # add to the holds already in the session instead of replacing them, so no hold is lost from view
        request.session["holds"] = list(request.session.get("holds", [])) + [t.pk for t in tickets]
        return redirect(f"{_ns(request)}:checkout")

    sector_id = _int_param(request.GET.get("sector"))
    row = _int_param(request.GET.get("row"))
    sectors, rows, seats = _grid(venue, sector_id, row)
    taken = taken_for(target.id, [s.id for s in seats])
    return render(request, "ticketing/select_seats.html", {
        "target_name": competition_name, "channel": channel, "sectors": sectors, "rows": rows,
        "seats": seats, "taken": taken, "categories": CustomerType.choices,
        "sector_id": sector_id if sector_id is not None else (sectors[0].id if sectors else None),
        "row": row if row is not None else (rows[0] if rows else None),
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
    # holds from this session plus the customer's own holds, so nothing blocks seats without being visible;
    # only holds that have not expired count (active() in the model)
    hold_ids = [h for h in request.session.get("holds", []) if isinstance(h, int)]
    holds_by_id = {t.pk: t for t in Ticket.objects.active().filter(pk__in=hold_ids, status=TicketStatus.RESERVED)
                   .select_related("seat__sector", "match", "competition")}
    if actor is not None:
        for t in ticketing.holds_of(request.user.pk):
            holds_by_id.setdefault(t.pk, t)
    holds = sorted(holds_by_id.values(), key=lambda t: (t.reserved_until, t.seat_id))
    request.session["holds"] = [t.pk for t in holds]

    if request.method == "POST":
        payment = request.POST.get("payment", PaymentMethod.CARD)
        buyer, buyer_error = _buyer_from_form(request, channel, from_session=True)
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
        "buyer_prefill": request.session.get("buyer", ""),
        "countdown": f"{seconds_left // 60}:{seconds_left % 60:02d}",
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
    return redirect(_safe_next(request, f"{_ns(request)}:my_tickets"))


@sales_view
def my_tickets(request: HttpRequest, channel: str) -> HttpResponse:
    ticketing = _container().ticketing_service()
    tickets = ticketing.tickets_of(request.user.pk)
    holds = ticketing.holds_of(request.user.pk)
    return render(request, "ticketing/my_tickets.html", {"tickets": tickets, "holds": holds, "channel": channel})


# ------------------------------------------------------------------ box office tools (staff only)

def _staff_only(request: HttpRequest) -> None:
    if not request.user.is_staff:
        raise PermissionDenied


@sales_view
def find_ticket(request: HttpRequest, channel: str) -> HttpResponse:
    """Box office search by Ticket Number; a hit opens the purchase, where staff can cancel the ticket."""
    _staff_only(request)
    number = request.GET.get("number", "").strip()
    if number:
        ticket = _container().ticketing_service().find_ticket_by_number(number)
        if ticket is None:
            messages.error(request, "No ticket with this number.")
        elif ticket.purchase_id is not None:
            return redirect(f"{_ns(request)}:purchase", purchase_id=ticket.purchase_id)
        else:
            messages.info(request, "This ticket is a seat hold without a purchase.")
    return render(request, "ticketing/find_ticket.html", {"number": number, "channel": channel})


@sales_view
def statistics(request: HttpRequest, channel: str) -> HttpResponse:
    """Utilization over a selectable period (PDF S.4): single match, season, or a competition type."""
    _staff_only(request)
    today = timezone.localdate()
    start, end = date(today.year, 1, 1), today
    try:
        if request.GET.get("start"):
            start = date.fromisoformat(request.GET["start"])
        if request.GET.get("end"):
            end = date.fromisoformat(request.GET["end"])
    except ValueError:
        messages.error(request, "Please enter the dates as YYYY-MM-DD.")
        start, end = date(today.year, 1, 1), today
    competition_type = request.GET.get("type") or None
    if competition_type not in CompetitionType.values:
        competition_type = None
    result = _container().venue_service().utilization(
        start, end, CompetitionType(competition_type) if competition_type else None)
    return render(request, "ticketing/statistics.html", {
        "start": start, "end": end, "type": competition_type, "types": CompetitionType.choices,
        "result": result, "channel": channel,
    })


# ------------------------------------------------------------------ match master data (box office, staff only)

@sales_view
def match_manage(request: HttpRequest, channel: str) -> HttpResponse:
    _staff_only(request)
    container = _container()
    ticketing = container.ticketing_service()
    rows = [{"match": m, "has_tickets": ticketing.match_has_tickets(m.id)}
            for m in container.venue_service().all_matches()]
    return render(request, "ticketing/match_manage.html", {"rows": rows, "channel": channel})


@sales_view
def match_edit(request: HttpRequest, channel: str, match_id: Optional[int] = None) -> HttpResponse:
    """Creates a match (match_id None) or edits a PLANNED one. The rules live in VenueService.save_match."""
    _staff_only(request)
    from venue.forms import MatchForm
    from venue.models import Match
    from venue.services import MatchEditError

    container = _container()
    ticketing = container.ticketing_service()
    venue = container.venue_service()
    match = None
    has_tickets = False
    if match_id is not None:
        match = Match.objects.select_related("competition").filter(pk=match_id).first()
        if match is None:
            raise Http404("match not found")
        has_tickets = ticketing.match_has_tickets(match_id)

    if request.method == "POST":
        form = MatchForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                venue.save_match(match_id, data["competition"].pk, data["home_team"].pk, data["away_team"].pk,
                                 data["stadium"].pk, data["kickoff"], has_tickets=has_tickets)
                messages.success(request, "Match saved.")
                return redirect(f"{_ns(request)}:match_manage")
            except MatchEditError as e:
                messages.error(request, str(e))
    else:
        form = MatchForm.from_match(match) if match else MatchForm()
    return render(request, "ticketing/match_form.html", {
        "form": form, "match": match, "has_tickets": has_tickets, "channel": channel,
    })


from datetime import date, datetime, timedelta
from typing import Optional

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from core.domain import (CompetitionInfo, CompetitionType, MatchInfo, MatchStatistics, MatchStatus, PriceQuote,
                         MatchStatusError, SectorInfo, SeatInfo)
from core.interfaces import MatchStatisticsSource
from venue.models import Competition, Match, PriceListEntry, Seat, Sector

# AGENTS.md, set_match_status: the only allowed transitions
ALLOWED_TRANSITIONS = {
    MatchStatus.PLANNED: {MatchStatus.ACTIVE, MatchStatus.CANCELLED},
    MatchStatus.ACTIVE: {MatchStatus.CONDUCTED},
}


# adapter for the Venue interface, backed by the venue app's models
class MatchEditError(Exception):
    """A match rule that blocks creating or editing a match (AGENTS.md, Stammdaten)."""


# a team cannot play twice within this window (kickoff +/-)
TEAM_BREAK = timedelta(hours=2)


class VenueService:
    def __init__(self, statistics: Optional[MatchStatisticsSource] = None):
        # the counts of tickets sold and used come from ticketing and access; venue must not import them
        self.statistics = statistics

    # ------------------------------------------------------------ reads

    @staticmethod
    def _match_info(match: Match) -> MatchInfo:
        return MatchInfo(id=match.id, competition_id=match.competition_id,
                         competition_type=match.competition.type, home_team=match.home_team.name,
                         away_team=match.away_team.name, kickoff=match.kickoff, status=match.status)

    def get_match(self, match_id: int) -> Optional[MatchInfo]:
        match = Match.objects.select_related("competition", "home_team", "away_team").filter(pk=match_id).first()
        return self._match_info(match) if match else None

    def active_matches(self) -> list[MatchInfo]:
        return [self._match_info(m) for m in
                Match.objects.select_related("competition", "home_team", "away_team")
                .filter(status=MatchStatus.ACTIVE)]

    def all_matches(self) -> list[MatchInfo]:
        return [self._match_info(m) for m in
                Match.objects.select_related("competition", "home_team", "away_team").order_by("-kickoff")]

    def planned_matches(self) -> list[MatchInfo]:
        return [self._match_info(m) for m in
                Match.objects.select_related("competition", "home_team", "away_team")
                .filter(status=MatchStatus.PLANNED, kickoff__gte=timezone.now())]

    def competitions(self) -> list[CompetitionInfo]:
        return [CompetitionInfo(id=c.id, name=c.name, type=c.type, season=c.season)
                for c in Competition.objects.all()]

    def get_competition(self, competition_id: int) -> Optional[CompetitionInfo]:
        competition = Competition.objects.filter(pk=competition_id).first()
        if competition is None:
            return None
        return CompetitionInfo(id=competition.id, name=competition.name, type=competition.type,
                               season=competition.season)

    def first_kickoff(self, competition_id: int) -> Optional[datetime]:
        return (Match.objects.filter(competition_id=competition_id)
                .exclude(status=MatchStatus.CANCELLED).order_by("kickoff")
                .values_list("kickoff", flat=True).first())

    def competition_has_active_match(self, competition_id: int) -> bool:
        return Match.objects.filter(competition_id=competition_id, status=MatchStatus.ACTIVE).exists()

    def price_for(self, sector_id: int, competition_type: CompetitionType, on: date) -> Optional[PriceQuote]:
        entry = (PriceListEntry.objects
                 .filter(sector_id=sector_id, competition_type=competition_type, valid_from__lte=on)
                 .filter(Q(valid_until__isnull=True) | Q(valid_until__gte=on))
                 .order_by("-valid_from").first())
        if entry is None:
            return None
        return PriceQuote(single_match_price=entry.single_match_price, season_ticket_price=entry.season_ticket_price)

    def sectors(self) -> list[SectorInfo]:
        return [SectorInfo(id=s.id, name=s.name, capacity=s.capacity, is_fan_sector=s.is_fan_sector)
                for s in Sector.objects.order_by("name")]

    def rows(self, sector_id: int) -> list[int]:
        return list(Seat.objects.filter(sector_id=sector_id).order_by("row")
                    .values_list("row", flat=True).distinct())

    def seats_in_row(self, sector_id: int, row: int) -> list[SeatInfo]:
        return [self._seat_info(s) for s in
                Seat.objects.select_related("sector").filter(sector_id=sector_id, row=row).order_by("number")]

    @staticmethod
    def _seat_info(seat: Seat) -> SeatInfo:
        return SeatInfo(id=seat.id, sector_id=seat.sector_id, sector_name=seat.sector.name,
                        is_fan_sector=seat.sector.is_fan_sector, row=seat.row, number=seat.number)

    def lock_seats(self, seat_ids: list[int]) -> list[SeatInfo]:
        # ADR 0003: row locks in ascending primary-key order, so that concurrent requests cannot deadlock
        # no select_related here: on MariaDB a join would also lock the sector rows and serialise all sales of a sector
        locked = list(Seat.objects.select_for_update().filter(pk__in=seat_ids).order_by("pk")
                      .values_list("pk", "sector_id", "row", "number"))
        sectors = {s.id: s for s in Sector.objects.filter(pk__in={sector_id for _, sector_id, _, _ in locked})}
        return [SeatInfo(id=pk, sector_id=sector_id, sector_name=sectors[sector_id].name,
                         is_fan_sector=sectors[sector_id].is_fan_sector, row=row, number=number)
                for pk, sector_id, row, number in locked]

    def capacity(self, match_id: int) -> int:
        match = Match.objects.get(pk=match_id)
        return Sector.objects.filter(stadium=match.stadium).aggregate(total=Sum("capacity"))["total"] or 0

    def utilization(self, start: date, end: date, competition_type: Optional[CompetitionType] = None) -> dict:
        """Totals over all CONDUCTED matches whose kickoff date lies in [start, end] (PDF S.4)."""
        matches = Match.objects.filter(status=MatchStatus.CONDUCTED, kickoff__date__gte=start, kickoff__date__lte=end)
        if competition_type is not None:
            matches = matches.filter(competition__type=competition_type)
        sold = used = capacity = 0
        for match in matches:
            sold += match.tickets_sold or 0
            used += match.tickets_used or 0
            capacity += self.capacity(match.id)
        return {"matches": matches.count(), "tickets_sold": sold, "tickets_used": used,
                "occupancy_percent": round(used * 100 / capacity, 2) if capacity else 0.0}

    def match_statistics(self, match_id: int) -> MatchStatistics:
        """Snapshot values for a CONDUCTED match, live values for every other status."""
        match = Match.objects.get(pk=match_id)
        if match.status == MatchStatus.CONDUCTED and match.tickets_sold is not None:
            return MatchStatistics(tickets_sold=match.tickets_sold, tickets_used=match.tickets_used,
                                   occupancy_percent=match.occupancy_percent)
        return self._compute(match)

    def _compute(self, match: Match) -> MatchStatistics:
        if self.statistics is None:
            raise RuntimeError("VenueService needs a MatchStatisticsSource to compute live statistics")
        sold, used = self.statistics.counts(match.id)
        capacity = self.capacity(match.id)
        occupancy = round(used * 100 / capacity, 2) if capacity else 0.0
        return MatchStatistics(tickets_sold=sold, tickets_used=used, occupancy_percent=occupancy)

    # ------------------------------------------------------------ writes

    def set_match_status(self, match_id: int, status: MatchStatus) -> None:
        with transaction.atomic():
            match = Match.objects.select_for_update().get(pk=match_id)
            if status == MatchStatus.ACTIVE:
                # lock all match rows in pk order: two activations at the same time must not both see "no other ACTIVE"
                list(Match.objects.select_for_update().order_by("pk").values_list("pk", flat=True))
            if status not in ALLOWED_TRANSITIONS.get(match.status, set()):
                raise MatchStatusError(f"transition {match.status} -> {status} is not allowed")
            if status == MatchStatus.ACTIVE and Match.objects.filter(status=MatchStatus.ACTIVE).exclude(
                    pk=match.pk).exists():
                raise MatchStatusError("another match is already ACTIVE, only one may be")
            if status == MatchStatus.CONDUCTED:
                stats = self._compute(match)
                match.status = status
                match.save(update_fields=["status"])
                self.record_statistics(match.id, stats)
                return
            match.status = status
            match.save(update_fields=["status"])

    def record_statistics(self, match_id: int, stats: MatchStatistics) -> None:
        with transaction.atomic():
            match = Match.objects.select_for_update().get(pk=match_id)
            match.tickets_sold = stats.tickets_sold
            match.tickets_used = stats.tickets_used
            match.occupancy_percent = stats.occupancy_percent
            match.save(update_fields=["tickets_sold", "tickets_used", "occupancy_percent"])
            Competition.objects.filter(pk=match.competition_id).update(
                tickets_sold=F("tickets_sold") + stats.tickets_sold,
                tickets_used=F("tickets_used") + stats.tickets_used)

    # ------------------------------------------------------------ match master data (box office)

    def save_match(self, match_id: Optional[int], competition_id: int, home_team_id: int, away_team_id: int,
                   stadium_id: int, kickoff: datetime, has_tickets: bool = False) -> Match:
        """Creates a PLANNED match or edits one. Editing is only allowed while the match is PLANNED.

        has_tickets: the ticketing side reports sold or held tickets; then teams, stadium, competition and kickoff are fixed.
        """
        now = timezone.now()
        if home_team_id == away_team_id:
            raise MatchEditError("home and away team must be different")
        if kickoff <= now:
            raise MatchEditError("the kickoff must lie in the future")
        with transaction.atomic():
            if match_id is None:
                match = Match(status=MatchStatus.PLANNED)
            else:
                match = Match.objects.select_for_update().get(pk=match_id)
                if match.status != MatchStatus.PLANNED:
                    raise MatchEditError(f"a match with status {match.status} cannot be edited")
                changed = (match.competition_id, match.home_team_id, match.away_team_id, match.stadium_id,
                           match.kickoff) != (competition_id, home_team_id, away_team_id, stadium_id, kickoff)
                if changed and has_tickets:
                    raise MatchEditError("tickets are sold or held for this match, its teams, stadium and kickoff are fixed")
            # the same stadium cannot host two matches at the same time
            if Match.objects.filter(stadium_id=stadium_id, kickoff=kickoff).exclude(
                    status=MatchStatus.CANCELLED).exclude(pk=match.pk).exists():
                raise MatchEditError("the stadium is already booked at this kickoff")
            # a team cannot play two matches within the break window
            teams = [home_team_id, away_team_id]
            clash = (Match.objects.filter(kickoff__gt=kickoff - TEAM_BREAK, kickoff__lt=kickoff + TEAM_BREAK)
                     .exclude(status=MatchStatus.CANCELLED).exclude(pk=match.pk)
                     .filter(Q(home_team_id__in=teams) | Q(away_team_id__in=teams)).exists())
            if clash:
                raise MatchEditError("one of the teams plays another match within two hours of this kickoff")
            match.competition_id = competition_id
            match.home_team_id = home_team_id
            match.away_team_id = away_team_id
            match.stadium_id = stadium_id
            match.kickoff = kickoff
            match.save()
            return match


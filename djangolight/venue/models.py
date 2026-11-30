from django.db import models

from core.domain import CompetitionType, MatchStatus


class Stadium(models.Model):
    name = models.CharField(max_length=200, unique=True)
    street = models.CharField(max_length=200)
    postal_code = models.CharField(max_length=10)
    city = models.CharField(max_length=100)

    def __str__(self) -> str:
        return self.name


class Sector(models.Model):
    """One of the areas A-H of the stadium. The capacity is the number of seats, the seats are created by the seed."""
    stadium = models.ForeignKey(Stadium, on_delete=models.PROTECT, related_name="sectors")
    name = models.CharField(max_length=1)
    capacity = models.PositiveIntegerField()
    is_fan_sector = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["stadium", "name"], name="unique_sector_name_per_stadium")]
        ordering = ["name"]

    def __str__(self) -> str:
        return f"Sector {self.name}"


class Seat(models.Model):
    sector = models.ForeignKey(Sector, on_delete=models.PROTECT, related_name="seats")
    row = models.PositiveIntegerField()
    number = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sector", "row", "number"], name="unique_seat_in_sector")]
        ordering = ["sector_id", "row", "number"]

    def __str__(self) -> str:
        return f"{self.sector.name}-{self.row}-{self.number}"


class Team(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self) -> str:
        return self.name


class Competition(models.Model):
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=20, choices=CompetitionType.choices)
    season = models.CharField(max_length=9)  # e.g. 2026/27
    # Statistics, written when the competition's matches are CONDUCTED (AGENTS.md, set_match_status)
    tickets_sold = models.PositiveIntegerField(default=0)
    tickets_used = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["name", "season"], name="unique_competition_per_season")]
        ordering = ["season", "name"]

    def __str__(self) -> str:
        return f"{self.name} {self.season}"


class Match(models.Model):
    competition = models.ForeignKey(Competition, on_delete=models.PROTECT, related_name="matches")
    stadium = models.ForeignKey(Stadium, on_delete=models.PROTECT, related_name="matches")
    home_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="home_matches")
    away_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="away_matches")
    kickoff = models.DateTimeField()
    status = models.CharField(max_length=10, choices=MatchStatus.choices, default=MatchStatus.PLANNED)
    # Snapshot values, written when the match is CONDUCTED; live values are computed until then
    tickets_sold = models.PositiveIntegerField(null=True, blank=True)
    tickets_used = models.PositiveIntegerField(null=True, blank=True)
    occupancy_percent = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["kickoff"]
        constraints = [
            models.UniqueConstraint(fields=["competition", "home_team", "away_team", "kickoff"],
                                    name="unique_match_per_fixture"),
        ]

    def __str__(self) -> str:
        return f"{self.home_team} - {self.away_team} ({self.kickoff:%d.%m.%Y})"


class PriceListEntry(models.Model):
    sector = models.ForeignKey(Sector, on_delete=models.PROTECT, related_name="price_list")
    competition_type = models.CharField(max_length=20, choices=CompetitionType.choices)
    single_match_price = models.DecimalField(max_digits=8, decimal_places=2)
    # NULL means: no season tickets in this sector
    season_ticket_price = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    valid_from = models.DateField()
    valid_until = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sector", "competition_type", "valid_from"],
                                    name="unique_price_per_period"),
        ]

    def __str__(self) -> str:
        return f"{self.sector} {self.competition_type} from {self.valid_from}"

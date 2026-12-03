from django import forms
from django.utils import timezone

from venue.models import Competition, Match, Stadium, Team


class MatchForm(forms.Form):
    """Box office form for a match. Validation of the rules happens in VenueService.save_match."""

    competition = forms.ModelChoiceField(queryset=Competition.objects.all())
    home_team = forms.ModelChoiceField(queryset=Team.objects.order_by("name"))
    away_team = forms.ModelChoiceField(queryset=Team.objects.order_by("name"))
    stadium = forms.ModelChoiceField(queryset=Stadium.objects.all())
    kickoff = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        help_text="Local time, Europe/Vienna.",
    )

    @classmethod
    def from_match(cls, match: Match) -> "MatchForm":
        local = timezone.localtime(match.kickoff)
        return cls(initial={
            "competition": match.competition_id, "home_team": match.home_team_id,
            "away_team": match.away_team_id, "stadium": match.stadium_id,
            "kickoff": local.strftime("%Y-%m-%dT%H:%M"),
        })

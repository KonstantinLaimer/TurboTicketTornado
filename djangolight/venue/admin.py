from django.apps import apps
from django.contrib import admin, messages

from core.domain import MatchStatus, MatchStatusError
from .models import Match


def _venue_service():
    # the composition root wires the statistics adapter (ticketing + access) into the venue service
    return apps.get_app_config("swd_django_demo").container.venue_service()


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    """Match status is changed only through the actions below, which call the same service as set_match_status.

    All fields are read-only here, so the transition rules of AGENTS.md cannot be bypassed in the form.
    """

    list_display = ("__str__", "competition", "kickoff", "status", "tickets_sold", "tickets_used",
                    "occupancy_percent")
    list_filter = ("status", "competition")
    actions = ["activate", "conduct", "cancel"]

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def _transition(self, request, queryset, status: MatchStatus, done_text: str) -> None:
        venue = _venue_service()
        done = 0
        for match in queryset:
            try:
                venue.set_match_status(match.pk, status)
                done += 1
            except MatchStatusError as error:
                self.message_user(request, f"{match}: {error}", level=messages.ERROR)
        if done:
            self.message_user(request, f"{done} match(es) {done_text}.", level=messages.SUCCESS)

    @admin.action(description="Set to ACTIVE (open entry at the turnstile)")
    def activate(self, request, queryset):
        self._transition(request, queryset, MatchStatus.ACTIVE, "set to ACTIVE")

    @admin.action(description="Set to CONDUCTED (write final statistics)")
    def conduct(self, request, queryset):
        self._transition(request, queryset, MatchStatus.CONDUCTED, "set to CONDUCTED")

    @admin.action(description="Cancel match (only PLANNED matches)")
    def cancel(self, request, queryset):
        self._transition(request, queryset, MatchStatus.CANCELLED, "cancelled")

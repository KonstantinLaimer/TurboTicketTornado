from django.apps import apps
from django.core.management.base import BaseCommand, CommandError

from core.domain import MatchStatus, MatchStatusError


class Command(BaseCommand):
    help = ("Changes the status of a match. Allowed: PLANNED->ACTIVE, ACTIVE->CONDUCTED, PLANNED->CANCELLED; "
            "only one match may be ACTIVE. CONDUCTED writes the final statistics into the match and competition.")

    def add_arguments(self, parser):
        parser.add_argument("match_id", type=int)
        parser.add_argument("status", choices=[s.value for s in MatchStatus])

    def handle(self, *args, **options):
        venue = apps.get_app_config("swd_django_demo").container.venue_service()
        try:
            venue.set_match_status(options["match_id"], MatchStatus(options["status"]))
        except MatchStatusError as e:
            raise CommandError(str(e))
        except Exception as e:  # Match.DoesNotExist and friends
            raise CommandError(f"match {options['match_id']} cannot be updated: {e}")
        self.stdout.write(self.style.SUCCESS(f"match {options['match_id']} is now {options['status']}"))

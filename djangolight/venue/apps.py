from django.apps import AppConfig


class VenueConfig(AppConfig):
    default_auto_field: str = 'django.db.models.BigAutoField'
    name: str = 'venue'

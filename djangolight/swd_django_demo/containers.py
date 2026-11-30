"""
In this file, a Container class is defined that uses dependency_injector to manage the dependencies of the application.
The container is the composition root: it decides which adapter satisfies which interface, and it is the only place
where the apps are combined. Views, commands and services receive their collaborators from here.
"""

from dependency_injector import containers, providers

from access.services import AccessService
from customers.services import CustomerService
from swd_django_demo.statistics import MatchStatisticsAdapter
from ticketing.services import TicketingService
from venue.services import VenueService


# define a container class and declare its dependencies
class Container(containers.DeclarativeContainer):
    # configuration provider
    config = providers.Configuration()

    customer_service = providers.Singleton(CustomerService)

    venue_service = providers.Singleton(VenueService)

    ticketing_service = providers.Singleton(
        TicketingService, venue=venue_service, customers=customer_service,
    )

    access_service = providers.Singleton(
        AccessService, venue=venue_service, tickets=ticketing_service,
    )

    match_statistics = providers.Singleton(
        MatchStatisticsAdapter, ticketing=ticketing_service, access=access_service,
    )

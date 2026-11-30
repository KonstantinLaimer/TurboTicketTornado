from access.services import AccessService
from ticketing.services import TicketingService


class MatchStatisticsAdapter:
    """Satisfies core.interfaces.MatchStatisticsSource by combining ticketing (sold) and access (used).

    It lives in the composition root because it needs two apps; venue only sees the interface.
    """

    def __init__(self, ticketing: TicketingService, access: AccessService):
        self.ticketing = ticketing
        self.access = access

    def counts(self, match_id: int) -> tuple[int, int]:
        return self.ticketing.count_sold_for_match(match_id), self.access.count_used_for_match(match_id)

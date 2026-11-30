# Fachmodell aufgeteilt auf die Apps venue, ticketing und access; die Shop-Apps werden entfernt

Das Fachmodell verteilen wir entlang der Use Cases auf drei neue Django-Apps: `venue` (Stammdaten: Stadium, Sector, Seat, Team, Competition, Match, PriceListEntry, plus Seed-Command), `ticketing` (Ticket, Purchase, Seat Hold, Preis und Ticket Limit für UC-01 und UC-03) und `access` (TicketUsage, Einlass-Service und DRF-Endpoint für UC-02). `customers` bleibt und bekommt `customer_type`, das Feld `credit` entfällt. `core` bleibt die einzige Verbindung zwischen den Apps (Protocols und Datensätze). Die Beispiel-Apps `products` und `orders` werden samt `djangolight/CONTEXT.md` gelöscht. Wir übernehmen ihre Muster, nicht ihren Code, weil ihre Begriffe (Order, Basket, Credit) dem Glossar widersprechen. „Kein Greenfield“ bleibt erfüllt: Stack, Projektstruktur, DI, Settings und Deployment werden übernommen.

## Considered Options

- **Shop-Apps als Referenz behalten:** tote Migrationen und Tests, die gepflegt werden müssten, und ein Vokabelkonflikt mit dem Glossar.
- **Eine einzige App `ticketing`:** weniger Schnittstellen, aber die lose Kopplung über Protocols, das zentrale Muster des Starterprojekts, ginge verloren.

## Consequences

- Abhängigkeitsrichtung: `access → ticketing → venue`, `ticketing → customers`, jeweils nur über `core.interfaces` und `core.domain`. Fremdschlüssel zwischen Apps sind erlaubt (wie `"products.Product"` im Starterprojekt), Model-Imports zwischen Apps nicht.
- `containers/initial_data.sql`, `pyproject.toml` (Paketliste), `INSTALLED_APPS`, der Context-Processor `orders.context_processors.basket` und `README.md` müssen nachgezogen werden.

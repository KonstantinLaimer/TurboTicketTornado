# Handoff: Implementierung Turbo Ticketing Tornado

Diese Datei ist der Startpunkt für den Agenten, der die Implementierung übernimmt. Die Design-Phase ist abgeschlossen: Alle Architektur- und Fachentscheidungen sind getroffen und dokumentiert. **Nicht neu diskutieren, sondern umsetzen.** Wenn etwas unklar ist oder einer Entscheidung widerspricht, frag den User, statt still davon abzuweichen.

## 1. Zuerst lesen (in dieser Reihenfolge)

1. [`../AGENTS.md`](../AGENTS.md): **alle verbindlichen Regeln**. Das ist die wichtigste Datei.
2. [`GLOSSARY.md`](GLOSSARY.md): Fachbegriffe. Klassen, Felder, Templates und Meldungen verwenden genau diese Begriffe (Purchase statt Order, Seat Hold statt Basket usw.).
3. [`adr/`](adr/) 0001–0008: das *Warum* hinter den Regeln.
4. [`projektspezifikation_uml_abgleich.md`](projektspezifikation_uml_abgleich.md) und [`../class-diagram.md`](../class-diagram.md): Anforderungen und UML. **Bei einem Widerspruch gelten die ADRs.**
5. `../djangolight/README.md` und `../djangolight/PROJECT_OVERVIEW.md`: wie das Starterprojekt gebaut ist (Schichten, DI, Tests).
6. Skills unter `../.opencode/skills/`, vor allem `django-expert`, `implement` und `code-reviewer`.

## 2. Ausgangslage

- Code liegt in `djangolight/` (Python 3.14, uv, just, Django 6.1, DRF, dependency-injector; SQLite in der Entwicklung, MariaDB per Docker).
- Fachlich ist das noch der Demo-Webshop (`products`, `orders`). Vom Ticketing existiert **kein Code**.
- Stand der Git-Arbeitskopie: Die Docs (`AGENTS.md`, `docs/GLOSSARY.md`, `docs/adr/`, diese Datei) sind noch nicht committet.
- Alle Befehle werden in `djangolight/` ausgeführt: `uv sync`, `just migrate`, `just test`, `just runserver`, `just test-mariadb`.

## 3. Umsetzungsplan

Die Schritte nacheinander abarbeiten. Nach jedem Schritt muss `just test` grün sein. Kleine, in sich geschlossene Commits, aber nur committen, wenn der User das will.

### Schritt 1: Starterprojekt umbauen (ADR 0006)
- Neue Apps anlegen: `venue`, `ticketing`, `access` (`uv run python manage.py startapp …`).
- `products`, `orders` und `djangolight/CONTEXT.md` entfernen. Bekannte Fundstellen, die mit umgestellt werden müssen:
  - `swd_django_demo/settings.py`: `INSTALLED_APPS`, Context-Processor `orders.context_processors.basket`, Logger `orders`
  - `swd_django_demo/urls.py`: Routen `products/` und `orders/`
  - `swd_django_demo/containers.py`, `swd_django_demo/apps.py` (`wire(modules=[…])`)
  - `core/interfaces.py` und `core/domain.py` (Shop-Protocols und -Datensätze ersetzen), `core/index_view.py`, `core/urls.py`, `core/tests.py` (Redirect auf `products:index`)
  - `pyproject.toml` (`[tool.setuptools.packages.find] include`), `justfile` (Rezept `seed`), `README.md`
- `customers.Customer`: `credit` entfernen und `customer_type` hinzufügen (TextChoices REGULAR / REDUCED_PRICE / FAN_CLUB_MEMBER, Default REGULAR). Das Starterprojekt verlangt nullable Felder oder Felder mit Default, damit `createsuperuser` funktioniert. `CustomerService` und seine Tests entsprechend anpassen (`redeem_credit` entfällt).
- Migrationen: Die Projektdatenbank ist ohnehin leer, deshalb dürfen die Migrationen von `customers` auf ein frisches `0001_initial` zurückgesetzt werden. Danach `db.sqlite3` löschen und `just migrate` ausführen.
- `uv add segno` (QR-Codes, AGENTS.md → Ticket Number).
- **Fertig, wenn:** das Projekt startet, `just test` grün ist und kein Verweis auf products, orders, basket oder credit mehr existiert.

### Schritt 2: `venue`, Stammdaten
- Models: `Stadium`, `Sector` (`name` A–H, `capacity`, `is_fan_sector`), `Seat` (`sector`, `row`, `number`, unique je Sector/Reihe/Nummer), `Team`, `Competition` (`name`, `type`, `season`, Statistikfelder), `Match` (`competition`, `stadium`, `home_team`/`away_team`, `kickoff`, `status`, Statistikfelder), `PriceListEntry` (`sector`, `competition_type`, `single_match_price`, `season_ticket_price` nullable, `valid_from`, `valid_until` nullable). Geldbeträge sind `DecimalField`.
- Management-Command `seed_stadium` (mehrfach ausführbar, ohne Duplikate):
  - A und B je 8.000 Plätze, C 4.000 (Fan Sector), D 4.000, E–H je 2.000, zusammen 32.000. Für die vielen Seats `bulk_create` verwenden.
  - Dazu Teams, mindestens 2 Competitions mit je mehreren Matches, Preislisten, Testaccounts für jeden Customer Type und einen Box Office Clerk (`is_staff`).
- Management-Command `set_match_status`: Übergänge und Statistik siehe AGENTS.md → Stammdaten.
- Management-Command zum Setzen von Account Status bzw. `is_staff`.
- Protocol in `core/interfaces.py` (z. B. `SeatInventory`/`Venue`) plus Datensätze in `core/domain.py`; der Adapter liegt in `venue/services.py`.
- **Fertig, wenn:** `seed_stadium` genau 32.000 Seats erzeugt und die Übergänge von `set_match_status` getestet sind.

### Schritt 3: `ticketing`, Modell und Service (UC-01 und UC-03, ohne UI)
- `Ticket` als eine Tabelle (ADR 0007), Felder:
  - `kind`, `seat` → `"venue.Seat"`, `match` → `"venue.Match"` (nullable), `competition` → `"venue.Competition"` (nullable)
  - `customer` → `AUTH_USER_MODEL` (nullable), `purchase` (nullable), `status`, `customer_type`, `price`
  - `reserved_until` (nullable), `ticket_number` (unique, nullable bis SOLD)
- `CheckConstraint`: Bei `kind` gleich SINGLE_MATCH ist nur `match` gesetzt, bei SEASON nur `competition`.
- Proxy-Models `SingleMatchTicket` und `SeasonTicket`.
- `Purchase` (`purchased_at`, `channel`, `payment_method`, `total`).
- `TicketQuerySet.active()` als **einzige** Stelle für die Bedingung „aktiv“ (ADR 0002).
- Ein `TicketingService` mit mindestens diesen Operationen:
  - `hold_seats(...)`: Seat Hold, ADR 0003 mit der Sperrreihenfolge Customer → Seats nach `pk`, dann Verfügbarkeit, Ticket Limit, Fan Sector und Preis prüfen.
  - `checkout(...)`: Purchase anlegen, Tickets auf SOLD setzen, Ticket Number vergeben, Kanal- und Zahlungsregeln prüfen. Abgelaufene Holds ablehnen.
  - `cancel_hold(...)` und `cancel_ticket(...)` (nur Personal, nur solange das Match nicht ACTIVE ist).
  - Abfragen für die Platzwahl: freie Seats je Match bzw. Competition, Sector und Reihe.
- Fachliche Fehler als eigene Exception-Hierarchie in `core/domain.py` (Muster wie `OrderError`), z. B. `SeatUnavailable`, `TicketLimitExceeded`, `FanSectorRestricted`, `HoldExpired`, `ChannelNotAllowed`, `SeasonTicketSaleClosed`.
- Verdrahtung im DI-Container.
- **Fertig, wenn:** Service-Tests alle Regeln aus AGENTS.md → Fachregeln abdecken, mindestens einmal positiv und einmal negativ. Besonders wichtig sind die beiden Verfügbarkeitsregeln für Single-Match gegen Season Ticket in beide Richtungen und die Behandlung eines Expired Hold.

### Schritt 4: `ticketing`, Oberflächen
- Eigene Login-Seite (`LoginView`), `LOGIN_URL` anpassen, Registrierung legt immer REGULAR an.
- WEB-Flow: Match bzw. Competition → Sector → Reihe → freie Seats (1–4) → Seat Hold mit sichtbarem Countdown → Checkout (CARD) → Ticket-Ansicht mit Ticket Number und QR-SVG.
- Einstiege `/app/…` und `/kiosk/…` nutzen dieselben Views; der Kanal hängt an der URL (AGENTS.md → Kanal-Matrix).
- Box-Office-Seite (nur `is_staff`): anonymer Verkauf oder Suche nach einem Customer, CASH oder CARD, Storno verkaufter Tickets.
- „Meine Tickets“ für Customer.
- **Fertig, wenn:** View-Tests mit dem Django-Test-Client die Kanal-Matrix prüfen (z. B. CASH über WEB wird abgelehnt, ein anonymer Kauf ist nur am Box Office möglich).

### Schritt 5: `access`, Einlass (UC-02, ADR 0008)
- `TicketUsage(ticket, match, scanned_at)` mit `UniqueConstraint(ticket, match)`.
- Protocol `TicketLookup` (ticketing → access) in `core/interfaces.py`.
- `AccessService.check_entry(ticket_number) -> EntryResult(GRANTED|DENIED, reason)`. Prüfreihenfolge: genau ein ACTIVE Match → Ticket existiert und ist SOLD → gilt für dieses Match (Single-Match: gleiches Match; Season: gleiche Competition) → Usage schreiben (`IntegrityError` ergibt DENIED „bereits verwendet“). Jede andere Exception ergibt DENIED.
- DRF-Endpoint `POST /api/access/check` sowie die HTML-Seite, die das Drehkreuz simuliert und per `fetch` aufruft. Fehler und Timeout zeigen dort DENIED an.
- **Fertig, wenn:** Tests jeden DENIED-Grund abdecken, eine Dauerkarte an zwei verschiedenen Matches funktioniert und ein zweiter Scan im selben Match abgelehnt wird.

### Schritt 6: Concurrency-Nachweis und Abschluss
- Concurrency-Tests nach dem Vorbild von `customers/test_concurrency.py` (`TransactionTestCase` mit Threads):
  - N Threads reservieren denselben Seat; genau einer gewinnt.
  - Ein Single-Match-Hold und ein Season-Hold laufen gleichzeitig auf denselben Seat; genau einer gewinnt.
  - Derselbe Customer kauft parallel über das Ticket Limit hinaus.
  - Parallele Scans desselben Tickets ergeben genau einmal GRANTED.
- Ausführen mit `just test-mariadb`. Unter SQLite nur abgeschwächt prüfbar.
- `containers/initial_data.sql` neu erzeugen (Anleitung steht im Dateikopf; statt `seed_catalog` jetzt `seed_stadium`).
- README aktualisieren, außerdem die offenen Doku-Nacharbeiten aus AGENTS.md (Klassendiagramm, Activity Diagram, Abschnitt 4 der Spezifikation), aber nur nach Rücksprache mit dem User, weil das UML-Abgaben des Teams sind.

## 4. Stolperfallen

- **Zentrale Bedingung für aktive Tickets:** Die Bedingung „aktiv“ nie inline in Views oder anderen Services nachbauen, immer `Ticket.objects.active()` verwenden.
- **`now()`:** Immer `django.utils.timezone.now()` verwenden (`USE_TZ=True`, `TIME_ZONE="Europe/Vienna"`). In Tests die Zeit über einen injizierten Clock-Parameter oder per `mock.patch` steuern, statt 10 Minuten zu warten.
- **Bedingte Constraints:** Keine `UniqueConstraint(condition=…)` und kein `Index(condition=…)` verwenden, weil MariaDB sie ignoriert.
- **Sperren:** `select_for_update()` funktioniert nur innerhalb von `transaction.atomic()`. Die Sperrreihenfolge strikt einhalten, sonst drohen Deadlocks.
- **Datenvolumen:** 32.000 Seats nie komplett laden. Seat-Abfragen immer nach Sector und Reihe filtern und die Belegung per `Exists()`-Subquery auf `Ticket.objects.active()` prüfen, nicht in Python-Schleifen.
- **Geld:** Beträge immer als `Decimal`, nie als `float`; Rundung mit `quantize(Decimal("0.01"), ROUND_HALF_UP)`.
- **App-Grenzen:** Kein `from venue.models import …` in `ticketing` bzw. `access` außerhalb von Fremdschlüssel-Strings. Was über App-Grenzen geht, läuft über Protocols und Datensätze in `core`.
- **Starterprojekt-Stil:** Kommentare und Docstrings dort sind auf Englisch. Code-Bezeichner sind englisch und entsprechen dem Glossar.

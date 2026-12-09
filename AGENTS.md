# AGENTS.md – Turbo Ticketing Tornado

Verbindliche Regeln für alle, die (mit oder ohne KI) Code in diesem Repository schreiben.

## Quellen der Wahrheit

- Fachbegriffe: [docs/GLOSSARY.md](docs/GLOSSARY.md). Code, Templates und Doku verwenden diese Begriffe.
- Architekturentscheidungen: [docs/adr/](docs/adr/) (0001–0008)
- Anforderungen: [docs/projektspezifikation_uml_abgleich.md](docs/projektspezifikation_uml_abgleich.md), Klassendiagramm: [class-diagram.md](class-diagram.md)
- Skills: `.opencode/skills/`
- Einstieg für die Implementierung: [docs/HANDOFF.md](docs/HANDOFF.md) (Umsetzungsplan in 6 Schritten)
- Bei einem Widerspruch zwischen Spezifikation bzw. UML und den ADRs gelten die ADRs.

## Projekt-Constraints

- Kein Greenfield-Projekt: Wir bauen auf dem Starterprojekt in `djangolight/` auf und behalten dessen Stack und Struktur bei (Protocols in `core/interfaces.py`, Datensätze in `core/domain.py`, Services als Adapter, Manager als Repositories, DI-Container in `swd_django_demo/containers.py`).
- Kein Backoffice-UI: Stammdaten und Account-Status kommen über Migrationen, Fixtures oder Management-Commands ins System. Ausnahme 1: Spiele (Match) legt die Kasse über `/box-office/matches/` an und bearbeitet sie dort, nur für Staff. Angelegt und bearbeitet wird nur im Status PLANNED, und nur über `VenueService.save_match`. Regeln: Heim und Gast verschieden, Anstoß in der Zukunft, kein zweites Spiel im selben Stadion zur selben Zeit, kein Team innerhalb von zwei Stunden vor oder nach einem Spiel, Teams, Stadion, Wettbewerb und Anstoß sind fest, sobald Tickets verkauft oder gehalten sind. Gelöscht wird nie, Abbruch heißt CANCELLED. Ausnahme 2: Match-Status wird im Django-Admin (`/admin/`, Aktionen „ACTIVE“, „CONDUCTED“, „CANCELLED“) gesetzt, und zwar nur über denselben Service und dieselben Übergangsregeln wie `set_match_status`. Die Statusfelder sind im Admin nur lesbar. Ausnahme 3: Den Account Status (`Customer.customer_type`: REGULAR, REDUCED_PRICE, FAN_CLUB_MEMBER) darf ein Admin mit Änderungsrecht im Django-Admin (`/admin/customers/customer/`) im Formular oder per Aktion setzen. `is_staff` bleibt dort nur lesbar.
- Drehkreuz und Kasse werden nur als einfache HTML-Seiten simuliert, die dieselben Server-Flows aufrufen wie alle anderen Clients.
- Keine echte Zahlungsanbindung, keine Rückerstattung, kein grafischer Stadionplan, keine Bestplatz-Suche, keine Teil-Saison-Dauerkarten.

## Architektur

- **App-Schnitt (ADR 0006):** `venue` (Stammdaten), `ticketing` (UC-01, UC-03), `access` (UC-02), `customers` (Login-Modell mit `customer_type`), `core` (Protocols und Datensätze). Abhängigkeiten nur `access → ticketing → venue` und `ticketing → customers`, über `core.interfaces`. Keine Model-Imports zwischen Apps; Fremdschlüssel als String-Referenz (`"venue.Seat"`) sind erlaubt. `products`, `orders` und `djangolight/CONTEXT.md` werden entfernt.
- **Client-Schnittstellen (ADR 0005):** Verkaufsseiten sind Django-Template-Views, das Drehkreuz nutzt einen DRF-Endpoint (`POST /api/access/check`). Views und API-Views enthalten keine Geschäftslogik; sie rufen Services auf, die per DI injiziert werden.
- **Ticket-Modell (ADR 0007):** eine Tabelle `ticketing.Ticket` mit `kind` (SINGLE_MATCH/SEASON), nullable `match` und `competition` und einem `CheckConstraint` „genau eines passend zu `kind`“. `SingleMatchTicket` und `SeasonTicket` sind Proxy-Models.

## Fachregeln

- **Customer Type (ADR 0001):** `Customer.customer_type` (Account Status, maßgeblich für Sektor C) und `Ticket.customer_type` (Price Category, beim Kauf festgehalten). Sektor C nur, wenn der Käufer-Account FAN_CLUB_MEMBER ist. REDUCED_PRICE darf pro Ticket gewählt werden.
- **Ticket Limit:** höchstens 4 aktive Single-Match Tickets pro Customer und Match, höchstens 4 aktive Season Tickets pro Customer und Competition, getrennt gezählt. Anonym: höchstens 4 pro Purchase.
- **Seat Hold (ADR 0002):** Beim Auswählen der Plätze entstehen Tickets mit `status=RESERVED`, `reserved_until = now + 10 Min.` und `purchase=None`. Aktiv heißt `status=SOLD` oder (`status=RESERVED` und `reserved_until > now()`). Diese Bedingung steht einmal zentral im Ticket-Manager/QuerySet und wird nirgends dupliziert. Es gibt keinen Hintergrundjob; ein Expired Hold wird auf CANCELLED gesetzt, wenn derselbe Seat neu reserviert wird.
- **Verfügbarkeit:** Ein Seat ist für ein Match frei, wenn es kein aktives Single-Match Ticket für dieses Match und kein aktives Season Ticket für dessen Competition gibt. Für ein Season Ticket ist ein Seat frei, wenn es kein aktives Season Ticket für die Competition und kein aktives Single-Match Ticket für irgendein Match dieser Competition gibt.
- **Season Ticket:** nur mit Customer-Account, nur bis zum Anpfiff des ersten Matches der Competition, gilt für alle Matches der Competition. CANCELLED-Matches ändern nichts.
- **Preis:** PriceListEntry für Sector und CompetitionType, gültig am Kaufdatum. `season_ticket_price = NULL` heißt: keine Dauerkarte in diesem Sektor. REDUCED_PRICE = 50 %, `ROUND_HALF_UP` auf Cent. Der Preis wird beim Anlegen des Holds berechnet und am Ticket gespeichert. Geld immer als `Decimal`.
- **Zahlung:** simuliert, gelingt immer. Der Purchase speichert `payment_method` und `channel`.
- **Storno:** Customer stornieren nur eigene Seat Holds. Box Office Clerks dürfen zusätzlich SOLD-Tickets stornieren, solange das Match nicht ACTIVE ist. Das Ergebnis ist CANCELLED, der Seat wird frei, eine Erstattung gibt es nicht.
- **Ticket Number:** wird erst beim Verkauf (SOLD) vergeben, 12 zufällige Base32-Zeichen aus `secrets`, angezeigt als `TTT-XXXX-XXXX-XXXX`, unique. Der QR-Code wird mit `segno` als SVG erzeugt und enthält nur die Nummer.

## Kanäle und Authentifizierung

- **Sales Channel (ADR 0004):** Der Server leitet den Kanal aus Endpoint und `request.user` ab und liest ihn nie aus Formular oder Payload.
- **Kanal-Matrix:** WEB, APP und KIOSK verlangen ein Customer-Login und erlauben nur CARD. BOX_OFFICE verlangt ein Login mit `is_staff` und erlaubt CASH und CARD. `Ticket.customer = None` nur bei BOX_OFFICE, Single-Match Ticket und Sektor ≠ C. APP und KIOSK haben keine eigene Oberfläche, sondern nutzen dieselben Views und Services wie WEB über einen eigenen URL-Einstieg (`/app/…`, `/kiosk/…`), der den Kanal festlegt.
- **Login:** eigene Login-Seite (Djangos `LoginView`) statt `/admin/login/`. Die Registrierung legt immer REGULAR an. REDUCED_PRICE und FAN_CLUB_MEMBER werden per Management-Command, Seed oder Django-Admin (Ausnahme 3) gesetzt, `is_staff` nur per Management-Command bzw. Seed.
- **Platzwahl:** Match bzw. Competition → Sector → Reihe → Raster der freien Seats. 1 bis 4 Seats ergeben einen Seat Hold.

## Concurrency (0 % Doppelbuchungen)

- **Doppelbuchungsschutz (ADR 0003):** Jeder Schreibpfad, der einen Seat Hold anlegt oder ein Ticket verkauft, läuft über den Ticketing-Service und führt in einer `transaction.atomic()` aus: (1) `select_for_update()` auf die Customer-Zeile, falls vorhanden, (2) `select_for_update()` auf die Seat-Zeilen, sortiert nach `pk`, (3) Prüfung von Verfügbarkeit und Limit, (4) Schreiben. Keine Ticket-Schreibzugriffe außerhalb dieses Service. Keine bedingten `UniqueConstraint`s, weil MariaDB sie nicht unterstützt.
- **Einlass (ADR 0008):** Das Drehkreuz sendet nur die Ticket Number. Der Server ermittelt das einzige ACTIVE Match (keines oder mehrere → DENIED). GRANTED schreibt `TicketUsage(ticket, match, scanned_at)` mit unbedingtem `UniqueConstraint(ticket, match)`. Ein `IntegrityError` ergibt DENIED „bereits verwendet“. DENIED-Scans werden nur geloggt. Fail-Closed: Jede unerwartete Exception, auf dem Server oder im Simulator-Client, ergibt DENIED. Index auf `ticket_number`, Ziel unter 1 Sekunde.
- Concurrency-Tests müssen gegen MariaDB laufen (`just test-mariadb`), weil SQLite keine Zeilensperren kennt. Pflichttest: N parallele Threads reservieren denselben Seat, und genau einer gewinnt. Dasselbe gilt für parallele Scans desselben Tickets.

## Stammdaten und Betrieb

- `seed_stadium`: Stadium, Sektoren A–H mit 32.000 Seats, Teams, Competitions, Matches, PriceListEntries, Testaccounts für jeden Customer Type sowie ein Box Office Clerk. Mehrfach ausführbar, ohne Duplikate anzulegen.
- Match-Status im Django-Admin (`/admin/venue/match/`): gleiche Regeln wie das Command, nur über Aktionen.
- `set_match_status <match> <status>`: erlaubt nur PLANNED→ACTIVE, ACTIVE→CONDUCTED und PLANNED→CANCELLED, und höchstens ein Match darf ACTIVE sein. Bei CONDUCTED werden `tickets_sold` (nur SOLD), `tickets_used` und `occupancy_percent` als Momentaufnahme ins Match geschrieben und zur Competition addiert. Vorher werden die Werte live berechnet.
- Ein Command zum Setzen von Account Status bzw. `is_staff` eines Customer.

## Offene Doku-Nacharbeiten (vor bzw. parallel zur Implementierung)

- `class-diagram.md`: `Ticket.ticketNumber`, `Ticket.reservedUntil`, `Ticket.kind`, `Customer.customerType` (Account Status) ergänzen, Eindeutigkeit von `TicketUsage` (Ticket, Match) vermerken, Hinweis „Customer has no type“ korrigieren (ADR 0001).
- Activity Diagram UC-01: Zweig `[channel = BOX_OFFICE] → anonymer Checkout` statt zwingendem `Log in` (ADR 0004).
- Abschnitt 4 der Spezifikation als gelöst markieren, mit Verweis auf die ADRs.

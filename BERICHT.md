# Prüfbericht Turbo Ticketing Tornado (Stand 03.12.2026)

Geprüft wurden die Aufgabenstellung (`SWD-Projekt-Ticketing.pdf`, `SWD-Project-Template.docx`), die Laborblätter LB-01 bis LB-08, die Doku (`docs/`, `AGENTS.md`, `README.md`, Diagramme) und der Code in `djangolight/`. Im Repo wurde dabei nichts geändert.

**Ausgeführte Befehle**
- `manage.py check`: keine Probleme.
- `makemigrations --check`: Models und Migrationen stimmen überein.
- `manage.py test`: **91 Tests, 1 Error, 1 Skipped**.
- `ticketing.test_views`: 12 von 12 Tests grün.
- `migrate` und `seed_stadium` gegen eine Temp-DB: 32.000 Seats in rund 9,5 s, ein zweiter Lauf erzeugt keine Duplikate.
- MariaDB-Tests liefen nicht, weil Docker Desktop nicht lief.

Pfade unten sind relativ zu `djangolight/`, außer bei Doku-Dateien.

---

## 1. Warum „die Datenbank nicht funktioniert“ (zuerst beheben)

| # | Problem | Beleg | Lösung |
|---|---|---|---|
| D1 | **Es gibt keine `.env`, daher fehlt `TEST_ACCOUNT_PASSWORD`.** `seed_stadium` bricht am Ende ab, und wegen `@transaction.atomic` wird **das ganze Stadion zurückgerollt (0 Seats)**. Docker Compose startet nicht, ein Test schlägt fehl. | `CommandError: set TEST_ACCOUNT_PASSWORD in the .env file first`; `compose.yaml:41` | `cp .env.example .env` und Passwort setzen. Im Seed das Passwort **vor** dem Anlegen der Seats prüfen. Den Seed-Test per `mock.patch.dict(os.environ)` unabhängig von `.env` machen. |
| D2 | **Die lokale `db.sqlite3` ist leer (0 Byte), keine Migration wurde angewendet.** Der Server meldet deshalb „no such table“. | `showmigrations`: alles `[ ]` | `just migrate`, danach `just seed`. Zusätzlich ein Rezept `just setup` anlegen. |
| D3 | **ACTIVE → CONDUCTED stürzt immer ab.** Der DI-Container baut `VenueService` ohne `statistics`. Der Admin zeigt dann HTTP 500, das Command einen CommandError. Snapshot und Statistik (PDF §3.2) funktionieren damit nie. Die Tests merken es nicht, weil sie `FixedStatistics()` direkt injizieren. | `swd_django_demo/containers.py:23`, `venue/services.py:113` | Die Statistikquelle nachträglich injizieren, z. B. in `ready()`: `container.venue_service().statistics = container.match_statistics()`. Damit ist der Zyklus venue↔ticketing aufgelöst. Dazu einen Test mit dem **echten Container** für ACTIVE→CONDUCTED schreiben. |
| D4 | **Die Seed-Termine sind fest codiert.** Das erste Bundesliga-Match ist am 05.12.2026. Danach sind Dauerkarten gesperrt und Matches verschwinden aus der Liste, ab März 2027 ist nichts mehr verkaufbar. | `seed_stadium.py:77-79` | Termine relativ zu `timezone.now()` erzeugen. Wichtig vor dem Screencast. |
| D5 | **MariaDB hat kein Volume.** Bei `just compose` (down/up) gehen Verkäufe verloren. | `containers/compose.yaml:4-24` | Benanntes Volume `db-data:/var/lib/mysql` anlegen. |
| D6 | **Locking sperrt zu viel.** `select_for_update().select_related("sector")` sperrt auf MariaDB auch die Sector-Zeile. Alle Käufe im selben Sektor laufen dadurch nacheinander. Abweichung von ADR 0003, auf MariaDB nicht gemessen. | `venue/services.py:95` | Seats ohne `select_related` sperren und die Sektordaten separat laden. |
| D7 | **„Nur ein ACTIVE-Match“ hat eine Race Condition.** Die Prüfung ist ein SELECT ohne Lock. Zwei parallele Aktivierungen ergeben zwei ACTIVE-Matches, danach liefert jeder Scan DENIED. | `venue/services.py:126-128` | Die ACTIVE-Matches ebenfalls mit `select_for_update()` sperren. |
| D8 | **Der Concurrency-Pflichtnachweis fehlt.** Auf SQLite wird der Limit-Test übersprungen, die Race-Tests sind dort schwach. | `ticketing/test_concurrency.py` | Docker starten, `just test-mariadb` ausführen und das Ergebnis dokumentieren. |
| D9 | **Kleinigkeiten in der Konfiguration.** Port 3306 ist öffentlich, die App nutzt `root`/`root-password` und `admin`/`admin`. Isolation Level und Charset sind nicht explizit gesetzt; die Django-Defaults (READ COMMITTED, utf8mb4) sind aber korrekt. | `compose.yaml:11,23,37-38`, `settings_prod.py:35-41` | Port nicht veröffentlichen, einen eigenen DB-User anlegen, die `OPTIONS` explizit setzen. |

**In Ordnung:**
- Constraints: CheckConstraint für `kind`, unbedingter `UniqueConstraint(ticket, match)`, `ticket_number` unique.
- FKs mit `PROTECT`, Geld als `Decimal`.
- Zentrales `active()`.
- Lock-Reihenfolge Customer → Seats nach pk.
- Savepoint beim Scan-`IntegrityError`.
- Seed mit `bulk_create` und idempotent.
- Healthchecks.

---

## 2. Webseite

### Hoch
1. **Es gibt keine Startseite. `/` leitet auf `/admin/` um** (`core/index_view.py:5-7`). Kunden landen nach dem Aufruf, dem Logout und beim Klick aufs Logo im Admin-Login mit „not authorized“. Das ist der größte Grund für den schlechten Eindruck.
   - Lösung: Eine echte Startseite mit nächsten Matches, Dauerkarten, Login/Registrieren und den Kanälen. Mindestens auf `web:match_list` umleiten und `core/tests.py:9` anpassen.
2. **Seat Holds sind für Kunden weder sichtbar noch stornierbar** (`my_tickets.html`, `checkout.html`). Das verletzt PDF S.3 und AGENTS.md (Storno).
   - Lösung: Einen Abschnitt „Reservierte Plätze“ mit Cancel-Button per POST.
3. **Ein zweiter Hold überschreibt `session["holds"]`** (`ticketing/views.py:141`).
   - Folge: Die alten Holds sind unsichtbar, blockieren aber 10 Minuten lang Seats und das Ticket Limit („max 4“, obwohl nur 2 angezeigt werden).
   - Lösung: Die Holds im Checkout aus der DB laden (über `active()`), nicht aus der Session.
4. **Die Kasse kann verkaufte Tickets nicht finden.** Staff-Storno geht nur über `purchases/<id>/` direkt nach dem eigenen Verkauf.
   - Lösung: Suche nach Ticket Number bzw. Purchase für Staff.
5. **Ungültige Parameter erzeugen HTTP 500** (`views.py:88,92,146`, z. B. `?sector=abc`). Mit `DEBUG=True` wird dabei ein Stacktrace angezeigt.
   - Lösung: Validierung über Forms oder `try/except` und eine Antwort mit 400 bzw. einer Meldung.

### Mittel
6. **Die Navigation ist fest auf `web:` verdrahtet** (`core/templates/core/base.html:35-37`). Wer in `/kiosk/`, `/app/` oder `/box-office/` klickt, wechselt unbemerkt in den WEB-Kanal.
   - Lösung: Den vorhandenen Context-Processor `channel_ns` nutzen und den Kanal als Badge anzeigen.
7. **APP und KIOSK sind nirgends verlinkt.** Anonyme Besucher sehen keine Matches und keinen Theme-Schalter (`base.html:34-67`).
8. **Die Platzwahl ist eine Liste mit 80 Tabellenzeilen statt eines Rasters** (`select_seats.html:36-67`).
   - Es fehlen eine Legende, die freien Plätze pro Sektor/Reihe, die Preise und ein Zähler „x von 4“.
   - Der Seat-Status zeigt nur „taken“ statt free/reserved/sold (PDF S.4).
   - Sektor C wird jedem angeboten.
   - Lösung: CSS-Grid aus `btn-check`, Preise aus PriceListEntry, ein JS-Zähler.
9. **Der Checkout-Countdown ist fehlerhaft** (`checkout.html:7,39-48`).
   - Er zeigt „600 s“ statt mm:ss, nach Ablauf erscheint „…again s“, und der Pay-Button bleibt aktiv.
   - Abgelaufene Holds werden weiter angezeigt, weil kein `active()`-Filter greift (`views.py:176`).
10. **Storno ohne Bestätigungsdialog,** danach wird auf die Matchliste statt auf den Purchase umgeleitet (`purchase_detail.html:19-22`, `views.py:228`).
11. **Die Kasse muss den Kunden zweimal eingeben** (bei der Platzwahl und im Checkout), sonst kommt „hold belongs to another buyer“.
12. **Es gibt keine eigenen 404/403/500-Seiten.** Ein unbekanntes Match liefert 403 statt 404 (`views.py:117,123`).
13. **Login und Registrierung sind ungestylt** (`{{ form.as_p }}` ohne `form-control`, Fehler unformatiert).
14. **Die Listen sind nicht gefiltert.**
    - Die Dauerkarten-Liste zeigt auch Competitions nach dem ersten Anpfiff.
    - Die Match-Seite bietet auch bei nicht PLANNED Matches die Platzwahl an.
    - `_ensure_match_on_sale` prüft den Anpfiff nicht, daher ist ein Kauf nach Spielbeginn per POST möglich (`ticketing/services.py:113-118`).
15. **Die Drehkreuz-API ist offen** (`access/views.py:22-23`: `AllowAny`, kein Throttling), und der Simulator ist für alle verlinkt. Jeder kann fremde Ticket Numbers „verbrauchen“.
    - Lösung: Ein Gerätetoken und Throttling, den Link nur für Staff zeigen.

### Niedrig
- **Simulator** (`access/templates/access/simulator.html`): kein `<label>`, kein `required`, die Variable `csrf` ist unbenutzt, das Ergebnis wird nie zurückgesetzt, „GRANTED – “ erscheint ohne Begründung.
- **Enum-Anzeige:** `|title` macht aus `REDUCED_PRICE` „Reduced_Price“. Besser `get_..._display` verwenden.
- **Sprachmix:** Englische UI mit deutschem Datumsformat („Sat 14.03.2026“) und „€ 12.50“. Eine Sprache wählen (`LANGUAGE_CODE`, `lang`).
- **Barrierefreiheit:**
  - Seat-Checkboxen ohne Label.
  - QR-SVG ohne `title`.
  - Countdown ohne `aria-live`.
  - Kein aktiver Menüpunkt.
- **Login-Link:** `?next=` ist nicht URL-kodiert (`base.html:83`).
- **Starter-Reste:**
  - `.product-thumb` in `application.css`.
  - Footer-Link „health“.
  - Veraltete Docstrings in `index_view.py` und `urls.py`.
  - Lokale Ordner `products/` und `orders/` (nur `__pycache__`), löschen.

**Positiv:**
- Der Kanal wird nie aus dem Formular gelesen.
- Zustandsänderungen laufen per POST mit CSRF.
- Schutz gegen IDOR bei Purchase.
- Der QR-Code enthält nur die Nummer.
- Fail-closed im Simulator-Client.
- Seat-Seite mit konstant 9 Queries.

---

## 3. Abweichungen von Aufgabenstellung und Laborblättern

| # | Befund | Schwere |
|---|---|---|
| A1 | **Die Auslastungsstatistik über wählbare Zeiträume fehlt** (Match, Saison, Herbst/Frühjahr, CL; PDF S.4). Es gibt nur Snapshot-Felder im Admin und dazu den Absturz aus D3. Lösung: `utilization(von, bis, typ)` plus eine Seite oder ein Command. | hoch |
| A2 | **Beim Einlass werden Fanclub und Ermäßigung nicht geprüft** (PDF S.5: „at purchase and entry“). Die API liefert nur das Ergebnis. Dass REDUCED_PRICE frei wählbar ist (ADR 0001), widerspricht PDF S.7 und sollte mit den Lehrenden abgestimmt sein. | mittel |
| A3 | **UC-02 im docx verlangt das Logging jedes Einlasses in eine Datei.** Der Code loggt nur DENIED und hat keinen FileHandler (`access/services.py:35-37`, `settings.py:130-137`). | mittel |
| A4 | **LB-08 Logging ist unvollständig:** kein `debug`, kein Logging in den ticketing-, venue- und customers-Services, kein Prod-Override. | mittel |
| A5 | **LB-05 Mocks fehlen:** kein `Mock`/`MagicMock` mit Konstruktor-Injection und keine `assert_called_once_with`. | mittel |
| A6 | **LB-06 DI ist nur teilweise umgesetzt:** `wire(modules=[])` ist leer, es gibt kein `@inject`/`Provide`. Views holen den Container per Service Locator und greifen direkt aufs ORM zu (`ticketing/views.py:176,205`). Die UI-Tests nutzen keinen Test-Container. | mittel |
| A7 | **Account Status und `is_staff` sind im Admin editierbar** (`customers/admin.py:6-11`). Das widerspricht AGENTS.md, der Kommentar dort ist falsch. Lösung: `readonly_fields`. | mittel |
| A8 | **Teamnamen fehlen im Quellcode** (PDF §6). `pyproject.toml` heißt noch `swd-django-demo` und nennt die Lehrenden als Autoren. | mittel |
| A9 | **LB-03/04 nur teilweise:** Die meisten Models sind nicht im Admin registriert (read-only wäre erlaubt), es gibt keine Modelltests, und `repo`-Injection hat nur `CustomerService`. | niedrig |
| A10 | **Regel-Lücken:** Das anonyme Limit von 4 pro Purchase wird im Service nicht geprüft (`services.py:213-251`). Season Tickets werden in `Competition.tickets_sold` N-fach gezählt; das sollte dokumentiert werden. | niedrig |
| A11 | **Fail-closed im View:** `access/views.py:30` liegt außerhalb des `try`. Ein Fehler dort ergibt HTTP 500 statt DENIED. | niedrig |
| A12 | **Fehlender Import:** `MatchStatistics` wird in `core/interfaces.py:58` verwendet, aber nicht importiert. | niedrig |
| A13 | **Testdaten:** CL-Gegner sind österreichische Klubs, und das „discounted“ Fan Ticket (C, 45 €) ist teurer als E–H (35 €). | niedrig |

---

## 4. Doku und Diagramme

1. **Die Root-`README.md` beschreibt noch den Webshop des Starterprojekts** (products, orders, credit). Lösung: Durch die aktuelle `djangolight/README.md` ersetzen. Das ist wichtig für die Abgabe.
2. **Die offenen Nacharbeiten aus AGENTS.md sind nicht erledigt.**
   - `class-diagram.md:3` sagt noch „Customer has no type“.
   - Es fehlen `ticketNumber`, `reservedUntil`, `kind`, `customerType` und die Eindeutigkeit von TicketUsage.
   - Im Diagramm stehen Adressfelder, die es im Model nicht gibt.
   - Abschnitt 4 in `docs/projektspezifikation_uml_abgleich.md` ist nicht als gelöst markiert.
   - Der Activity-Diagramm-Zweig für BOX_OFFICE wurde nicht gefunden.
3. **`ClassDiagram.drawio` ist leer** (238 Byte, untracked). Füllen oder löschen.
4. **`ComponentDiagram.drawio` passt nicht zum Code.** Es enthält „JDBC“ (Java) und Payment-Provider sowie Refunds, die laut AGENTS.md nicht umgesetzt werden. Der App-Schnitt aus ADR 0006 fehlt. Das docx (UC-03, Stakeholder) beschreibt ebenfalls echte Zahlung und Refunds.
5. **In `ContextDiagram.drawio`** steckt im Label „Reduced“ ein versehentlich eingefügter mxGraphModel-Block.
6. **`docs/HANDOFF.md` ist veraltet.**
   - „Kein Ticketing-Code“.
   - `customers/test_concurrency.py` und `initial_data.sql` existieren nicht.
   - Die Methodennamen weichen ab.
   - `initial_data.sql` steht auch noch in ADR 0006.
   - Lösung: Als abgeschlossen markieren.
7. **Glossar-Verstöße in der Doku:** „Kasse“, „Storno“ und „Scan“ in AGENTS.md, „POS/Kassa“ in der Spezifikation. Tippfehler in docx und Diagramm: „Turnstyle“, „availabilty“, „Paymentautomisation“. Der Code selbst hält das Glossar ein.
8. **Projektname uneinheitlich:** „Turbo Ticketing Tornado“, „TurboTicketTornado“ und „Turbo Ticket Tornado“. Das Paket heißt `swd_django_demo`; das in der Doku erklären.
9. **Die PDF ist selbst widersprüchlich** („Premier League“ und „RB Salzburg“). Das docx übernimmt „Premier League“ und sollte vereinheitlicht werden.

---

## 5. Empfohlene Reihenfolge

1. `.env` anlegen, dann `just migrate` und `just seed` (D1, D2). Damit läuft die Datenbank.
2. Container-Verdrahtung reparieren und einen Test dazu schreiben (D3).
3. Seed-Termine relativ zu heute erzeugen (D4).
4. Startseite bauen, Holds sichtbar und stornierbar machen, Session-Bug beheben (Web 1–3).
5. Platzwahl als Raster mit Preisen, Navigation kanaltreu, Fehlerseiten, Eingabevalidierung (Web 5–12).
6. Root-README, Klassendiagramm und Spezifikation Abschnitt 4 nachziehen (Doku 1–3).
7. Admin read-only, Statistik nach Zeitraum, Logging, Mocks, DI mit `@inject` (A1, A3–A7).
8. `just test-mariadb` laufen lassen und dokumentieren (D8), Teamnamen ergänzen (A8).

---

## Status der Umsetzung

**Erledigt (Tests: 92, OK, 1 SQLite-only Test übersprungen):**
- D3: Statistikquelle wird in `swd_django_demo/apps.py` gesetzt; Regressionstest `ContainerWiringTests`.
- D4: Seed-Termine relativ zu heute. Achtung: bestehende DBs behalten ihre alten Termine, dafür `just migrate` plus neue DB bzw. Termine manuell anpassen.
- D1 (Seed-Teil): `seed_stadium` prüft das Passwort vor dem Anlegen der Seats; der Test setzt es per `mock.patch.dict`.
- Web 1: `/` leitet auf `web:match_list` statt auf den Admin; Test angepasst.
- Web 3: Holds werden nicht mehr überschrieben, Checkout zeigt aktive Holds (Session und eigene aus der DB).
- Web 2: Checkout und „My tickets“ zeigen reservierte Plätze mit „Release seat“.
- Web 5: Ungültige Parameter führen nicht mehr zu 500 (`_int_param`, Kategorie-Fehler als Meldung).
- Web 9: Countdown als mm:ss, Button nach Ablauf deaktiviert, nur aktive Holds.
- Web 10: Storno leitet zum `next`-Ziel zurück (nur eigener Host).
- Web 8 (teilweise): unbekannte Matches und Competitions liefern 404.
- Web 12: Templates `404.html`, `403.html`, `500.html`.
- D-Seed-Test: `seed_stadium` ohne Passwort bricht vor dem Anlegen ab.
- Doku: Root-`README.md` neu, verweist auf `djangolight/README.md`.
- A7: Account Status und `is_staff` im Admin nur lesbar.
- A12: fehlender Import `MatchStatistics` ergänzt.
- A3 (teilweise): erlaubter Einlass wird geloggt (GRANTED). Kein FileHandler.
- Web 14 (Kickoff): Verkauf nach Anpfiff wird abgelehnt.

**Noch offen (größere Umbauten, nicht umgesetzt):**
- D5 MariaDB-Volume, D6 Locking mit `select_related`, D7 ACTIVE-Lock, D8 `just test-mariadb` (Docker lief nicht), D9 Compose-Ports und DB-User.
- Web 4 Box-Office-Suche, Web 6 kanaltreue Navigation, Web 7 Verlinkung APP/KIOSK, Web 8 Sitzplan-Raster mit Preisen, Web 11 Kunde muss an der Kasse nicht zweimal eingegeben werden, Web 13 Login-Styling, Web 15 Drehkreuz-Token und Throttling.
- A1 Auslastungsstatistik nach Zeitraum, A2 Fanclub-Prüfung beim Einlass, A4 Logging-Lücken, A5 Mocks, A6 DI mit `@inject` (LB-06), A8 Teamnamen, A9 Modelltests und Admin-Registrierung, A10 anonymes Limit im Service, A11 Fail-closed im View, A13 Testdaten.
- Doku: `class-diagram.md`, `ClassDiagram.drawio` (leer, untracked), `ComponentDiagram.drawio`, `docs/HANDOFF.md`, Abschnitt 4 der Spezifikation.
- Nicht committet.

**Nachtrag Platzwahl (Web 8):** Sitzplatzraster mit Buttons und Legende (frei/gewählt/belegt), Zähler „x von 4“ mit Sperre ab 4, Preisübersicht je Sektor (regulär und ermäßigt), eine Kategorie-Auswahl für alle gewählten Plätze. Fan-Sektor nur für Fanclub-Mitglieder ohne Kategorie-Auswahl. Offen: Freie Plätze pro Reihe in der Auswahl, Anzeige des Preises je Platz vor dem Absenden per JavaScript.

**Nachtrag Navigation (Web 6, M3):** Verkaufslinks folgen dem aktuellen Kanal (`channel_ns`), ein Kanal-Badge zeigt den Kanal, die aktive Seite ist markiert (`aria-current`). Spielliste und Dauerkarten sind auch für anonyme Besucher sichtbar, die Anmeldung wird auf der Zielseite erzwungen. Offen: Link „Log in“ mit unkodiertem `next` (N6), Links APP/KIOSK auf der Startseite (Web 7).

**Nachtrag Kleinpunkte (A11, N6, Web 13):** Drehkreuz-Endpunkt antwortet auch bei Containerfehlern mit DENIED. Login-Link kodiert `next`. Login-Formular im Bootstrap-Stil mit Fehleranzeige.

---

## Stand nach der Komplettumsetzung

**Umgesetzt (Tests: 95 OK, 1 SQLite-only übersprungen):**
- Drehkreuz: Gerätetoken per Header `X-Device-Token` (Setting `ACCESS_DEVICE_TOKEN`, ohne Token wird niemand eingelassen), Fail-closed (A11), Simulator nur für Staff.
- Kasse: Ticket-Suche nach Ticket Number (Web 4), Auslastungsstatistik über einen wählbaren Zeitraum und Wettbewerb (A1), Käufer aus der Platzwahl wird im Checkout vorausgefüllt (Web 11).
- Anonymer Kauf max. 4 Tickets im Service (A10), Verkauf nach Anpfiff abgelehnt (Web 14).
- Logging: Verkauf, Storno und erlaubter Einlass (A4, teilweise).
- Admin: Tickets, Purchases und TicketUsage nur lesbar (A9, teilweise).
- Mock-Tests mit `Mock(spec=…)`, `assert_called_once_with`, Begründung (A5, LB-05).
- Compose: benanntes Volume für MariaDB, kein öffentlicher DB-Port (D5, D9 teilweise).
- Locking: Seats ohne Sektor-Join gesperrt (D6), alle Match-Zeilen bei Aktivierung gesperrt (D7).
- Doku: ADR 0001 Nachtrag (Einlass-Kontrolle), `class-diagram.md` Nachtrag, Spezifikation Abschnitt 4 als gelöst markiert, HANDOFF-Hinweis.

**Nicht umgesetzt, mit Grund:**
- D8 MariaDB-Tests (`just test-mariadb`): Docker Desktop läuft auf diesem Rechner nicht. Start nötig, dann `just test-mariadb` ausführen.
- A6 DI mit `@inject` und `wire` für alle Views: größerer Umbau der Views, ohne laufende MariaDB-Tests zu riskant. Die Views holen den Container weiterhin über `apps.get_app_config`.
- A8 Teamnamen im Quellcode und `pyproject.toml`: die Namen müssen von euch eingetragen werden, ich habe keine verlässlichen Namen.
- A9 Modelltests (LB-03) und vollständige Admin-Registrierung: nicht gemacht.
- Web 8 Preis je Platz direkt am Sitz: nicht gemacht, Preise stehen pro Sektor oben.
- A13 Testdaten (CL-Gegner, Preisstufe Fan Ticket): fachliche Entscheidung, nicht geändert.
- Die Diagramme `ComponentDiagram.drawio` und `ClassDiagram.drawio` (leer): nicht angepasst.

**Nicht committet.**

**Nachtrag MariaDB (D8):** `just test-mariadb` läuft grün: 95 von 95 Tests, inklusive der Parallel-Tests für Seat-Reservierung und Einlass. Dafür war ein Fehler im Justfile nötig: `docker compose` liest `.env` aus dem Ordner der Compose-Datei (`containers/`). Jetzt wird `--env-file ./.env` übergeben.

**Nachtrag Modelltests (A9, LB-03):** `venue/test_models.py` prüft Anlage, Sitz-Eindeutigkeit und die Beziehungen von Sector, Seat, Match und Competition.
**Verzicht Preis je Platz (Web 8):** Der Preis gilt für den ganzen Sektor und steht in der Sektortabelle oberhalb des Plans. Eine Anzeige je Platz wäre doppelt.

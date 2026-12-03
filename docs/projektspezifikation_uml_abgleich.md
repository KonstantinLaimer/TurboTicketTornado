# Turbo Ticketing Tornado – Konsolidierte Projektspezifikation & UML-Abgleich

**Team (3):** Thomas Schmalzl, Konstantin Laimer, Oscar Baeza  
**Institution:** Fachhochschule Salzburg GmbH – Software Design Lab (SWD)  
**Domäne:** RB Salzburg Stadion-Ticketing (32.000 Sitzplätze, 8 Sektoren A–H)  

---

## 1. Projektziel & Architektonische Rahmenbedingungen (Constraints)

* **Kein Greenfield-Projekt:** Die Umsetzung muss zwingend auf dem bereitgestellten **Django-Starterprojekt** aufbauen und dessen Tech-Stack einhalten.
* **Server-Centric & Entkoppelte Clients:** Alle Clients (Web-Shop, Kiosk, POS/Kassa, Mobile App, Turnstile-Simulator) kommunizieren ausschließlich über definierte Server-APIs/Endpoints – kein direkter Datenbankzugriff von außen.
* **Concurrency & Datenintegrität (0 % Fehlertoleranz):** Gleichzeitige Buchungs- oder Reservierungsanfragen auf denselben Sitzplatz müssen auf Datenbankebene (`transaction.atomic()` + `select_for_update()` bzw. Unique Constraints) abgesichert werden.
* **Out of Scope (Nicht-Ziele):**
  * Kein eigenes Backoffice-Admin-UI für Stammdaten (Stammdaten wie Stadion, Sektoren, Plätze, Spiele, Preislisten werden über Migrationen, Fixtures oder Management-Commands angelegt).
  * Keine echte Hardware-Anbindung (Drehkreuze/Turnstiles und Kassen/Terminals werden über leichtgewichtige HTML-Seiten simuliert, die exakt dieselben Server-Flows aufrufen).
  * Keine Massenbuchungen: Striktes Limit von **maximal 4 Tickets pro Person/Account** (gilt für Einzel- und Dauerkarten).

---

## 2. Domänenmodell & Geschäftsregeln

### 2.1 Stammdaten (Master Data)
* **Stadion & Sektoren:** RB Salzburg Stadion (32.000 Plätze), unterteilt in 8 Sektoren:
  * **Kategorie 1 (Höchste):** Sektor A (8.000 Plätze), Sektor B (8.000 Plätze)
  * **Kategorie 2 (Mittel):** Sektor D (4.000 Plätze)
  * **Kategorie 3 (Niedrigste):** Sektoren E, F, G, H (je 2.000 Plätze)
  * **Fan-Sektor:** Sektor C (4.000 Plätze) – **exklusiv** für Mitglieder des *FC ITS Fan Clubs* (`isFanSector = True`).
* **Wettbewerbe (`Competition`):** `LEAGUE` (Bundesliga), `CUP`, `EUROPA_LEAGUE`, `CHAMPIONS_LEAGUE`, `FRIENDLY` (jeweils pro Saison).
* **Spiele (`Match`):** Gehören zu genau einer `Competition`, finden in einem `Stadium` statt, haben genau **2 teilnehmende Teams** (`Team`), einen `kickoff`-Zeitpunkt sowie den `MatchStatus`:
  * `PLANNED` (Initialstatus)
  * `ACTIVE` (Einlass am Drehkreuz nur in diesem Status erlaubt!)
  * `CONDUCTED` (Nach Spielende; erst jetzt werden Spielstatistiken in die Wettbewerbsstatistik übernommen)
  * `CANCELLED`
* **Kundentypen (`CustomerType`):** Jeder registrierte Kunde hat genau einen Typ:
  * `REGULAR`: Zahlt den vollen Preis in allen Sektoren außer Sektor C.
  * `REDUCED_PRICE`: Kinder unter 16 Jahren & Menschen mit Behinderung – zahlen **50 % (halben Preis)** in allen erlaubten Sektoren.
  * `FAN_CLUB_MEMBER`: Einzige Gruppe, die Tickets für **Sektor C** kaufen darf.
* **Preisliste (`PriceListEntry`):** Bestimmt den Preis anhand von `Sector`, `CompetitionType` und Gültigkeitszeitraum (`validFrom` bis `validUntil`), getrennt nach `singleMatchPrice` und optional `seasonTicketPrice`.

### 2.2 Transaktionsdaten & Buchungsregeln
* **Einzelkarten (`SingleMatchTicket`):** Gültig für genau ein Spiel (`Match`) und einen festen Sitzplatz (`Seat`). Darf am besetzten Schalter (`BOX_OFFICE`) auch **anonym** (ohne `Customer`-Account) verkauft werden; online ist ein Login erforderlich.
* **Dauerkarten (`SeasonTicket`):** Erfordert zwingend einen **registrierten Kundenaccount**. Gültig für alle Heimspiele der gewählten `Competition` auf einem festen `Seat` (z. B. Bundesliga-Dauerkarte getrennt von Champions-League-Dauerkarte).
* **Verfügbarkeitslogik (Sitzplatz):**
  * Für ein **Einzelspiel** ist ein `Seat` nur frei, wenn weder ein aktives/verkauftes `SingleMatchTicket` für dieses `Match` noch eine `SeasonTicket` für die zugehörige `Competition` existiert.
  * Für eine **Dauerkarte** ist ein `Seat` nur frei, wenn noch keine `SeasonTicket` für diese `Competition` existiert **UND** noch kein `SingleMatchTicket` für irgendein Spiel dieser `Competition` verkauft oder reserviert wurde.
* **Temporärer Seat-Hold & Storno:** Während des Checkouts wird ein Platz zeitlich begrenzt gesperrt (z. B. 10 Minuten). Läuft die Zeit ab oder bricht der Kunde ab, wird der Platz sofort wieder freigegeben. Reservierungen können durch Kunden oder Personal storniert werden.
* **Zahlungsarten (`PaymentMethod`) & Kanäle (`SalesChannel`):**
  * `CASH`: **Nur** am besetzten Schalter (`BOX_OFFICE`).
  * `CARD`: Online (`WEB`, `APP`), `KIOSK` oder `BOX_OFFICE`.
* **Einlasskontrolle (`TicketUsage`) & Statistiken:**
  * Ticketnummer/QR-Code wird gescannt. Zutritt (`GRANTED`) nur, wenn:
    1. Das zugehörige Spiel aktuell den Status `ACTIVE` hat,
    2. Das Ticket für dieses Spiel (Einzelkarte) bzw. diesen Wettbewerb (Dauerkarte) gültig und bezahlt (`SOLD`) ist,
    3. Das Ticket für dieses Spiel noch **nicht** verwendet wurde (`TicketUsage` prüft Eindeutigkeit pro Ticket & aktivem Match).
  * Nach Spielende (`CONDUCTED`): Auswertung von `ticketsSold`, `ticketsUsed` und `occupancyPercent`.

---

## 3. Zugewiesene Use Cases (Team von 3)

1. **UC-01: Single-Match Ticket Sale** (Spiel & Sektor/Platz wählen, Verfügbarkeit & 4-Ticket-Limit prüfen, Preis berechnen, Concurrency-sicherer Kauf mit Bar- oder Kartenzahlung, QR-Code/Ticketnummer ausstellen).
2. **UC-02: Access Control** (Turnstile-Web-Simulation: Ticketnummer prüfen, Match-Status `ACTIVE` & Einmal-Nutzung pro Spiel validieren, `TicketUsage` speichern, unter 1s Antwortzeit, Fail-Closed bei Fehlern).
3. **UC-03: Season Ticket Sale** (Login-Pflicht, Wettbewerb wählen, Sektor-C-Fanclub-Check, Prüfung dass kein Einzel- oder Saisonticket auf dem Platz liegt, 10-Minuten-Hold, Checkout & Ausstellung).

---

## 4. Bekannte UML-Inkonsistenzen (Vor dem Coden im Interview klären!)

1. **Fehlende Assoziationen & Felder im Class Diagram:**
   * Im Class Diagram erben `SingleMatchTicket` und `SeasonTicket` von `Ticket`, aber es fehlen explizite Relationen von `SingleMatchTicket -> Match` und `Ticket -> Seat`.
   * `Ticket` benötigt eine eindeutige `ticketNumber` / `qrCode` für `check_entry(ticketNumber)` (Sequence Diagram UC-02) sowie ein Feld `reservedUntil` (`expiresAt`) für den 10-minütigen Seat-Hold (Activity Diagrams).
2. **Anonymer Kauf vs. Activity Diagram (UC-01):**
   * Laut PDF-Anforderung & UC-01 sind Einzelkarten am Schalter (`BOX_OFFICE`) anonym verkäuflich (`Customer` hat Kardinalität `0..1`). Im Activity Diagram führt `[not logged in]` nach `[checkout]` jedoch zwingend zu `Log in` – hier muss bei `BOX_OFFICE` der anonyme Checkout zugelassen werden.
3. **Ticket-Status bei Storno / Ablauf:**
   * `TicketStatus` kennt `RESERVED`, `SOLD`, `CANCELLED`. Ein abgelaufener Seat-Hold (`reservedUntil < now()`) muss bei Verfügbarkeitsabfragen wie ein freier Platz behandelt bzw. auf `CANCELLED` gesetzt werden.
4. **Dauerkarten-Gültigkeit bei `TicketUsage`:**
   * Da eine `SeasonTicket` für mehrere Spiele einer `Competition` gilt, muss `TicketUsage` neben `Ticket` auch die Referenz auf das jeweilige `Match` speichern, damit eine Dauerkarte genau **einmal pro Spiel** genutzt werden kann (und nicht nach dem ersten Spiel der Saison komplett verbraucht ist).

## Status Abschnitt 4 (gelöst)

Die offenen Fragen aus Abschnitt 4 sind in den ADRs 0001 bis 0008 entschieden. Maßgeblich sind die ADRs.

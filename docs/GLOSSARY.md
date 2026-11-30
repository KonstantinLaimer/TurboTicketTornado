# Turbo Ticketing Tornado

Ticketing für das RB Salzburg Stadion (32.000 Sitzplätze): Verkauf von Einzel- und Dauerkarten über mehrere Verkaufskanäle sowie die Einlasskontrolle am Drehkreuz.

## Language

### Kunden & Käufer

**Customer**:
Eine registrierte Person mit Account, die online oder am Schalter Tickets kaufen kann.
_Avoid_: User, Account, Kunde (ohne Zusatz)

**Box Office Clerk**:
Eine Person des Stadionpersonals, die am **Box Office** im Namen eines Käufers verkauft.
_Avoid_: Kassier, Admin, Mitarbeiter

**Anonymous Buyer**:
Eine Person ohne Account, die am **Box Office** **Single-Match Tickets** außerhalb des **Fan Sector** kauft.
_Avoid_: Gast, Laufkunde

**Customer Type**:
Die Kategorie einer Person, die über Preis und Sektorzugang entscheidet: REGULAR, REDUCED_PRICE oder FAN_CLUB_MEMBER. Kommt in zwei Rollen vor: als **Account Status** und als **Price Category**.
_Avoid_: Kundentyp (ohne Rolle), Tarif

**Account Status**:
Der geprüfte **Customer Type** eines **Customer**. Er entscheidet, ob der **Customer** Tickets für den **Fan Sector** kaufen darf.
_Avoid_: Mitgliedsstatus, Rolle

**Price Category**:
Der **Customer Type**, zu dem ein einzelnes **Ticket** verkauft wurde. Er bestimmt dessen Preis und wird beim Kauf festgehalten. Bei einem Kauf können die **Tickets** unterschiedliche Price Categories haben, z. B. Erwachsener plus Kinder.
_Avoid_: Ticket-Typ, Tarifstufe

### Tickets & Verkauf

**Ticket**:
Das Recht, einen bestimmten **Seat** zu nutzen. Es ist entweder ein **Single-Match Ticket** oder ein **Season Ticket**.
_Avoid_: Karte, Eintrittskarte (ohne Zusatz)

**Single-Match Ticket**:
Ein **Ticket** für genau ein **Match** auf einem festen **Seat**.
_Avoid_: Einzelticket, Tageskarte

**Season Ticket**:
Ein **Ticket** für alle Heimspiele einer **Competition** auf einem festen **Seat**. Gibt es nur für **Customer**.
_Avoid_: Abo, Jahreskarte

**Seat Hold**:
Die befristete Reservierung (10 Minuten) eines **Ticket** während des Checkouts, bevor ein **Purchase** zustande kommt. Ein Seat Hold blockiert den **Seat** wie ein verkauftes **Ticket**.
_Avoid_: Reservierung (ohne Zusatz), Sperre, Lock

**Expired Hold**:
Ein **Seat Hold**, dessen Frist verstrichen ist, ohne dass ein **Purchase** zustande kam. Er blockiert nichts mehr und zählt nicht zum **Ticket Limit**.
_Avoid_: verfallene Reservierung, Timeout

**Active Ticket**:
Ein verkauftes **Ticket** oder ein **Seat Hold**, der noch kein **Expired Hold** ist.
_Avoid_: gültiges Ticket, belegtes Ticket

**Purchase**:
Ein abgeschlossener Kaufvorgang, bei dem ein oder mehrere **Tickets** über einen **Sales Channel** bezahlt werden.
_Avoid_: Order, Bestellung, Transaktion

**Ticket Number**:
Die eindeutige, nicht erratbare Kennung eines verkauften **Ticket**. Am Drehkreuz wird sie gescannt, auch als QR-Code.
_Avoid_: Ticket-ID, Barcode, Code

**Price List Entry**:
Der für einen **Sector** und eine Art von **Competition** in einem Zeitraum gültige Grundpreis für **Single-Match Tickets** und gegebenenfalls **Season Tickets**.
_Avoid_: Tarif, Preis (ohne Zusatz)

**Cancellation**:
Das Aufheben eines **Seat Hold** oder eines verkauften **Ticket**, wodurch der **Seat** wieder frei wird.
_Avoid_: Storno (im Code), Rückgabe, Refund

**Sales Channel**:
Der Weg, über den ein **Purchase** zustande kommt: WEB, APP, KIOSK oder **Box Office**.
_Avoid_: Vertriebsweg, Plattform

**Box Office**:
Der mit Personal besetzte Schalter. Der einzige **Sales Channel**, der Barzahlung und **Anonymous Buyers** zulässt.
_Avoid_: Kassa, Schalter (ohne Zusatz), POS

**Ticket Limit**:
Ein **Customer** hält höchstens 4 aktive **Single-Match Tickets** pro **Match** und höchstens 4 aktive **Season Tickets** pro **Competition**. Die beiden Arten werden getrennt gezählt. Ohne Account gilt die Grenze von 4 **Tickets** pro **Purchase**.
_Avoid_: Kontingent, Höchstmenge

### Stadion & Spielbetrieb

**Sector**:
Einer der 8 Bereiche A–H des Stadions mit fester Platzanzahl. Der Preis eines **Ticket** hängt vom Sector ab.
_Avoid_: Block, Tribüne, Bereich

**Seat**:
Ein einzelner nummerierter Sitzplatz (Reihe und Nummer) in einem **Sector**.
_Avoid_: Platz (ohne Zusatz), Sitz

**Competition**:
Ein Wettbewerb in einer Saison, z. B. Bundesliga 2026/27. Bestimmt, für welche **Matches** ein **Season Ticket** gilt.
_Avoid_: Liga, Turnier, Bewerb

**Match**:
Ein Heimspiel im Stadion, das zu genau einer **Competition** gehört.
_Avoid_: Spiel, Event, Veranstaltung

**Match Status**:
Der Lebenszyklus eines **Match**: PLANNED, ACTIVE (Einlass läuft), CONDUCTED (beendet) oder CANCELLED. Höchstens ein **Match** ist gleichzeitig ACTIVE.
_Avoid_: Spielstatus, Phase

**Fan Sector**:
Sektor C. Tickets dafür werden nur an **Customer** mit **Account Status** FAN_CLUB_MEMBER verkauft.
_Avoid_: Fanblock, Fanclub-Sektor

### Einlass

**Entry Check**:
Die Prüfung einer gescannten **Ticket Number** am Drehkreuz gegen das aktuell aktive **Match**, mit Ergebnis GRANTED oder DENIED.
_Avoid_: Scan (als Fachbegriff), Validierung, Kontrolle

**Ticket Usage**:
Der Nachweis, dass ein **Ticket** für ein bestimmtes **Match** eingelassen wurde. Ein **Ticket** hat höchstens eine Ticket Usage pro **Match**, ein **Season Ticket** also eine pro **Match** der **Competition**.
_Avoid_: Entwertung, Check-in, Scan-Log

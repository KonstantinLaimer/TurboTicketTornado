# Doppelbuchungen verhindert eine Zeilensperre auf Seat, nicht ein Unique-Constraint

Jeder Vorgang, der einen Seat Hold anlegt oder ein Ticket verkauft, sperrt in einer `transaction.atomic()` zuerst die betroffenen Seat-Zeilen mit `select_for_update()`. Danach prüft er die Verfügbarkeit und schreibt das Ticket. Ein naheliegender `UniqueConstraint(seat, match, condition=aktiv)` scheidet aus, weil MariaDB (die Produktionsdatenbank des Starterprojekts) bedingte Unique-Constraints nicht unterstützt. Zudem lässt sich der Konflikt zwischen Season Ticket und Single-Match Ticket ohnehin nicht als Constraint ausdrücken.

Sperrreihenfolge, um Deadlocks zu vermeiden: erst die Customer-Zeile (wegen des Ticket Limit), dann die Seats aufsteigend nach Primärschlüssel.

## Considered Options

- **Nullable `active_key` mit Unique-Index `(seat, match, active_key)`:** Funktioniert auf MariaDB, verlangt aber, dass abgelaufene Holds aktiv zurückgesetzt werden (widerspricht ADR 0002), und deckt Season Tickets nicht ab.
- **Vorab erzeugte Tabelle `SeatAvailability` pro Seat und Match:** rund eine Million Zeilen pro Saison, Konflikt mit Season Tickets weiterhin ungelöst.

## Consequences

- Die Korrektheit hängt daran, dass *jeder* Schreibpfad auf Tickets die Sperre nimmt. Deshalb laufen Ticket-Schreibzugriffe ausschließlich über den Ticketing-Service.
- Nachweisen lässt sich die Garantie nur auf MariaDB (`just test-mariadb`). Unter SQLite gibt es keine Zeilensperren.

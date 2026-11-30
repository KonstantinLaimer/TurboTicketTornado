# Seat Hold ist ein Ticket im Status RESERVED und läuft ohne Hintergrundjob ab

Für den 10-minütigen Seat Hold legen wir sofort beim Auswählen eines Platzes ein Ticket mit `status=RESERVED` und `reserved_until` an, zunächst ohne Purchase. Das UML erlaubt das bereits (`Purchase "0..1" -- "1..*" Ticket`). Abgelaufene Holds werden nicht von einem Scheduler bereinigt. Sie werden bei Verfügbarkeitsprüfung und Ticket Limit einfach ignoriert (`status=RESERVED AND reserved_until <= now()`) und erst dann auf CANCELLED gesetzt, wenn derselbe Platz neu reserviert wird. Das Starterprojekt hat keine Infrastruktur für Hintergrundjobs, und so bleibt die Prüfung auf eine einzige Tabelle beschränkt.

## Considered Options

- **Eigene Entität `SeatHold`:** Die Ticket-Tabelle wäre sauberer, aber jede Verfügbarkeitsprüfung müsste zwei Tabellen ansehen, und das Modell wiche weiter vom UML ab.
- **Status EXPIRED, gesetzt durch einen Hintergrundjob:** Die Statistik wäre expliziter, aber es bräuchte einen Scheduler, und bis zum nächsten Lauf blieben Plätze trotzdem gesperrt.

## Consequences

- In der Datenbank können dauerhaft Tickets mit RESERVED stehen, die fachlich abgelaufen sind. Jede Abfrage nach aktiven bzw. verkauften Tickets muss den Ablauf berücksichtigen. Die Prüfung gehört deshalb zentral in einen Manager oder ein QuerySet, nicht in einzelne Views.
- Statistiken (`ticketsSold`) zählen nur SOLD.

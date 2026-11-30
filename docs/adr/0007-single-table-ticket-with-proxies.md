# Ticket-Vererbung als eine Tabelle mit Proxy-Models

Die UML-Vererbung `Ticket → SingleMatchTicket / SeasonTicket` speichern wir in einer einzigen Tabelle `ticketing.Ticket` mit dem Feld `kind` sowie den nullable Fremdschlüsseln `match` und `competition`. Ein `CheckConstraint` erzwingt, dass genau der zu `kind` passende Fremdschlüssel gesetzt ist. `SingleMatchTicket` und `SeasonTicket` sind Proxy-Models, die das jeweilige Verhalten tragen. So gibt es einen globalen Unique-Index auf `ticket_number`, einen Fremdschlüssel aus `TicketUsage`, und Verfügbarkeitsprüfung, Ticket Limit und Drehkreuz-Abfrage treffen genau eine Tabelle.

## Considered Options

- **Multi-Table-Inheritance:** näher am UML, aber Joins in jeder Verfügbarkeitsprüfung und `select_for_update` über Joins auf MariaDB.
- **Abstrakte Basis mit zwei Tabellen:** keine global eindeutige `ticket_number` per Datenbank, und `TicketUsage` bräuchte einen generischen Fremdschlüssel.

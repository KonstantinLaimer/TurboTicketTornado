# Einlass: Der Server bestimmt das Match, TicketUsage speichert nur GRANTED und ist pro Ticket und Match eindeutig

Das Drehkreuz sendet nur die Ticket Number. Der Server ermittelt selbst das einzige Match mit Status ACTIVE. Gibt es keines oder mehr als eines, lautet die Antwort DENIED (Fail-Closed); dass höchstens ein Match ACTIVE ist, stellt `set_match_status` sicher. Ein erfolgreicher Einlass schreibt `TicketUsage(ticket, match, scanned_at)`. Ein unbedingter `UniqueConstraint(ticket, match)` (im Gegensatz zu bedingten Constraints auch auf MariaDB verfügbar) garantiert direkt in der Datenbank, dass ein Ticket höchstens einmal pro Match eingelassen wird, auch wenn zwei Drehkreuze gleichzeitig scannen. Die Verletzung des Constraints (`IntegrityError`) wird als DENIED „bereits verwendet“ beantwortet. Ein Season Ticket ist damit nach dem ersten Spiel nicht verbraucht.

## Considered Options

- **Drehkreuz sendet die `match_id` mit:** Ein falsch konfiguriertes Drehkreuz könnte Einlass für das falsche Match gewähren, und der Client müsste Fachwissen haben.
- **Auch DENIED-Scans in TicketUsage speichern:** Dann ginge der einfache Unique-Constraint verloren (bedingte Constraints gibt es auf MariaDB nicht). Abgelehnte Scans landen deshalb nur im Log.

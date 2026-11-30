# Schalterpersonal ist ein Customer mit `is_staff=True`; der Sales Channel wird serverseitig abgeleitet

Am BOX_OFFICE handelt Personal für anonyme Käufer oder für registrierte Customer. Wir legen kein eigenes Personal-Modell an. Personal ist ein `customers.Customer` mit dem eingebauten Django-Flag `is_staff=True`, weil Django nur ein `AUTH_USER_MODEL` erlaubt und ein zweites Login-System für eine Simulation unverhältnismäßig wäre. Den Sales Channel bestimmt der Server aus Endpoint und eingeloggtem Benutzer, nie aus einem Request-Feld. BOX_OFFICE und CASH sind nur für `is_staff` möglich.

## Considered Options

- **Eigenes Modell `Staff`:** saubere Trennung, braucht aber ein zweites Login-System neben `AUTH_USER_MODEL`.
- **Kassen-Seite ohne Login:** Jeder könnte über die URL Bar-Verkäufe auslösen und den Fan Sector ohne Prüfung buchen.

## Consequences

- Anonymer Kauf (`Ticket.customer = NULL`) ist nur am BOX_OFFICE möglich und nur für Single-Match Tickets außerhalb des Fan Sector. Für Season Tickets und den Fan Sector wählt das Personal einen registrierten Customer, dessen Account Status dann gilt.
- Ein Seat Hold am Schalter gehört zur Session des Personals.
- Das Activity Diagram von UC-01 braucht den Zweig `[channel = BOX_OFFICE] → anonymer Checkout` statt des zwingenden `Log in`.

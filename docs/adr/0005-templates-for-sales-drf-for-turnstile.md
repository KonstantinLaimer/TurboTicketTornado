# Verkauf über servergerenderte Templates, Drehkreuz über einen DRF-JSON-Endpoint

Die Verkaufsoberflächen (Web-Shop, KIOSK-/APP-Einstieg, Box Office) bleiben servergerenderte Django-Templates im Stil des Starterprojekts. Nur die Einlasskontrolle bekommt einen JSON-Endpoint mit DRF (`POST /api/access/check`), weil ein Drehkreuz ein maschineller Client ist und kein Browser. Die HTML-Seite, die das Drehkreuz simuliert, ruft diesen Endpoint per `fetch` auf. Beide Wege sind dünne Adapter über derselben Service-Schicht, und dort liegt die gesamte Geschäftslogik.

## Considered Options

- **Komplette DRF-API mit JavaScript-Frontends:** am stärksten entkoppelt, für ein Team von 3 Personen aber unverhältnismäßig, und es weicht vom Starterprojekt ab.
- **Nur Templates, auch für das Drehkreuz:** Das Drehkreuz wäre kein maschinenlesbarer Client mehr.

## Consequences

- Fail-Closed: Der Endpoint antwortet bei jedem unerwarteten Fehler mit DENIED. Die Simulator-Seite zeigt außerdem bei Netzwerkfehler oder Timeout DENIED an.

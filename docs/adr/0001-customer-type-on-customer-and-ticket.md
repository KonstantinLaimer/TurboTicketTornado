# Customer Type existiert zweimal: als Account-Status am Customer und als Preiskategorie am Ticket

Spezifikation („jeder registrierte Kunde hat genau einen Typ“) und Klassendiagramm („Ticket stores the customer type; Customer has no type“) widersprachen sich. Wir speichern den Typ an beiden Stellen, jeweils mit eigener Bedeutung. `Customer.customer_type` ist der geprüfte Status des Accountinhabers und allein maßgeblich für den Zugang zu Sektor C. `Ticket.customer_type` ist die Preiskategorie des einzelnen Platzes, die beim Kauf festgehalten wird, so wie `OrderPosition.price` im Starterprojekt. Nur so lassen sich Familienkäufe (Erwachsener plus ermäßigte Kinder) und ermäßigte anonyme Käufe am Schalter abbilden, ohne dass sich jemand selbst als Fanclub-Mitglied ausgeben kann.

## Considered Options

- **Nur am Customer:** Ermäßigung nur mit eigenem Account pro Person, anonymer ermäßigter Kauf am Schalter unmöglich.
- **Nur am Ticket:** Sektor C wäre durch Selbstauskunft beim Kauf umgehbar.

## Consequences

- Ein Ticket mit Preiskategorie FAN_CLUB_MEMBER bzw. ein Platz im Fan Sector setzt einen Käufer-Account mit Account-Status FAN_CLUB_MEMBER voraus.
- REDUCED_PRICE darf pro Ticket gewählt werden. Am BOX_OFFICE prüft das Personal den Nachweis, online gilt Selbstauskunft, die beim Einlass kontrolliert werden kann.
- `Customer.customer_type` wird nullable angelegt oder bekommt den Default REGULAR (Regel des Starterprojekts für Felder am Auth-User).


## Nachtrag (Umsetzung)

- REDUCED_PRICE ist eine Selbstauskunft beim Kauf und wird pro Platz frei gewählt. Die Kontrolle beim Einlass erfolgt
  durch das Personal am Drehkreuz. Der Simulator zeigt keine Kundenkategorie an; das ist eine bewusste Entscheidung,
  weil der Einlass nur die Ticket Number sieht (ADR 0008).

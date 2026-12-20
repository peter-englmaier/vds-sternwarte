Feature: Herkunft der Koordinaten beim Speichern bestimmen

  Der Server legt Koordinaten und ihre Herkunft selbst fest (coordinates.resolve_coordinates).
  Katalogeintrag M 1: RA 83.63321°, Dec 22.01447° = 05:34:31.97 +22:00:52.09

  Scenario Outline: Koordinaten und Herkunft je nach Eingabe und Katalogtreffer
    Given the catalogue entry is "<catalogue>"
    When the position is saved with the coordinates "<entered>"
    Then the stored coordinates are "<stored>" with the source "<source>"

    Examples:
      | catalogue | entered                   | stored                    | source  |
      | M 1       |                           | 05:34:31.97 +22:00:52.09  | openngc |
      | M 1       | 05:34:31.97 +22:00:52.09  | 05:34:31.97 +22:00:52.09  | openngc |
      | M 1       | 5:34:31.97 +22:0:52.09    | 05:34:31.97 +22:00:52.09  | openngc |
      | M 1       | 05:34:31.98 +22:00:52.09  | 05:34:31.98 +22:00:52.09  | user    |
      | M 1       | 05:34:31.97 +22:00:52.10  | 05:34:31.97 +22:00:52.10  | user    |
      | M 1       | ???                       | 05:34:31.97 +22:00:52.09  | openngc |
      | none      |                           |                           | none    |
      | none      | ???                       |                           | none    |
      | none      | 05:30:00.00 -00:30:15.50  | 05:30:00.00 -00:30:15.50  | user    |
      | none      | 05:61:00.00 +20:00:00.00  |                           | none    |

  Scenario: Katalogkoordinaten stimmen exakt mit den Werten des Katalog-Endpunkts überein
    Given the catalogue entry is "M 1"
    When the position is saved with the coordinates the catalogue endpoint delivers
    Then the stored source is "openngc"

  Scenario Outline: Sekunden werden auf 1/100 gerundet, ohne 60.00
    Then <ra_deg> and <dec_deg> degrees are shown as "<text>"

    Examples:
      | ra_deg      | dec_deg       | text                      |
      | 359.9999999 | -0.0000001    | 00:00:00.00 +00:00:00.00  |
      | 14.99999999 | 29.999999999  | 01:00:00.00 +30:00:00.00  |
      | 82.5        | -0.50430556   | 05:30:00.00 -00:30:15.50  |

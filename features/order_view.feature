Feature: Leseansicht eines Antrags

  # Die Ansicht /orders/<id>/positions zeigt einen Kopf (Antrag, Ort, Nacht, Status,
  # Antragsteller, Poweruser, Typ), die Anmerkungen und die Positionen mit einer
  # Tabellenzeile je Block wie in der Beobachtungsdatenbank.
  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "LRGB" of 4 filters
    And the observatory "Hakos" has the telescope "Zweitteleskop" with the filterset "L"
    When I login in the browser as "joe@test.com" with password "JoePass1!"

  @db
  Scenario: Kopf mit Kurzname des Standorts, Status und Anmerkungen
    Given the site of "Hakos" has the short name "Hakos"
    And "joe@test.com" has an Antrag for "Hakos" on "today+30" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag has the remark "Bitte zuerst fokussieren\nDanach M 42"
    When I open the order view of the last Antrag in the browser
    Then the title of the order view is "Antrag" with the id of the last Antrag
    And the order view shows "Entwurf"
    And the order view shows "Beobachtung"
    And the order view shows "PU noch offen"
    And the site of the order view is "Hakos" with the tooltip "Hakos (Hakos, Namibia)"
    And the remarks of the order view are "Bitte zuerst fokussieren" and "Danach M 42"

  @db
  Scenario: Ohne Kurzname des Standorts der Name des Observatoriums, ohne Anmerkung kein Kasten
    Given "joe@test.com" has an Antrag for "Hakos" on "today+30" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    When I open the order view of the last Antrag in the browser
    Then the site of the order view is "Hakos" with the tooltip "Hakos (Hakos, Namibia)"
    And the order view has no remarks

  # Wie in der Beobachtungsdatenbank: Kurzname in der Tabelle, voller Name mit Kamera im
  # Tooltip; ohne Kurznamen der volle Name.
  @db
  Scenario: Teleskop mit Kurznamen, voller Name im Tooltip
    Given the telescope "Testteleskop" has the short name "TT 16"
    And "joe@test.com" has an Antrag for "Hakos" on "today+30" with the blocks:
      | telescope     | object | ra    | dec   | count | seconds |
      | Testteleskop  | M 42   | 83.82 | -5.39 | 10    | 90      |
      | Zweitteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    When I open the order view of the last Antrag in the browser
    Then the telescope of block 1 of the order view is "TT 16" with the tooltip "Testteleskop mit Testkamera"
    And the telescope of block 2 of the order view is "Zweitteleskop" with the tooltip "Zweitteleskop mit Testkamera"

  # Teleskop, Objekt, Koordinaten und Mosaik einmal je Block, die Filterzeilen
  # untereinander in ihren Zellen; Koordinaten zweizeilig mit Einheiten.
  @db
  Scenario: Eine Tabellenzeile je Block
    Given "joe@test.com" has an Antrag for "Hakos" on "today+30" with the blocks:
      | block | telescope    | object | ra    | dec   | count | seconds |
      | 1     | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
      | 1     | Testteleskop | M 42   | 83.82 | -5.39 | 5     | 60      |
    When I open the order view of the last Antrag in the browser
    Then block 1 of the order view is one table row with 2 filter rows
    And the coordinates of block 1 of the order view are "RA 05h 35m 16.80s" and "Dec -05° 23′ 24.00″"

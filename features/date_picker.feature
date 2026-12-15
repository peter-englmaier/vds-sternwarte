Feature: Datumsauswahl zeigt das bereits gewählte Datum

  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name              | site         |
      | Testobservatorium | Teststandort |
    When I login as "joe@test.com" with password "JoePass1!"

  @db
  Scenario: Der Kalender öffnet im Monat des gewählten Datums
    When I open the date picker with the selected date "today+100"
    Then the date picker shows the month of "today+100"

  @db
  Scenario: Das gewählte Datum ist im Kalender hervorgehoben
    When I open the date picker with the selected date "today+100"
    Then the date "today+100" is highlighted in the date picker
    And exactly one day is highlighted in the date picker

  @db
  Scenario: Ohne gewähltes Datum öffnet der Kalender im aktuellen Monat
    When I open the date picker without a selected date
    Then the date picker shows the month of "today"
    And no day is highlighted in the date picker

  @db
  Scenario: Der Monat in der Anfrage hat Vorrang vor dem gewählten Datum
    When I open the date picker for the month of "today" with the selected date "today+100"
    Then the date picker shows the month of "today"
    And the date "today+100" is not highlighted in the date picker

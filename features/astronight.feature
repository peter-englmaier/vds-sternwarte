Feature: Astronomische Nacht im Antragsformular

  # Nach Wahl von Observatorium und Datum zeigt das Formular Beginn, Ende und
  # Dauer der astronomischen Nacht; fehlen dem Standort gültige Koordinaten,
  # erscheint eine Warnung.
  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name   | site            | longitude | latitude |
      | Hakos  | Hakos, Namibia  | 16.36667  | -23.23333 |
      | Kaputt | Ohne Koordinaten | 16.36667 | -200      |
    When I login in the browser as "joe@test.com" with password "JoePass1!"
    And I open a new Antrag in the browser

  @db
  Scenario: Die astronomische Nacht wird angezeigt
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    Then the astronomical night is shown with a duration

  @db
  Scenario: Warnung bei ungültigen Koordinaten des Standorts
    When I choose the observatory "Kaputt" and the date "today+30" in the browser
    Then the astronomical night shows a warning about the coordinates of "Ohne Koordinaten"

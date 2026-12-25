Feature: Koordinaten in Admin-Ansicht und Ablehnungsseite

  # Gespeichert werden Koordinaten als ra_deg/dec_deg; target_coordinates und
  # ra_h … dec_s sind die alten Spalten, die aus denselben Werten geschrieben werden.
  # Regression: Die Admin-Ansicht bearbeitete nur target_coordinates, ra_deg blieb
  # stehen, und die Ablehnungsseite zeigte target_coordinates statt ra_deg/dec_deg.
  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "LRGB" of 4 filters
    And "joe@test.com" has an Antrag for "Hakos" on "today+5" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    When I login as "admin@test.com" with password "TestAdmin1!"

  @db
  Scenario: Ablehnungsseite zeigt die Koordinaten aus ra_deg/dec_deg
    When I open the reject page of the last Antrag
    Then the response contains "05:35:16.80 -05:23:24.00"

  @db
  Scenario: Admin ändert die Position
    When I change the first row of the last Antrag in the admin view to:
      | target_coordinates       |
      | 05:35:17.30 -05:23:28.00 |
    Then the first row of the last Antrag has the coordinates "05:35:17.30 -05:23:28.00" from "user"

  @db
  Scenario: Admin ändert ein anderes Feld, die Koordinaten bleiben
    When I change the first row of the last Antrag in the admin view to:
      | exposure_count |
      | 12             |
    Then the first row of the last Antrag has the coordinates "05:35:16.80 -05:23:24.00"

  @db
  Scenario: Altzeile ohne ra_deg bekommt beim Bearbeiten Grad aus target_coordinates
    Given the first row of the last Antrag has only the old coordinates "05:35:17.30 -05:23:28.00"
    When I change the first row of the last Antrag in the admin view to:
      | exposure_count |
      | 12             |
    Then the first row of the last Antrag has the coordinates "05:35:17.30 -05:23:28.00" from "user"

  @db
  Scenario: Unlesbare Position wird abgelehnt
    When I change the first row of the last Antrag in the admin view to:
      | target_coordinates |
      | irgendwo           |
    Then the response contains "Position bitte als"
    And the first row of the last Antrag still has ra_deg/dec_deg "05:35:16.80 -05:23:24.00"

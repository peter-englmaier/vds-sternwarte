Feature: Beobachtungsrückmeldung abschließen

  # Der Antragsteller schließt die offene Rückmeldung seines Antrags ab. Dabei
  # werden die Aufnahmezeilen mit Lights-Ordner und Mosaik-Panel gespeichert.
  # Regression: Spalten ohne Formularfeld (ra_deg, dec_deg, coordinate_source)
  # führten beim Abschließen zu einem Fehler 500; Lights-Ordner und Panel wurden
  # nicht gespeichert.
  # Regression: geänderte Koordinaten wurden nicht nach ra_deg/dec_deg übernommen;
  # die Leseansicht zeigte weiter die Koordinaten des Antrags.
  Background:
    Given the following users are registered:
      | name  | firstname | surname | email          | password    | group           |
      | joe   | Joe       | Tester  | joe@test.com   | JoePass1!   | user_group      |
      | paula | Paula     | Power   | paula@test.com | PaulaPass1! | poweruser_group |
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "LRGB" of 4 filters
    And "joe@test.com" has an Antrag for "Hakos" on "today-2" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag is assigned to the poweruser "paula@test.com"
    When I login as "joe@test.com" with password "JoePass1!"
    And I open the orders list

  @db
  Scenario: Rückmeldung mit Lights-Ordner abschließen
    When I complete the feedback of the last Antrag with:
      | lights_path                        |
      | Astro-Aufnahmen Tak 160ED/2026/M42 |
    Then the feedback of the last Antrag is completed
    And the first row of the feedback has "lights_path" "Astro-Aufnahmen Tak 160ED/2026/M42"

  @db
  Scenario: Kopf mit der ID des Originalantrags, beim Ausfüllen "Statistik offen", beim Korrigieren "Korrektur"
    Then the feedback form "fill" shows the id of the last Antrag and "Statistik offen" in the heading
    When I complete the feedback of the last Antrag with:
      | lights_path                        |
      | Astro-Aufnahmen Tak 160ED/2026/M42 |
    Then the feedback form "edit" shows the id of the last Antrag and "Korrektur" in the heading

  @db
  Scenario: Mosaik-Panel wird gespeichert
    When I complete the feedback of the last Antrag with:
      | mosaic | mosaic_panel |
      | y      | 2            |
    Then the feedback of the last Antrag is completed
    And the first row of the feedback has "mosaic_panel" "2"

  @db
  Scenario: Geänderte Koordinaten werden in Grad gespeichert
    When I complete the feedback of the last Antrag with:
      | target_coordinates      | ra_h | ra_m | ra_s | dec_sign | dec_d | dec_m | dec_s |
      | 05:35:17.30 -05:23:28.00 | 5    | 35   | 17.3 | -        | 5     | 23    | 28    |
    Then the feedback of the last Antrag is completed
    And the first row of the feedback has the coordinates "05:35:17.30 -05:23:28.00" from "user"

  @db
  Scenario: Unveränderte Koordinaten bleiben erhalten
    When I complete the feedback of the last Antrag with:
      | lights_path |
      | M42         |
    Then the feedback of the last Antrag is completed
    And the first row of the feedback has the coordinates "05:35:16.80 -05:23:24.00" from "user"

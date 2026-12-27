Feature: Beobachtungsdatenbank

  # Die Beobachtungsdatenbank (/observationlist_complete) listet abgeschlossene
  # Rückmeldungen. Korrigieren (Stift) dürfen der Antragsteller und Admins.
  # Lights-Ordner werden zu Links in die Nextcloud, wenn LIGHTS_BROWSE_URL gesetzt ist.
  Background:
    Given the following users are registered:
      | name  | firstname | surname | email          | password    | group           |
      | joe   | Joe       | Tester  | joe@test.com   | JoePass1!   | user_group      |
      | anna  | Anna      | Andere  | anna@test.com  | AnnaPass1!  | user_group      |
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
    And I complete the feedback of the last Antrag with:
      | lights_path                        |
      | Astro-Aufnahmen Tak 160ED/2026/M42 |

  @db
  Scenario: Die abgeschlossene Rückmeldung erscheint in der Liste
    When I open the observation database
    Then the observation database lists "M 42"

  @db
  Scenario: Die Suche findet das Objekt
    When I search the observation database for "M 42"
    Then the observation database lists "M 42"
    When I search the observation database for "NGC 7000"
    Then the observation database does not list "M 42"

  @db
  Scenario: Die Antrags-ID steht in der Liste und ist durchsuchbar
    When I open the observation database
    Then the observation database shows the id of the last Antrag
    When I search the observation database for the id of the last Antrag with "#{id}"
    Then the observation database shows the id of the last Antrag
    When I search the observation database for the id of the last Antrag with "{id}"
    Then the observation database shows the id of the last Antrag
    When I search the observation database for the id of the last Antrag with "#{id}0"
    Then the observation database does not list "M 42"

  @db
  Scenario Outline: Ein Teil der Antrags-ID genügt für die Suche
    Given the feedback of the last Antrag belongs to the Antrag 4123
    When I search the observation database for "<text>"
    Then the observation database <result> "M 42"

    Examples:
      | text  | result        |
      | 4123  | lists         |
      | 12    | lists         |
      | #41   | lists         |
      | #12   | does not list |

  @db
  Scenario: Der Spaltenfilter grenzt auf die Antrags-ID ein
    When I filter the observation database by the id of the last Antrag
    Then the observation database shows the id of the last Antrag
    When I filter the observation database by the id "abc"
    Then the observation database shows "Keine Beobachtungen für diese Spaltenfilter." without link

  @db
  Scenario: Der Antragsteller darf korrigieren
    When I open the observation database
    Then the observation database offers to correct the last Antrag

  @db
  Scenario: Ein anderer Benutzer darf nicht korrigieren
    When I logout
    And I login as "anna@test.com" with password "AnnaPass1!"
    And I open the observation database
    Then the observation database lists "M 42"
    And the observation database does not offer to correct the last Antrag

  @db
  Scenario: Ein Admin darf korrigieren
    When I logout
    And I login as "admin@test.com" with password "TestAdmin1!"
    And I open the observation database
    Then the observation database offers to correct the last Antrag

  @db
  Scenario: Lights-Ordner als Link in die Nextcloud
    Given the lights browse url is "https://cloud.example/apps/files/?dir=/Lights"
    When I open the observation database
    Then the observation database links "https://cloud.example/apps/files/?dir=/Lights/Astro-Aufnahmen%20Tak%20160ED/2026/M42"

  @db
  Scenario: Ohne Link-Basis bleibt der Lights-Ordner Text
    Given there is no lights browse url
    When I open the observation database
    Then the observation database shows "Astro-Aufnahmen Tak 160ED/2026/M42" without link

Feature: Gliederung von Antragsliste und Archiv

  # /orders zeigt eigene Anträge in den Abschnitten Entwürfe, Einreichungen und
  # Abgelehnt oder ausgefallen; leere Abschnitte fehlen. Anträge mit Rückmeldung stehen
  # nur noch oben bei den Rückmeldungen, nicht doppelt.
  Background:
    Given the following users are registered:
      | name  | firstname | surname | email          | password    | group           |
      | joe   | Joe       | Tester  | joe@test.com   | JoePass1!   | user_group      |
      | paula | Paula     | Power   | paula@test.com | PaulaPass1! | poweruser_group |
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "LRGB" of 4 filters
    When I login as "joe@test.com" with password "JoePass1!"

  @db
  Scenario Outline: Abschnitt nach Status
    Given "joe@test.com" has an Antrag for "Hakos" on "today+30" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag has the status "<status>"
    When I open the orders list
    Then the orders list shows the last Antrag only in the section "<section>"

    Examples:
      | status       | section                    |
      | Entwurf      | Entwürfe                   |
      | Abgeschickt  | Einreichungen              |
      | PU abgelehnt | Einreichungen              |
      | Abgelehnt    | Abgelehnt oder ausgefallen |
      | Ausgefallen  | Abgelehnt oder ausgefallen |

  @db
  Scenario: Antrag mit offener Rückmeldung nur bei den Rückmeldungen
    Given "joe@test.com" has an Antrag for "Hakos" on "today-2" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag is assigned to the poweruser "paula@test.com"
    When I open the orders list
    Then the orders list shows the last Antrag in no section
    And the orders list links the feedback of the last Antrag
    And the orders list offers to copy the last Antrag

  @db
  Scenario: Leseansicht einer Rückmeldung
    Given "joe@test.com" has an Antrag for "Hakos" on "today-2" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag is assigned to the poweruser "paula@test.com"
    When I open the orders list
    Then the read view of the feedback shows "Beobachtungsrückmeldung" and links the last Antrag
    And the read view of the feedback links the form "fill"
    When I complete the feedback of the last Antrag with:
      | lights_path                        |
      | Astro-Aufnahmen Tak 160ED/2026/M42 |
    Then the read view of the feedback shows "Astro-Aufnahmen Tak 160ED/2026/M42" and links the last Antrag
    And the read view of the feedback links the form "edit"
    When I open the observation database
    Then the observation database links the read view of the feedback

  # Archiv: alte Anträge und Anträge mit abgeschlossener Rückmeldung, nur lesbar und als
  # Vorlage nutzbar; Beobachtungen erst, wenn sie dokumentiert sind, dann korrigierbar.
  @db
  Scenario: Alter Entwurf steht nur lesbar im Archiv
    Given "joe@test.com" has an Antrag for "Hakos" on "today-4" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    When I open the orders list
    Then the orders list shows the last Antrag in no section
    When I open the archive of my Antraege
    Then the archive lists the last Antrag and not its observation
    And the archive offers to copy the last Antrag
    And the last Antrag can neither be edited nor deleted

  @db
  Scenario: Entwurf von vor drei Tagen ist noch nicht im Archiv
    Given "joe@test.com" has an Antrag for "Hakos" on "today-3" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    When I open the orders list
    Then the orders list shows the last Antrag only in the section "Entwürfe"
    When I open the archive of my Antraege
    Then the archive lists neither the last Antrag nor its observation

  @db
  Scenario: Beobachtung kommt erst dokumentiert ins Archiv
    Given "joe@test.com" has an Antrag for "Hakos" on "today-10" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag is assigned to the poweruser "paula@test.com"
    When I open the archive of my Antraege
    Then the archive lists neither the last Antrag nor its observation
    When I complete the feedback of the last Antrag with:
      | lights_path                        |
      | Astro-Aufnahmen Tak 160ED/2026/M42 |
    And I open the archive of my Antraege
    Then the archive lists the last Antrag and its observation
    And the archive offers to correct the observation
    And the archive offers to copy the last Antrag

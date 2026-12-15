Feature: Plandatum wird auch beim späteren Abschicken geprüft

  # Bekannter Fehler: Wird ein gespeicherter Antrag wieder geöffnet und
  # abgeschickt, wird das Datum nicht mehr geprüft. Dieses Szenario beschreibt
  # das gewünschte Verhalten und schlägt fehl, solange der Fehler besteht.
  @db @bug
  Scenario: Gespeicherter Antrag kann nicht mit einem Datum in der Vergangenheit abgeschickt werden
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name              | site         |
      | Testobservatorium | Teststandort |
    When I login as "joe@test.com" with password "JoePass1!"
    And I create the following Antraege:
      | date      | type | remark        |
      | today+30  | B    | Nur gespeichert |
    And I reopen the last created Antrag, set the date to "today-10" and submit it
    Then the last Antrag was not submitted
    And the last Antrag still has the date "today+30"

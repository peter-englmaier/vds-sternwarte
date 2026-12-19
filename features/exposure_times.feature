Feature: Zeit je Zeile und Gesamtzeit je Block

  # Anzahl Bilder × Belichtungszeit ergibt die Zeit je Filter; ein Filterset
  # mit mehreren Filtern vervielfacht sie. Unter dem Block steht die Summe.
  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "LRGB" of 4 filters
    When I login in the browser as "joe@test.com" with password "JoePass1!"
    And I open a new Antrag in the browser

  @db
  Scenario: Zeit je Filter, je Zeile und Gesamtzeit des Blocks
    When I choose the observatory "Hakos" and enter 10 images of 90 s in the browser
    Then the row time shows "0:15:00 je Filter" and "4 Filter: 1:00:00"
    And the block total shows "Gesamtzeit: 1:00:00"

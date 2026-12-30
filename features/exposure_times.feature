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

  # Die Gesamtzeit des Antrags wird mit der astronomischen Nacht verglichen:
  # über 90 % gelb, mindestens die ganze Nacht rot; Abschicken bleibt möglich.
  @db
  Scenario Outline: Gesamtzeit des Antrags im Vergleich zur Nacht
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I enter images for <percent> percent of the astronomical night in the browser
    Then the order total is marked as "<level>"
    And the order total shows "<rest>"

    Examples:
      | percent | level  | rest               |
      | 50      | ok     | Restzeit der Nacht |
      | 95      | warn   | Restzeit der Nacht |
      | 120     | danger | Nicht einplanbar   |

  # Alle Teleskope sitzen auf einer Montierung: dasselbe Ziel auf zwei Teleskopen
  # läuft parallel (die längere Zeit zählt), verschiedene Ziele laufen nacheinander.
  @db
  Scenario: Gleiches Ziel auf zwei Teleskopen parallel, verschiedene Ziele nacheinander
    Given the observatory "Hakos" has the telescope "Zweitteleskop" with the filterset "L"
    When I choose the observatory "Hakos" and enter 10 images of 90 s in the browser
    And I type "M 42" into the object field in the browser
    And I copy the active block in the browser
    And I choose the telescope "Zweitteleskop" in block 2 in the browser
    Then the block total of block 2 shows "Gesamtzeit: 0:15:00"
    And the order total shows "Gesamtzeit Antrag: 1:00:00"
    And the order total shows "nacheinander 1:15:00"
    When I type "M 43" into the object field of block 2 in the browser
    Then the order total shows "Gesamtzeit Antrag: 1:15:00"

  # Die Blöcke laufen in der angezeigten Reihenfolge; jedes Objekt nur, solange es über
  # 30° steht. Bei Dec +30° kommt ein Objekt an Hakos (Breite -23°) knapp 4 h über 30°.
  # "culmination" legt die RA passend zum Datum fest, damit die Zeiträume das ganze Jahr
  # über gleich in der Nacht liegen (die kürzeste dauert an Hakos gut 7 h).
  @db
  Scenario: Zwei Objekte gleichzeitig nur kurz über 30°: der zweite Block passt nicht
    Given the catalogue contains for the night of "today+30":
      | name     | long_name | type  | culmination | dec  |
      | Objekt A | A         | Nebel | midnight    | 30.0 |
      | Objekt B | B         | Nebel | midnight    | 30.5 |
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I choose the observatory "Hakos" and enter 30 images of 60 s in the browser
    And I enter the object "Objekt A" in block 1 in the browser
    And I copy the active block in the browser
    And I enter the object "Objekt B" in block 2 in the browser
    Then the schedule of block 1 is marked as "ok"
    And the schedule of block 2 is marked as "danger"
    And the order total shows "Block 2 passt nicht in den Beobachtungszeitraum"
    And the order total shows "Nicht einplanbar"
    And the planned end is the end of the observation window of block 2

  @db
  Scenario: Reihenfolge der Blöcke entscheidet; Verschieben behebt den Konflikt
    Given the catalogue contains for the night of "today+30":
      | name  | long_name | type  | culmination | dec  |
      | Spaet | spät      | Nebel | midnight+2h | 30.0 |
      | Frueh | früh      | Nebel | midnight-2h | 30.0 |
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I choose the observatory "Hakos" and enter 30 images of 60 s in the browser
    And I enter the object "Spaet" in block 1 in the browser
    And I copy the active block in the browser
    And I enter the object "Frueh" in block 2 in the browser
    Then the schedule of block 2 is marked as "missed"
    When I move block 2 up in the browser
    Then the schedule of block 1 is marked as "ok"
    And the schedule of block 2 is marked as "ok"
    And the order total shows "Wartezeit auf Beobachtungszeiträume"

  # Ein kopierter Block (gleiches Ziel, gleiches Teleskop) läuft nach dem Original;
  # vorher zeigten beide Blöcke den Plan der Summe
  @db
  Scenario: Kopierter Block läuft nach dem Original
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I enter images for 60 percent of the astronomical night in the browser
    And I type "NGC 2467" into the object field in the browser
    And I copy the active block in the browser
    Then the schedule of block 1 is marked as "ok"
    And the schedule of block 2 is marked as "danger"
    And block 2 is planned to start when block 1 ends
    And the order total shows "passt nicht in die Nacht"

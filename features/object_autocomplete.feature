Feature: Objektname vervollständigen, Objekttyp und Mosaik-Panel je Block

  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "L"
    And the catalogue contains:
      | name   | long_name                 | type    | ra       | dec      |
      | M 31   | NGC 224, Andromeda Galaxy | Galaxie | 10.68471 | 41.26875 |
      | M 33   | NGC 598, Triangulum       | Galaxie | 23.46208 | 30.66017 |
      | M 1    | NGC 1952, Crab Nebula     | Nebel   | 83.63321 | 22.01447 |
      | Polaris | Nordstern                | Stern   | 37.95456 | 89.26411 |
    When I login in the browser as "joe@test.com" with password "JoePass1!"
    And I open a new Antrag in the browser

  @db
  Scenario: Beim Tippen werden Katalogobjekte vorgeschlagen
    When I type "m3" into the object field in the browser
    Then the object suggestions contain "M 31"
    And the object suggestions contain "M 33"

  @db
  Scenario: Die Auswahl übernimmt Name, Objekttyp und Katalogangaben
    When I type "m3" into the object field in the browser
    And I choose the object suggestion "M 31"
    Then the object field contains "M 31" with the object type "Galaxie"
    And the catalogue info shows "Andromeda Galaxy"

  @db
  Scenario: Exakter Name ohne Auswahl wird beim Verlassen erkannt
    When I type "m1" into the object field in the browser
    And I leave the object field
    Then the object field contains "M 1" with the object type "Nebel"

  @db
  Scenario: Objekttyp und Mosaik-Panel werden für alle Zeilen des Blocks gespeichert
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m3" into the object field in the browser
    And I choose the object suggestion "M 31"
    And I enter the mosaic panel "3" and 10 images of 60 s and save the Antrag
    Then the saved positions have the object "M 31", the object type "Galaxie" and the mosaic panel 3
    And the reloaded Antrag shows the object type "Galaxie" and the mosaic panel "3"

  @db
  # M 1 (Dec +22°) erreicht an Hakos (Breite -23°) bis zu 45° Höhe
  Scenario: Bekannte Koordinaten ergeben den Zeitraum über 30°
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m1" into the object field in the browser
    And I leave the object field
    Then the visibility shows "Über 30°"
    And the visibility shows "höchster Stand in der Nacht"

  # Verschieben mit den Pfeilen rechnet nicht neu; die Anzeige flackerte vorher
  @db
  Scenario: Verschobene Blöcke behalten ihren Zeitraum über 30°
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m1" into the object field in the browser
    And I leave the object field
    Then the visibility shows "Über 30°"
    When I copy the first block
    Then every block shows the visibility "Über 30°"
    When I move the first block down and up while watching the visibility
    Then the visibility did not change

  # Beim Laden sprang die Anzeige: leer, dann "wird berechnet" (eine Zeile), dann das Ergebnis
  @db
  Scenario: Beim Laden eines gespeicherten Antrags springt der Zeitraum über 30° nicht
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m1" into the object field in the browser
    And I leave the object field
    Then the visibility shows "Über 30°"
    When I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    And I reload the Antrag while watching the visibility
    Then the visibility shows "Über 30°"
    And the visibility kept its height and was computed once

  # Polaris (Dec +89°) steht an Hakos immer unter dem Horizont
  @db
  Scenario: Objekt, das am Standort nie 30° erreicht
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "Polaris" into the object field in the browser
    And I leave the object field
    Then the visibility shows "Steht nicht höher als 30°"

  @db
  Scenario: Ohne Observatorium und Datum fordert die Anzeige beides an
    When I type "m3" into the object field in the browser
    And I choose the object suggestion "M 31"
    Then the visibility shows "bitte Observatorium und Datum wählen"

  # Neuladen: der Browser setzt alte Eingaben ohne Ereignisse wieder ein
  @db
  Scenario: Wiederhergestellte Eingaben werden beim Laden abgeglichen
    When the browser restores the observatory "Hakos" and the date "today+30" without events
    Then the date display shows "today+30" and the telescope list is filled

  # Katalogkoordinaten werden auch ohne Haken "Eigene Koordinaten" gespeichert;
  # der Haken bleibt beim Öffnen aus, weil sie zum Katalog passen
  @db
  Scenario: Gespeicherter Antrag zeigt wieder Koordinaten, Sichtbarkeit und Zeiten
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m1" into the object field in the browser
    And I leave the object field
    And I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    Then the saved positions have coordinates starting with "05:34:3" and "+22:00:5"
    And the saved positions have the coordinate source "openngc" and the catalogue coordinates of "M 1"
    When I reload the Antrag in the browser
    Then the coordinate fields show RA "5" h and Dec "+22" degrees
    And "Eigene Koordinaten" is not checked
    And the catalogue info shows "Crab Nebula"
    And the visibility shows "Über 30°"
    And the block total shows "Gesamtzeit: 0:10:00"

  # Eigene Koordinaten (Objekt nicht im Katalog) bleiben erhalten und der Haken gesetzt
  @db
  Scenario: Eigene Koordinaten werden gespeichert und beim Öffnen angehakt
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "Mein Komet" into the object field in the browser
    And I leave the object field
    And I use the own coordinates RA "5:30:0" and Dec "+20:0:0"
    And I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    Then the saved positions have coordinates starting with "05:30:00.00" and "+20:00:00.00"
    And the saved positions have the coordinate parts 5 30 0 "+" 20 0 0
    And the saved positions have the coordinate source "user" and the coordinates 82.5 and 20
    And the saved positions have the object name "Mein Komet"
    When I reload the Antrag in the browser
    Then "Eigene Koordinaten" is checked
    And the object field shows "Mein Komet (*)"
    And the coordinate fields show RA "5" h and Dec "+20" degrees

  # Haken gesetzt, aber nichts geändert: der Server erkennt Katalogkoordinaten,
  # beim nächsten Öffnen ist der Haken wieder weg
  @db
  Scenario: Unveränderte Katalogkoordinaten gelten nicht als eigene
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m1" into the object field in the browser
    And I leave the object field
    And I check "Eigene Koordinaten" without changing the coordinates
    Then the object field shows "M 1"
    When I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    Then the saved positions have the coordinate source "openngc" and the catalogue coordinates of "M 1"
    When I reload the Antrag in the browser
    Then the coordinate fields show RA "5" h and Dec "+22" degrees
    And "Eigene Koordinaten" is not checked
    And the object field shows "M 1"

  # Leicht verschobene Katalogkoordinaten: eigene Koordinaten, die der Poweruser sieht
  @db
  Scenario: Veränderte Katalogkoordinaten gelten als eigene
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "m1" into the object field in the browser
    And I leave the object field
    And I use the own coordinates RA "5:34:40" and Dec "+22:0:52.1"
    Then the object field shows "M 1 (*)"
    When I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    Then the saved positions have the coordinate source "user" and coordinates starting with "05:34:40.00" and "+22:00:52.10"
    And the saved positions have the object name "M 1"
    When I reload the Antrag in the browser
    Then "Eigene Koordinaten" is checked
    And the object field shows "M 1 (*)"
    When I open the saved Antrag in the order view
    Then the order view shows the object "M 1 (*)"
    And the order view shows "Eigene Koordinaten des Antragstellers"

  # Wechsel zu einem Objekt ohne Katalogeintrag: alte Katalogkoordinaten nicht mitspeichern
  @db
  Scenario: Objekt ohne Katalogeintrag ersetzt die Katalogkoordinaten nicht
    When I type "m1" into the object field in the browser
    And I leave the object field
    Then the coordinate fields show RA "5" h and Dec "+22" degrees
    When I type "Unbekanntes Objekt" into the object field in the browser
    And I leave the object field
    Then the coordinate fields are empty

  # Objektname ist Pflicht, Katalogtreffer und Koordinaten nicht
  @db
  Scenario: Antrag ohne Katalogtreffer und ohne Koordinaten wird gespeichert
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "Mein Komet" into the object field in the browser
    And I leave the object field
    Then the catalogue info shows "Koordinaten sind optional"
    When I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    Then the saved positions have the object "Mein Komet" and no coordinates
    When I open the saved Antrag in the order view
    Then the order view shows the object "Mein Komet"

  # Der Server prüft den Objektnamen auch, wenn der Browser es nicht tut
  @db
  Scenario: Antrag ohne Objektnamen wird abgelehnt
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I save the Antrag without object name, bypassing the browser check
    Then the page shows the message "Bitte gib in jedem Block einen Objektnamen an."
    And no Antrag was created

  # Die Koordinaten stehen zusätzlich zerlegt in ra_h … dec_s; das Vorzeichen bleibt
  # auch bei weniger als einem Grad südlicher Deklination erhalten
  @db
  Scenario: Koordinaten werden zusätzlich zerlegt gespeichert
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "Mein Komet" into the object field in the browser
    And I leave the object field
    And I use the own coordinates RA "12:05:30.25" and Dec "-0:30:15.5"
    And I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    Then the saved positions have coordinates starting with "12:05:30.25" and "-00:30:15.50"
    And the saved positions have the coordinate parts 12 5 30.25 "-" 0 30 15.5

  # Ältere, noch nicht migrierte Positionen (ohne ra_deg/dec_deg): das Formular zeigt
  # die Koordinaten aus ra_h … dec_s, nicht nur aus target_coordinates
  @db
  Scenario: Das Formular zeigt die zerlegt gespeicherten Koordinaten
    When I choose the observatory "Hakos" and the date "today+30" in the browser
    And I type "Mein Komet" into the object field in the browser
    And I leave the object field
    And I use the own coordinates RA "5:30:0" and Dec "+20:0:0"
    And I enter the mosaic panel "1" and 10 images of 60 s and save the Antrag
    And only the coordinate parts 7 52 23.43 "-" 26 26 36 remain in the database
    And I reload the Antrag in the browser
    Then "Eigene Koordinaten" is checked
    And the coordinate fields show RA "7" h and Dec "-26" degrees

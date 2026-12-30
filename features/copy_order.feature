Feature: Antrag als Vorlage für einen neuen Antrag kopieren

  # „Als neuen Antrag kopieren“ (Leseansicht) bzw. „Kopieren“ (Antragsliste, Archiv)
  # öffnet die Seite für einen neuen Antrag, gefüllt mit Kopf und Aufnahmezeilen des
  # Antrags. Gespeichert wird wie bei einem neuen Antrag erst mit „Speichern“, dabei
  # wird auch das Datum reserviert; die Kopie beginnt ohne Datum. Eigene Anträge
  # lassen sich immer kopieren, fremde erst, wenn sie kein Entwurf mehr sind; dann
  # mit dem kopierenden Benutzer als Beteiligtem. Der Lights-Ordner wird nie kopiert.
  # Die Anmerkung beginnt mit „Antragskopie von #<ID> vom <Datum>“, damit sie überarbeitet wird.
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
    And "anna@test.com" has an Antrag for "Hakos" on "today-10" with the blocks:
      | telescope    | object   | ra     | dec    | count | seconds |
      | Testteleskop | M 42     | 83.82  | -5.39  | 10    | 90      |
      | Testteleskop | NGC 2467 | 118.16 | -26.39 | 20    | 300     |
    And the last Antrag has the remark "Bitte mit Dithering"
    And the first row of the last Antrag has the lights path "Astro-Aufnahmen/2026/M42"

  @db
  Scenario: Fremder Entwurf lässt sich nicht kopieren
    When I login as "joe@test.com" with password "JoePass1!"
    And I open the read view of the last Antrag
    Then the read view does not offer to copy the last Antrag
    And opening the copy of the last Antrag is forbidden

  @db
  Scenario: Kopie eines fremden eingereichten Antrags mit eigenem Namen als Beteiligtem, nichts gespeichert
    Given the last Antrag is assigned to the poweruser "paula@test.com"
    When I login as "joe@test.com" with password "JoePass1!"
    And I open the read view of the last Antrag
    Then the read view offers to copy the last Antrag
    When I open the copy of the last Antrag
    Then the copy page is a new Antrag without date
    And the copy page shows the objects "M 42" and "NGC 2467"
    And the copy page has the participants "Joe Tester" and does not show "Anna Andere"
    And the copy page has the remark "Antragskopie von #{id} vom {date}: Bitte mit Dithering"
    And the copy page has the poweruser "paula@test.com" selected
    And the copy page does not show "Astro-Aufnahmen/2026/M42"
    And no Antrag was saved

  @db
  Scenario: Kopie eines eigenen Entwurfs mit Kopf
    When I login as "anna@test.com" with password "AnnaPass1!"
    And I open the archive of my Antraege
    Then the archive offers to copy the last Antrag
    When I open the copy of the last Antrag
    Then the copy page is a new Antrag without date
    And the copy page has the remark "Antragskopie von #{id} vom {date}: Bitte mit Dithering"
    And no Antrag was saved

  @db
  Scenario Outline: Hinweis auf den kopierten Antrag in der Anmerkung
    Given the last Antrag has the remark "<remark>"
    When I login as "anna@test.com" with password "AnnaPass1!"
    And I open the copy of the last Antrag
    Then the copy page has the remark "<copied>"

    Examples:
      | remark                       | copied                                                          |
      | \n                           | Antragskopie von #{id} vom {date}                               |
      | Antragskopie von #987: Flats | Antragskopie von #{id} vom {date}: Antragskopie von #987: Flats |

  @db
  Scenario: Kopie mit neuem Datum speichern
    Given the last Antrag is assigned to the poweruser "paula@test.com"
    When I login in the browser as "joe@test.com" with password "JoePass1!"
    And I save the copy of the last Antrag with the date "today+5" in the browser
    Then the saved copy belongs to "joe@test.com", is reserved for "today+5" and has the rows of the last Antrag
    And the saved copy of "joe@test.com" has the poweruser and remark of the last Antrag

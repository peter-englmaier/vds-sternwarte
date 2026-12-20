Feature: Popup mit Antragsdetails an belegten Kalendertagen

  Background:
    Given the following users are registered:
      | name   | firstname | surname | email          | password    | group           |
      | joe    | Joe       | Tester  | joe@test.com   | JoePass1!   | user_group      |
      | powerA | Paula     | Power   | power@test.com | PowerPass1! | poweruser_group |
    And the following observatories exist:
      | name  | site         |
      | Alpha | Teststandort |
      | Rosa  | Teststandort |
    When I login as "joe@test.com" with password "JoePass1!"

  @db
  Scenario: Belegter Tag zeigt Antragsteller, Poweruser, Objekte und Kommentar
    And I create the following Antraege:
      | date     | type | remark        | observatory |
      | today+30 | B    | Mein Kommentar | Alpha      |
    And the last Antrag has the poweruser "power@test.com" and the objects "M31, M42, M31"
    When I open the calendar details of "today+30"
    Then the calendar details show "Joe Tester"
    And the calendar details show "Paula Power"
    And the calendar details show "Objekte: M31, M42"
    And the calendar details show "Mein Kommentar"

  @db
  Scenario: Der Kalender lädt die Details nur für belegte Tage
    And I create the following Antraege:
      | date     | type | remark | observatory |
      | today+30 | B    | x      | Alpha       |
    When I open the calendar for the month of "today+30"
    Then the calendar offers details for "today+30"
    And the calendar offers details for exactly 1 day

  @db
  Scenario: Ohne Filter zeigt der Tag alle Observatorien
    And I create the following Antraege:
      | date     | type | remark  | observatory |
      | today+30 | B    | Alpha 1 | Alpha       |
      | today+30 | B    | Rosa 1  | Rosa        |
    When I open the calendar details of "today+30" for all observatories
    Then the calendar details show "Alpha 1"
    And the calendar details show "Rosa 1"

  @db
  Scenario: Ein freier Tag hat keine Details
    When I open the calendar details of "today+30"
    Then the calendar details show "Keine Details gefunden."

  @db
  Scenario: Ein ungültiges Datum wird abgelehnt
    When I open the calendar details of "kein-datum"
    Then the calendar details request is rejected

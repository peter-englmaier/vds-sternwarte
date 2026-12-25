Feature: Ausfall einer Beobachtung durch den PowerUser melden

  # Nur ein PowerUser meldet eine Beobachtung als ausgefallen, und zwar für jeden
  # Antrag, bei dem er als PowerUser eingetragen ist, nicht nur für eigene Anträge.
  # Die offene Rückmeldung entsteht beim Aufruf der Antragsliste (/orders).
  Background:
    Given the following users are registered:
      | name  | firstname | surname | email          | password    | group           |
      | joe   | Joe       | Tester  | joe@test.com   | JoePass1!   | user_group      |
      | paula | Paula     | Power   | paula@test.com | PaulaPass1! | poweruser_group |
      | peter | Peter     | Andere  | peter@test.com | PeterPass1! | poweruser_group |
    # PowerUser brauchen für die Antragsliste auch die Rolle user
    And "paula@test.com" is also in the group "user_group"
    And "peter@test.com" is also in the group "user_group"
    And the following observatories exist:
      | name  | site           | longitude | latitude  |
      | Hakos | Hakos, Namibia | 16.36667  | -23.23333 |
    And the observatory "Hakos" has the telescope "Testteleskop" with the filterset "LRGB" of 4 filters
    And "joe@test.com" has an Antrag for "Hakos" on "today-2" with the blocks:
      | telescope    | object | ra    | dec   | count | seconds |
      | Testteleskop | M 42   | 83.82 | -5.39 | 10    | 90      |
    And the last Antrag is assigned to the poweruser "paula@test.com"

  @db
  Scenario: Der eingetragene PowerUser meldet den Antrag eines anderen als ausgefallen
    When I login as "paula@test.com" with password "PaulaPass1!"
    And I open the orders list
    Then the orders list offers to report the last Antrag as failed
    When I report the last Antrag as failed because of "weather"
    Then the feedback of the last Antrag is documented as "Beobachtung ausgefallen: Schlechtes Wetter."
    # Regression: ra_deg/dec_deg blieben stehen, die Zeile „Ausgefallen“ zeigte alte Koordinaten
    And the first row of the feedback has no coordinates

  @db
  Scenario: Der Antragsteller ohne PowerUser-Rolle kann keinen Ausfall melden
    When I login as "joe@test.com" with password "JoePass1!"
    And I open the orders list
    Then the orders list does not offer to report the last Antrag as failed

  @db
  Scenario: Ein anderer PowerUser sieht die Rückmeldung nicht
    When I login as "paula@test.com" with password "PaulaPass1!"
    And I open the orders list
    And I logout
    And I login as "peter@test.com" with password "PeterPass1!"
    And I open the orders list
    Then the orders list does not offer to report the last Antrag as failed

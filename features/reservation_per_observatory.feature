Feature: Reservierungen gelten je Observatorium

  # Regression #244: Dieselbe Nacht kann an verschiedenen Observatorien
  # reserviert werden, an einem Observatorium aber nur einmal.
  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name  | site         |
      | Alpha | Teststandort |
      | Rosa  | Teststandort |
    When I login as "joe@test.com" with password "JoePass1!"

  @db
  Scenario: Gleiche Nacht an verschiedenen Observatorien
    And I create the following Antraege:
      | date     | type | remark  | observatory |
      | today+30 | B    | Alpha 1 | Alpha       |
      | today+30 | B    | Rosa 1  | Rosa        |
    Then the observatory_reservation table has these reservations per observatory:
      | date     | observatory | count |
      | today+30 | Alpha       | 1     |
      | today+30 | Rosa        | 1     |

  @db
  Scenario: Gleiche Nacht am selben Observatorium ist nur einmal reservierbar
    And I create the following Antraege:
      | date     | type | remark  | observatory |
      | today+30 | B    | Alpha 1 | Alpha       |
      | today+30 | B    | Alpha 2 | Alpha       |
    Then the observatory_reservation table has these reservations per observatory:
      | date     | observatory | count |
      | today+30 | Alpha       | 1     |
      | today+30 | Rosa        | 0     |

Feature: Approver weist einem Antrag einen Poweruser zu

  Background:
    Given the following users are registered:
      | name      | firstname | surname | email             | password    | group           |
      | joe       | Joe       | Tester  | joe@test.com      | JoePass1!   | user_group      |
      | approverA |           |         | approver@test.com | ApprPass1!  | approver_group  |
      | powerA    |           |         | power@test.com    | PowerPass1! | poweruser_group |
    And the following observatories exist:
      | name              | site         |
      | Testobservatorium | Teststandort |

  @db
  Scenario: Ein Benutzer ohne Rolle poweruser kann nicht zugewiesen werden
    When I login as "joe@test.com" with password "JoePass1!"
    And I create the following Antraege:
      | date      | type | remark   |
      | today+30  | B    | Zuweisung |
    And I submit the last created Antrag
    And I logout
    And I login as "approver@test.com" with password "ApprPass1!"
    And the approver assigns "joe@test.com" as poweruser to the last Antrag
    Then the last Antrag has no poweruser assigned
    And the last Antrag has the status "Abgeschickt"

  @db
  Scenario: Ein Entwurf kann nicht einem Poweruser zugewiesen werden
    When I login as "joe@test.com" with password "JoePass1!"
    And I create the following Antraege:
      | date      | type | remark   |
      | today+30  | B    | Zuweisung |
    And I logout
    And I login as "approver@test.com" with password "ApprPass1!"
    And the approver assigns "power@test.com" as poweruser to the last Antrag
    Then the last Antrag has no poweruser assigned
    And the last Antrag has the status "Entwurf"

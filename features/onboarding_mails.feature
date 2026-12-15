Feature: Mails beim Onboarding

  @db
  Scenario: Registrierung sendet Willkommensmail an den neuen Benutzer
    Given outgoing mails are captured
    When I register user "newbie" with password "TestPass1"
    Then I am redirected to login
    And a mail with subject "Willkommen im Antragsystem der VdS Remotesternwarten" was sent to "newbie@example.com"
    And the mail to "newbie@example.com" contains "du hast dich im Antragsystem der VdS Remotesternwarten registriert"

  @db
  Scenario: Registrierung benachrichtigt alle Approver
    Given the following users are registered:
      | name      | email              | password   | group          |
      | approverA | apprA@test.com     | ApprPass1! | approver_group |
      | approverB | apprB@test.com     | ApprPass1! | approver_group |
      | joe       | joe@test.com       | JoePass1!  | user_group     |
    And outgoing mails are captured
    When I register user "newbie" with password "TestPass1"
    Then I am redirected to login
    And a mail with subject "Ein neuer User Test User hat sich registriert" was sent to "apprA@test.com"
    And a mail with subject "Ein neuer User Test User hat sich registriert" was sent to "apprB@test.com"
    And the mail to "apprA@test.com" contains "newbie@example.com"
    And no mail was sent to "joe@test.com"

  @db
  Scenario: Ohne Approver geht nur die Willkommensmail raus
    Given outgoing mails are captured
    When I register user "newbie" with password "TestPass1"
    Then exactly 1 mail was sent

  @db
  Scenario: Fehlgeschlagene Registrierung sendet keine Mail
    Given the following users are registered:
      | name   | email              | password  |
      | newbie | newbie@example.com | TestPass1 |
    And outgoing mails are captured
    When I register user "newbie" with password "TestPass1"
    Then no mail was sent

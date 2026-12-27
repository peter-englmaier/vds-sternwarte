Feature: Länge der Anmerkungen wird vor dem Speichern geprüft

  # Die Spalte fasst 2000 Zeichen; PostgreSQL lehnt längere Texte ab. Beim Kopieren eines
  # Antrags kann der Hinweis "Antragskopie von #..." die Grenze überschreiten.
  Background:
    Given the following users are registered:
      | name | firstname | surname | email        | password  | group      |
      | joe  | Joe       | Tester  | joe@test.com | JoePass1! | user_group |
    And the following observatories exist:
      | name              | site         |
      | Testobservatorium | Teststandort |
    When I login as "joe@test.com" with password "JoePass1!"

  @db
  Scenario: Neuer Antrag mit zu langer Anmerkung wird nicht gespeichert
    When I save a new Antrag with a remark of 2001 characters
    Then the Antrag form is shown again with the hint that 2001 characters are too long
    And no Antrag was created

  @db
  Scenario: Neuer Antrag mit genau 2000 Zeichen wird gespeichert
    When I save a new Antrag with a remark of 2000 characters
    Then the last Antrag has a remark of 2000 characters

  @db
  Scenario: Gespeicherter Antrag behält seine Anmerkung, die Eingaben bleiben im Formular
    When I save a new Antrag with a remark of 10 characters
    And I change the remark of the last Antrag to 2001 characters
    Then the Antrag form is shown again with the hint that 2001 characters are too long
    And the last Antrag has a remark of 10 characters

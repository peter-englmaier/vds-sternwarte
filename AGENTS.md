# AGENTS.md

Hinweise für KI-Agenten (und Menschen), die an diesem Repository arbeiten. Ausführliche
Anleitungen stehen in [README.md](README.md) und [docs/](docs/); diese Datei fasst die
Konventionen zusammen.

## Projekt

Flask-Webapp für die VdS-Remotesternwarte(n): Beobachtungsanträge, Genehmigung, Poweruser,
Kalender, Rückmeldungen, Mails. Sprache der Oberfläche, Kommentare und Docstrings: **Deutsch**.

- Python **3.14**, Abhängigkeiten in `requirements.txt` (Produktion: `requirements-prod.txt`)
- Datenbank: lokal SQLite (`config.json-dist`), Produktion (Docker) **PostgreSQL**. Code darf
  nichts SQLite-Spezifisches voraussetzen.
- Konfiguration: `config.json` (nicht eingecheckt), Vorlage `config.json-dist`. Neue
  Einstellungen immer in `config.json-dist` mit Beispielwert eintragen und in
  `webapp/config.py` einlesen.
- Hintergrundjobs: Celery mit Redis (`make_celery.py`)

## Befehle

```bash
source venv/bin/activate
python init-db.py                     # leere lokale DB anlegen
python app.py                         # Entwicklungsserver, http://localhost:5000
celery -A make_celery worker -l info  # Celery-Worker (braucht Redis)
flask --app app.py routes             # alle Routes mit Endpunkt
flask db upgrade                      # DB auf aktuellen Stand
flask db migrate -m "Beschreibung"    # Migration nach Modelländerung erzeugen
behave                                # Regressionstests (Selenium, headless Chrome)
python docs/dungeon_keeper.py > docs/dungeon-map.md   # Dungeon Map neu erzeugen
```

`behave` startet selbst einen Testserver auf Port 5123 mit In-Memory-SQLite
(`features/environment.py`). Chrome muss installiert sein.

## Struktur

```
webapp/
├── __init__.py        create_app(), Registrierung der Blueprints
├── config.py          liest config.json
├── model/db/          SQLAlchemy-Modelle
├── main/  orders/  users/  posts/  inout/  errors/   Blueprints
│   ├── routes/ bzw. routes.py
│   └── templates/
├── templates/         gemeinsame Templates (layout.html)
└── static/
migrations/            Alembic-Schemamigrationen
datamigrations/        einmalige Datenmigrationen (python -m datamigrations …)
features/              behave-Tests
docs/                  Doku, Dungeon Map
obsolete/              alter Code, nicht mehr verwenden oder importieren
```

## Routes und Templates

Verbindlich ist [docs/routing.md](docs/routing.md), Abschnitt „Regeln“. Kurzfassung:

- Ein Route-Modul pro Seite bzw. Template; Modul und Template heißen möglichst gleich.
- Routes und ihre Templates liegen im selben Blueprint.
- Kein Modul heißt wie sein Blueprint (`orders.py` in `orders/routes/`).
- Neue Route-Module in `routes/__init__.py` importieren, sonst existieren ihre URLs nicht.
- Jedes Route-Modul listet im Modul-Docstring seine Routes (`Routes::`-Tabelle).
- URLs nur über `url_for()`, nie von Hand. View-Funktionen umbenennen ändert den Endpunkt.
- Decorator-Reihenfolge: `@….route`, dann `@login_required`, dann `@role_required(...)`.
  Eigentümer und Status prüft die Funktion selbst.
- Logik, die mehrere Routes brauchen, gehört in ein Service-Modul (z. B.
  `orders/orderservices.py`); Route-Module importieren nicht voneinander.
- Nach erfolgreichem POST immer umleiten (Post/Redirect/Get).
- Fast gleiche Templates nicht kopieren, sondern parametrisieren (Jinja).
- Template-Namen projektweit eindeutig halten (gemeinsamer Namensraum aller Blueprints).
- Nach Änderungen an Routes oder Templates die [Dungeon Map](docs/dungeon-map.md) neu
  erzeugen. Sie wird nie von Hand bearbeitet.

## Eingaben und Sicherheit

- `request.args.get()` immer mit `default` und `type`. Werte mit Wertebereich oder fester
  Auswahl über eine Klasse `Valid…` prüfen (Beispiele: `ValidUserPrefKey` in
  `orders/routes/api.py`, `ValidHTMLId` in `orders/routes/calendar.py`).
- CSRF ist aktiv: Formulare brauchen `csrf_token()` bzw. `form.hidden_tag()`, `fetch()` den
  Header `X-CSRFToken`.
- Benutzer sehen nie Exception-Texte oder Tracebacks. Stattdessen `error_reference()` aus
  `orders/orderservices.py` erzeugen, mit `log.exception("[%s] …", reference)` loggen und
  dem Benutzer nur die Referenz zeigen.
- Keine Passwörter, Tokens oder vollständigen personenbezogenen Daten loggen.
- Rollen: Konstanten `USER_ROLE_*` in `orders/constants.py`, nie als freie Strings verteilen.
  Gleiches gilt für Antragsstatus (`ORDER_STATUS_*`).

## Code-Stil

- Jede neue Funktion (auch verschachtelte) bekommt einen Docstring, jedes neue Jinja-Makro
  einen `{# … #}`-Kommentar darüber. Kommentare auf Deutsch.
- Docstring-Format ist noch nicht abgestimmt (bisher Sphinx `:param:`/`:return:`, NumPy-Stil
  vorgeschlagen). Im bestehenden Modul den dort verwendeten Stil beibehalten.
- Explizite Imports, kein `from … import *`.
- Logging über `logging.getLogger(__name__)`, kein `print()` in `webapp/`.
- Mails und andere langsame Arbeit als Celery-Task (`@shared_task`), nur IDs übergeben.
  Verschobene Tasks behalten ihren alten Namen über `@shared_task(name=...)`.
- Styling mit Bootstrap-Klassen statt `style=`-Attributen.
- Im Code nichts aus `obsolete/` verwenden.

## Datenbank

- Modelländerungen immer mit Alembic-Migration (`flask db migrate`) im selben Commit.
- Schemaänderungen vorher mit dem Maintainer (Peter) abstimmen, damit keine parallelen
  Migrationen entstehen.
- Datenmigrationen gehören nach `datamigrations/`, nicht in Alembic-Skripte.

## Tests

- Fehlerbehebungen bekommen nach Möglichkeit einen behave-Regressionstest
  (`features/*.feature`, Schritte in `features/steps/`).
- Vor einem Commit `behave` ausführen; alle Szenarien müssen grün sein.

## Git und Pull Requests

- Arbeit in eigenen Branches (`feature/…`, `fix/…`) im Fork, PR gegen
  `peter-englmaier/vds-sternwarte` `main`.
- Aktualisieren mit `git pull --rebase`, Korrekturen am PR mit
  `git push --force-with-lease`.
- Commit-Nachrichten: kurze Zusammenfassung; mit Issue-Bezug `fixes #123: …` bzw.
  `refs #123: …`.
- Ein Thema pro PR; Umbenennungen und Aufräumarbeiten in eigene PRs.
- KI-erstellte Issues und PRs kennzeichnen (Label `AI-content`, Vorlagen in
  `.github/ISSUE_TEMPLATE/ki-*.md`). Ein Mensch muss den Inhalt geprüft haben.

## Für Agenten

- Nicht committen, pushen oder PRs anlegen ohne ausdrückliche Aufforderung.
- `config.json`, `instance/` und lokale Datenbanken nie verändern oder einchecken.

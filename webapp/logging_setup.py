"""Zentrales Logging der Webapp.

Alle Logger schreiben über einen gemeinsamen Handler nach stdout (im Docker-Betrieb
also in `docker logs`), in einem Format wie das Zugriffsprotokoll. Level und Logger-Name
stehen in eckigen Klammern; das Level ist auf feste Breite aufgefüllt, damit die
Logger-Namen untereinander stehen:

    [17/Dec/2026 10:12:03] [INFO]     [webapp.orders.mails] Mail an ... versendet
    [17/Dec/2026 10:12:04] [ERROR]    [webapp.orders] Antrag 42 konnte nicht gespeichert werden

Konfiguration (config.json oder Umgebung mit Präfix FLASK_):

    LOG_LEVEL   Standard-Level für alle Logger (DEBUG, INFO oder ERROR; Standard INFO).
    LOG_LEVELS  Level je Komponente, überschreibt LOG_LEVEL. Schlüssel ist der Name des
                Loggers; ein Eintrag gilt auch für alle Logger darunter, z. B.
                {"webapp.orders": "DEBUG", "sqlalchemy.engine": "INFO", "werkzeug": "ERROR"}
                In der Umgebung als JSON: FLASK_LOG_LEVELS='{"webapp.orders": "DEBUG"}'

Log-Level:

    DEBUG   Details für die Entwicklung, z. B. Cache-Treffer, übersprungene Datensätze.
    INFO    Normale, relevante Ereignisse, z. B. Start, Antrag genehmigt, Mail versendet,
            auch Auffälliges, das abgefangen wurde (ungültiger Konfigurationswert).
    ERROR   Ein Vorgang ist fehlgeschlagen; in except-Blöcken log.exception(...) verwenden.

Der Code der Webapp verwendet nur diese drei Level. Bibliotheken melden auch WARNING und
CRITICAL: WARNING erscheint ab INFO und wird bei ERROR ausgeblendet, CRITICAL erscheint immer.

In den Modulen der Webapp den Logger mit logging.getLogger(__name__) holen; die Namen
beginnen dann mit "webapp." und lassen sich über LOG_LEVELS einzeln steuern. Meldungen mit
Platzhaltern schreiben (log.info("Antrag %s", id)), keine Passwörter oder Tokens loggen.
"""
import logging
import sys
import time

from flask.logging import default_handler

DEFAULT_LEVEL = 'INFO'
LEVELS = ('DEBUG', 'INFO', 'ERROR')  # erlaubte Werte für LOG_LEVEL und LOG_LEVELS

# Breite der Level-Spalte: das längste Level der Standardbibliothek in Klammern, '[CRITICAL]'
_LEVEL_WIDTH = len('[CRITICAL]')

_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
           'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')

log = logging.getLogger(__name__)


class AccessLogFormatter(logging.Formatter):
    """Format '[17/Dec/2026 10:12:03] [INFO]     [logger] Meldung', Zeitstempel wie im Zugriffsprotokoll.

    Das Level in Klammern wird auf _LEVEL_WIDTH aufgefüllt, auch für WARNING und CRITICAL aus
    Bibliotheken. Monatsnamen fest englisch, unabhängig von der Locale. Tracebacks hängt
    logging.Formatter an.
    """

    def __init__(self):
        super().__init__('[%(asctime)s] %(level_tag)s [%(name)s] %(message)s')

    def format(self, record):
        record.level_tag = f'[{record.levelname}]'.ljust(_LEVEL_WIDTH)
        return super().format(record)

    def formatTime(self, record, datefmt=None):
        t = time.localtime(record.created)
        return (f'{t.tm_mday:02d}/{_MONTHS[t.tm_mon - 1]}/{t.tm_year:04d} '
                f'{t.tm_hour:02d}:{t.tm_min:02d}:{t.tm_sec:02d}')


def parse_level(value, setting):
    """Level-Namen (Groß-/Kleinschreibung egal) in ein Log-Level übersetzen.

    Gibt None zurück, wenn der Wert ungültig ist; setting ist der Name der Einstellung für die Fehlermeldung.
    """
    text = str(value or '').strip().upper()
    if text in LEVELS:
        return getattr(logging, text)
    log.error('%s hat den ungültigen Wert %r (erlaubt: %s)', setting, value, ', '.join(LEVELS))
    return None


def _install_handler(root):
    """Den gemeinsamen stdout-Handler einmalig am Root-Logger anbringen (create_app() läuft mehrfach)."""
    if any(getattr(handler, '_webapp_handler', False) for handler in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(AccessLogFormatter())
    handler._webapp_handler = True
    root.addHandler(handler)


def setup_logging(app):
    """Logging für die App einrichten: ein Handler nach stdout, Level aus LOG_LEVEL und LOG_LEVELS."""
    root = logging.getLogger()
    _install_handler(root)

    # Flasks eigenen Handler entfernen (sonst doppelte Ausgabe) und das Level, das Flask im
    # Debug-Modus setzt, zurücknehmen: es gilt LOG_LEVEL, außer LOG_LEVELS sagt etwas anderes.
    app.logger.removeHandler(default_handler)
    app.logger.setLevel(logging.NOTSET)

    level = parse_level(app.config.get('LOG_LEVEL') or DEFAULT_LEVEL, 'LOG_LEVEL')
    root.setLevel(level if level is not None else getattr(logging, DEFAULT_LEVEL))

    overrides = app.config.get('LOG_LEVELS') or {}
    if not isinstance(overrides, dict):
        log.error('LOG_LEVELS muss ein Objekt {"Logger": "Level"} sein, ist aber %r', overrides)
        overrides = {}
    for name, value in overrides.items():
        component_level = parse_level(value, f'LOG_LEVELS[{name!r}]')
        if component_level is not None:
            logging.getLogger(name).setLevel(component_level)

# features/environment.py
webserver_port = 5123 # use this port for the test web server

from behave import fixture, use_fixture

import http.client
import logging
import os
import threading
from wsgiref import simple_server
from wsgiref.simple_server import WSGIRequestHandler

# ---------------------------------------------------------------------------
# Selenium browser setup
# ---------------------------------------------------------------------------
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
chrome_options = Options()
chrome_options.add_argument("--headless")
chrome_options.add_argument("--window-size=1920,1080")
chrome_options.add_argument('--no-proxy-server')
chrome_options.add_argument("--proxy-server='direct://'")
chrome_options.add_argument("--proxy-bypass-list=*")

# ---------------------------------------------------------------------------
# Flask test-client config
# ---------------------------------------------------------------------------
class TestConfig:
    SECRET_KEY = 'test-secret-key-for-behave'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    TESTING = True
    MAIL_SERVER = 'localhost'
    MAIL_PORT = 25
    MAIL_USE_TLS = False
    MAIL_USE_SSL = False
    MAIL_USERNAME = None
    MAIL_PASSWORD = None
    MAIL_REPLYTO = None
    MAIL_DEBUG = False
    CELERY_BROKER_URL = 'memory://'
    CELERY_RESULT_BACKEND = 'cache+memory://'
    RESERVATION_MAXTIME_MINUTES = 60
    RESERVATION_TIME_MINUTES = 30
    # Admin user created by setup_users(). Password must satisfy:
    # length >3, >8 chars, upper + lower + digit.
    ADMIN_USER = 'testadmin'
    ADMIN_EMAIL = 'admin@test.com'
    ADMIN_PASSWORD = 'TestAdmin1!'
    ALLOW_WEAK_PASSWORDS = False
    PROFILE_PICTURE_MAX_BYTES = 10 * 1024 * 1024
    PROFILE_PICTURE_MAX_PIXELS = 50_000_000


# ---------------------------------------------------------------------------
# Szenarien voneinander trennen
# ---------------------------------------------------------------------------
# Die In-Memory-DB nutzt eine einzige Verbindung für Testcode und Webserver.
# Hintergrund-Requests (fetch) der Seite des vorigen Szenarios dürfen daher
# nicht mehr laufen, während after_scenario/before_scenario die Tabellen
# löschen und neu anlegen; sonst rollt ihr Teardown die Daten des nächsten
# Szenarios zurück (ObjectDeletedError) oder sie lesen gelöschte Tabellen.
#
# Laufende Requests zu zählen reicht nicht: Der Testserver nimmt immer nur eine
# Verbindung an, weitere warten unsichtbar in der Warteschlange des Sockets.
# Deshalb wird zwischen den Szenarien erst gesperrt (neue Requests bekommen 503)
# und dann ein eigener Request ans Ende der Schlange gestellt. Ist er beantwortet,
# sind alle früheren fertig. Das setzt voraus, dass der Server die Requests
# nacheinander bearbeitet (kein ThreadingMixIn).
#
# Zum Vergleich mit dem Verhalten ohne Trennung schaltet BEHAVE_SKIP_IDLE_WAIT=1
# beides ab.
log = logging.getLogger(__name__)
IDLE_TIMEOUT = 5  # Sekunden
IDLE_PATH = '/__idle__'  # beantwortet ScenarioGate selbst, ohne App und DB
SKIP_IDLE_WAIT = os.environ.get('BEHAVE_SKIP_IDLE_WAIT', '') not in ('', '0')


class ScenarioGate:
    """WSGI-Middleware: hält Requests zwischen den Szenarien von App und DB fern."""

    def __init__(self, app):
        """
        Parameters
        ----------
        app : callable
            Die eigentliche WSGI-Anwendung.
        """
        self.app = app
        self.closed = False

    def __call__(self, environ, start_response):
        """Request an die App weiterreichen, bei geschlossener Sperre mit 503 abweisen."""
        if environ.get('PATH_INFO') == IDLE_PATH:
            start_response('204 No Content', [])
            return []
        if self.closed:
            start_response('503 Service Unavailable', [('Content-Length', '0')])
            return []
        # vollständig einsammeln: große statische Dateien gehen so in einem Stück
        # hinaus statt in vielen kleinen, die Seite lädt schneller und gleichmäßiger
        result = self.app(environ, start_response)
        try:
            return list(result)
        finally:
            if hasattr(result, 'close'):
                result.close()

    def open(self):
        """Requests wieder an die App durchlassen."""
        self.closed = False

    def close_and_drain(self, timeout=IDLE_TIMEOUT):
        """Sperren und warten, bis alle vorher begonnenen Requests fertig sind.

        Parameters
        ----------
        timeout : float
            Höchste Wartezeit in Sekunden.

        Returns
        -------
        bool
            False, wenn der Server nicht rechtzeitig fertig wurde.
        """
        self.closed = True
        connection = http.client.HTTPConnection('localhost', webserver_port, timeout=timeout)
        try:
            connection.request('GET', IDLE_PATH)
            return connection.getresponse().status == 204
        except (OSError, http.client.HTTPException):
            log.warning('Testserver antwortet nicht auf %s', IDLE_PATH, exc_info=True)
            return False
        finally:
            connection.close()


class BehaveServer(simple_server.WSGIServer):
    """Testserver mit längerer Warteschlange.

    Der Standard sind 5 wartende Verbindungen. Chrome öffnet beim Laden einer Seite
    mehr; überzählige gehen verloren, und der Seite fehlt dann z. B. ein Skript.
    """
    request_queue_size = 128


def settle_browser(context):
    """Seite verlassen, Server sperren und leerlaufen lassen, dann Cookies löschen.

    about:blank beendet Timer und offene fetch-Aufrufe der Seite. Die Cookies werden
    erst nach dem Leerlaufen gelöscht, damit die Antwort eines späten Requests das
    Session-Cookie nicht wieder setzt. Das geht über das DevTools-Protokoll, weil
    delete_all_cookies() auf about:blank die Cookies von localhost nicht erreicht.

    Wird der Server nicht fertig, bricht der Testlauf ab: Weitere Szenarien würden
    sonst sporadisch an fremden Stellen scheitern.
    """
    if SKIP_IDLE_WAIT:
        return
    try:
        context.driver.get('about:blank')
    except Exception:
        log.warning('Browser konnte about:blank nicht laden', exc_info=True)
    if not context.gate.close_and_drain():
        context.abort(f'Testserver ist nach {IDLE_TIMEOUT} s noch beschäftigt')
    try:
        context.driver.execute_cdp_cmd('Network.clearBrowserCookies', {})
    except Exception:
        log.warning('Cookies konnten nicht gelöscht werden', exc_info=True)


# ---------------------------------------------------------------------------
# Startup web server on port 5123 with in-memory db and browser
# ---------------------------------------------------------------------------
def before_all(context):
    context.driver = webdriver.Chrome(options=chrome_options)
    context.driver.implicitly_wait(1) # Always wait up to this amount of seconds when searching an element
    context.app_config = TestConfig()

    # Flask test app — created ONCE to avoid duplicate blueprint registration
    # (Flask-Admin's module-level Admin() singleton accumulates views on each
    # create_app() call, causing "already registered" errors on the second call).
    from webapp import create_app, db as _db
    context._flask_app = create_app(TestConfig)
    context._flask_db = _db
    # start server
    context.server = BehaveServer(("localhost", webserver_port), WSGIRequestHandler)
    context.gate = ScenarioGate(context._flask_app)
    context.server.set_app(context.gate)
    context.pa_app = threading.Thread(target=context.server.serve_forever)
    context.pa_app.start()


def after_all(context):
    try:
        context.driver.quit()
    except Exception:
        pass
    context.server.shutdown()
    context.pa_app.join()

def before_scenario(context, scenario):
    context._flask_app.config['ALLOW_WEAK_PASSWORDS'] = context.app_config.ALLOW_WEAK_PASSWORDS
    # Push an app context that stays alive for the whole scenario so that
    # step code can use db.session directly without extra context managers.
    context._app_ctx = context._flask_app.app_context()
    context._app_ctx.push()
    context._flask_db.create_all()
    # Populate roles and groups (user_group, admin_group, etc.) so
    # fixture steps can assign users to groups.
    from webapp.users.setup_users import setup_users
    setup_users()
    context.client = context._flask_app.test_client()
    # Tabellen und Rollen stehen: ab jetzt darf der Browser wieder an die App
    context.gate.open()


def after_scenario(context, scenario):
    settle_browser(context)
    context._flask_db.session.remove()
    context._flask_db.drop_all()
    context._app_ctx.pop()

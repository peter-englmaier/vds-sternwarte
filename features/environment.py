# features/environment.py
webserver_port = 5123 # use this port for the test web server

from behave import fixture, use_fixture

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
# Laufende Requests zählen
# ---------------------------------------------------------------------------
# Die In-Memory-DB nutzt eine einzige Verbindung für Testcode und Webserver.
# Hintergrund-Requests (fetch) der Seite des vorigen Szenarios dürfen daher
# nicht mehr laufen, während after_scenario/before_scenario die Tabellen
# löschen und neu anlegen; sonst rollt ihr Teardown die Daten des nächsten
# Szenarios zurück (ObjectDeletedError) oder sie lesen gelöschte Tabellen.
#
# Zum Vergleich mit dem alten Verhalten schaltet BEHAVE_SKIP_IDLE_WAIT=1 das
# Warten auf Ruhe ab.
log = logging.getLogger(__name__)
IDLE_TIMEOUT = 5  # Sekunden
SKIP_IDLE_WAIT = os.environ.get('BEHAVE_SKIP_IDLE_WAIT', '') not in ('', '0')


class InFlight:
    """WSGI-Middleware: zählt laufende Requests, damit die Tests auf Ruhe warten können."""

    def __init__(self, app):
        """
        Parameters
        ----------
        app : callable
            Die eigentliche WSGI-Anwendung.
        """
        self.app = app
        self.count = 0
        self.cond = threading.Condition()

    def __call__(self, environ, start_response):
        """Request zählen, weiterreichen und erst nach vollständiger Antwort austragen."""
        with self.cond:
            self.count += 1
        try:
            result = self.app(environ, start_response)
            try:
                return list(result)
            finally:
                if hasattr(result, 'close'):
                    result.close()
        finally:
            with self.cond:
                self.count -= 1
                self.cond.notify_all()

    def wait_idle(self, timeout=IDLE_TIMEOUT):
        """Warten, bis kein Request mehr läuft.

        Returns
        -------
        bool
            False, wenn nach ``timeout`` Sekunden noch Requests laufen.
        """
        with self.cond:
            return self.cond.wait_for(lambda: self.count == 0, timeout)


def settle_browser(context):
    """Seite verlassen und warten, bis der Server keine Requests mehr bearbeitet.

    about:blank beendet Timer und offene fetch-Aufrufe der Seite, sodass keine
    neuen Requests nachkommen; danach werden die bereits laufenden abgewartet.
    Die Cookies werden vorher gelöscht, solange die Seite noch auf localhost
    steht: Auf about:blank würde delete_all_cookies() sie nicht mehr erreichen
    und das Login des Szenarios bliebe für das nächste bestehen.
    """
    if SKIP_IDLE_WAIT:
        return
    try:
        context.driver.delete_all_cookies()
        context.driver.get('about:blank')
    except Exception:
        log.warning('Browser konnte about:blank nicht laden', exc_info=True)
    if not context.inflight.wait_idle():
        log.warning('Nach %s s laufen noch %s Requests', IDLE_TIMEOUT, context.inflight.count)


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
    context.server = simple_server.WSGIServer(("localhost", webserver_port), WSGIRequestHandler)
    context.inflight = InFlight(context._flask_app)
    context.server.set_app(context.inflight)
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


def after_scenario(context, scenario):
    settle_browser(context)
    context._flask_db.session.remove()
    context._flask_db.drop_all()
    context._app_ctx.pop()

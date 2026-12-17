#!/usr/bin/env python

from webapp import create_app, init_users
import logging
import os

app = create_app()  # richtet auch das Logging ein
logging.getLogger('prod').info('Starte Produktionsserver')
init_users(app)

from waitress import serve
from paste.translogger import TransLogger

# Zugriffsprotokoll (Logger "wsgi"): Format wie Apache combined, aber ohne eigene Zeit, die steht
# schon im Präfix des gemeinsamen Handlers. set_logger_level=None, sonst setzt TransLogger das
# Level fest auf DEBUG und LOG_LEVELS {"wsgi": ...} wirkt nicht.
# Mit SETUP_CONSOLE_HANDLER=true schreibt TransLogger wie früher selbst (eigener Handler, mit Zeit).
ACCESS_LOG_FORMAT = ('%(REMOTE_ADDR)s - %(REMOTE_USER)s '
                     '"%(REQUEST_METHOD)s %(REQUEST_URI)s %(HTTP_VERSION)s" '
                     '%(status)s %(bytes)s "%(HTTP_REFERER)s" "%(HTTP_USER_AGENT)s"')
own_console_handler = os.getenv('SETUP_CONSOLE_HANDLER', 'false').lower() in ('true', '1', 't')
if own_console_handler:
    access_log_app = TransLogger(app, setup_console_handler=True)
else:
    access_log_app = TransLogger(app, setup_console_handler=False, set_logger_level=None,
                                 format=ACCESS_LOG_FORMAT)

# see: https://docs.pylonsproject.org/projects/waitress/en/stable/arguments.html
serve(access_log_app,
    listen=os.getenv('LISTEN', '0.0.0.0:5000'),
    url_scheme=os.getenv('URL_SCHEMA', 'https'),
    threads=int(os.getenv('THREADS','4')),
    trusted_proxy_count=int(os.getenv('TRUSTED_PROXY_COUNT', '1')), # trust only one proxy, set to 0 when not using proxy
    trusted_proxy=os.getenv('TRUSTED_PROXY', '*'), # trust all proxies, if IP of proxy can change
    trusted_proxy_headers=os.getenv('TRUSTED_PROXY_HEADERS', 'x-forwarded-for x-forwarded-host x-forwarded-proto x-forwarded-port'),
    log_untrusted_proxy_headers=(os.getenv('LOG_UNTRUSTED_PROXY_HEADERS', 'true').lower() in ('true', '1', 't'))
    )

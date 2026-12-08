"""Ordner mit Light-Frames auf der Nextcloud lesen (WebDAV, ohne Mount).

Die App fragt die Nextcloud direkt per WebDAV (PROPFIND, Depth 1) ab.
Es ist nur die Python-Standardbibliothek nötig.
Die App bzw. der Container muss <nextcloud.sternfreunde.de> über HTTPS erreichen können.

Konfiguration (config.json oder Umgebungsvariablen mit Präfix FLASK_):

    LIGHTS_WEBDAV_URL       z. B. https://nextcloud.sternfreunde.de/remote.php/dav/
                            files/shareuser-vds/VdS_Remote-Sternwarte/
    LIGHTS_WEBDAV_USER      Nextcloud-Benutzer
    LIGHTS_WEBDAV_PASSWORD  Nextcloud-App-Passwort (nur Leserechte)

Pfade sind immer relativ zum Wurzelordner der WebDAV-URL, so wie sie in
ObservationRequestPosition.lights_path gespeichert werden, z. B.
"Astro-Aufnahmen12Zoll_2026/NGC246_SK/2026-10-22/LIGHT".
Somit lassen sich die Pfade bei einem Umzug weiter verwenden,
solange die Struktur nicht verändert wird.
"""

import base64
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from flask import current_app

# TODO: Zu klären ob auch XIFS gezählt werden sollen.
FITS_EXT = ('.fits', '.fit', '.fts')
CACHE_SECONDS = 60
TIMEOUT_SECONDS = 20

# nc:contained-file-count: Anzahl Dateien direkt im Unterordner (nicht rekursiv)
PROPFIND_BODY = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<d:propfind xmlns:d="DAV:" xmlns:nc="http://nextcloud.org/ns">'
    b'<d:prop><d:resourcetype/><nc:contained-file-count/></d:prop></d:propfind>'
)
DAV = '{DAV:}'
NC = '{http://nextcloud.org/ns}'

_cache = {}


class LightsStorageError(Exception):
    """Ordner kann nicht gelesen werden; die Meldung ist für Benutzer gedacht."""


@dataclass
class FolderListing:
    """Inhalt eines Ordners: Unterordner und Dateizahlen."""

    path: str
    folders: list = field(default_factory=list)
    # Dateien je Unterordner (alle Dateitypen); fehlt, wenn die Nextcloud keine Zahl liefert
    folder_files: dict = field(default_factory=dict)
    fits_count: int = 0
    other_count: int = 0


def normalize_path(path):
    """Relativen Pfad bereinigen; '..' ist nicht erlaubt."""
    parts = []
    for part in (path or '').replace('\\', '/').split('/'):
        part = part.strip()
        if part in ('', '.'):
            continue
        if part == '..':
            raise LightsStorageError('Ungültiger Pfad.')
        parts.append(part)
    return '/'.join(parts)


def list_folder(path=''):
    """Unterordner und Anzahl FITS-Dateien eines Ordners liefern."""
    path = normalize_path(path)
    config = current_app.config
    url = config.get('LIGHTS_WEBDAV_URL')
    if not url:
        raise LightsStorageError(
            'Der Zugriff auf die Lights ist nicht eingerichtet (LIGHTS_WEBDAV_URL fehlt).')

    key = ('webdav', url, path)
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    listing = _list_webdav(
        url, config.get('LIGHTS_WEBDAV_USER'), config.get('LIGHTS_WEBDAV_PASSWORD'), path)
    _cache[key] = (time.monotonic(), listing)
    return listing


def _classify(listing, name, is_dir):
    """Eintrag als Unterordner, FITS- oder sonstige Datei zählen."""
    if name.startswith('.'):
        return  # versteckte Dateien und macOS-AppleDouble (._*)
    if is_dir:
        listing.folders.append(name)
    elif name.lower().endswith(FITS_EXT):
        listing.fits_count += 1
    else:
        listing.other_count += 1


def _finish(listing):
    """Unterordner alphabetisch sortieren (ohne Groß-/Kleinschreibung)."""
    listing.folders.sort(key=str.casefold)
    return listing


def _folder_url(base_url, path):
    """WebDAV-URL eines relativen Ordnerpfads, Teile URL-kodiert."""
    base = base_url.rstrip('/') + '/'
    if not path:
        return base
    return base + '/'.join(urllib.parse.quote(part) for part in path.split('/')) + '/'


def _list_webdav(base_url, user, password, path):
    """Ordner per PROPFIND (Depth 1) abfragen; HTTP-Fehler als LightsStorageError."""
    url = _folder_url(base_url, path)
    headers = {'Depth': '1', 'Content-Type': 'application/xml; charset=utf-8'}
    if user:
        token = base64.b64encode(f'{user}:{password or ""}'.encode()).decode()
        headers['Authorization'] = f'Basic {token}'
    request = urllib.request.Request(url, data=PROPFIND_BODY, method='PROPFIND', headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise LightsStorageError('Die Nextcloud lehnt die Zugangsdaten ab.') from None
        if exc.code == 404:
            raise LightsStorageError(f'Ordner „{path or "/"}“ nicht gefunden.') from None
        raise LightsStorageError(f'Die Nextcloud meldet Fehler {exc.code}.') from None
    except (urllib.error.URLError, TimeoutError) as exc:
        reason = getattr(exc, 'reason', exc)
        raise LightsStorageError(f'Die Nextcloud ist nicht erreichbar ({reason}).') from None
    return parse_propfind(body, url, path)


def parse_propfind(body, folder_url, path=''):
    """Multistatus-Antwort eines PROPFIND (Depth 1) auswerten."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise LightsStorageError('Unerwartete Antwort der Nextcloud.') from None

    own = urllib.parse.unquote(urllib.parse.urlsplit(folder_url).path).rstrip('/')
    listing = FolderListing(path=path)
    for response in root.iter(f'{DAV}response'):
        href = response.findtext(f'{DAV}href') or ''
        href_path = urllib.parse.unquote(urllib.parse.urlsplit(href).path).rstrip('/')
        if href_path == own:
            continue  # der abgefragte Ordner selbst
        name = href_path.rsplit('/', 1)[-1]
        is_dir = response.find(f'.//{DAV}resourcetype/{DAV}collection') is not None
        _classify(listing, name, is_dir)
        count = response.findtext(f'.//{NC}contained-file-count')
        if is_dir and count and count.isdigit():
            listing.folder_files[name] = int(count)
    return _finish(listing)

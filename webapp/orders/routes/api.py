"""JSON endpoints for the javascript of the order pages.

Routes::

    GET   /orders/user_preference                      get_user_preference()     -> JSON
    POST  /orders/user_preference                      set_user_preference()     -> JSON
    GET   /orders/get_telescopes/<int:observatory_id>  get_telescopes()          -> JSON
    POST  /orders/get_filtersets                       get_filtersets()          -> JSON
    GET   /orders/astronomical_night                   get_astronomical_night()  -> JSON
    GET   /orders/catalogue_search                     get_catalogue_search()    -> JSON
    GET   /orders/target_visibility                    get_target_visibility()   -> JSON
"""
import logging
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import request, jsonify, abort
from flask_login import current_user, login_required

from webapp import db
from webapp.model.db import Observatory, ObjectTypes
from webapp.orders import orders  # blueprint object
from webapp.orders.astronight import (
    astronomical_night,
    site_timezone,
    target_visibility,
    MIN_TARGET_ALTITUDE_DEG,
)
from webapp.orders.constants import USER_ROLE_USER
from webapp.orders.coordinates import format_dec, format_ra, sexagesimal_to_deg
from webapp.orders.orderform import telescope_query, filterset_query
from webapp.orders.orderservices import (
    set_user_preference_service,
    get_user_preference_service,
    catalogue_query,
    catalogue_search,
)
from webapp.users.utils import role_required

log = logging.getLogger(__name__)


class ValidUserPrefKey(str):
    """str-like class, but only accepts valid chars"""
    VALID_SET = set("abcdefghijklmnopqrstuvwxyz0123456789._-")

    def __init__(self, id: str=""):
        if set(id.lower()) - self.VALID_SET != set():       # chars not in VALID_SET
            raise ValueError("illegal id string")
        super().__init__()
        self = id


class ValidUserPrefValue(str):
    """str-like class, but only accepts valid chars"""
    VALID_SET = set("abcdefghijklmnopqrstuvwxyz0123456789 ._-")

    def __init__(self, id: str=""):
        if set(id.lower()) - self.VALID_SET != set():       # chars not in VALID_SET
            raise ValueError("illegal id string")
        super().__init__()
        self = id



# ------------------------------------------------------------------
# User preference laden
# ------------------------------------------------------------------
@orders.route("/orders/user_preference", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def get_user_preference():
    """Return a preference of the current user as JSON.

    The query parameter ``key`` names the preference.

    :return: JSON ``{"success": true, "value": ...}``; ``value`` is ``false``
        if the preference is not set.
    """
    try:
        key = ValidUserPrefKey(request.args.get("key"))
    except ValueError:
        abort(500)

    value = get_user_preference_service(current_user.id, key, False)
    return jsonify(success=True, value=value)


# ------------------------------------------------------------------
# User preference speichern
# ------------------------------------------------------------------
@orders.route("/orders/user_preference", methods=["POST"])
@login_required
@role_required(USER_ROLE_USER)
def set_user_preference():
    """Store a preference of the current user.

    Expects a JSON body with ``key``, ``value`` and optionally ``default``.

    :return: JSON ``{"success": true}``, or ``{"success": false, "error": ...}``
        with status 500 if saving failed.
    """
    data = request.get_json()
    try:
        key = ValidUserPrefKey(data.get("key"))
        value = ValidUserPrefValue(data.get("value"))
    except ValueError:
        abort(500)

    status, message = set_user_preference_service(current_user.id, key, value)

    if status == 1:
        # Fehlerfall; der Service hat den Fehler mit Referenz geloggt, message nennt sie
        return jsonify(success=False, error=message), 500
    else:
    # Erfolg
        return jsonify(success=True)


# --------------------------------------------------------------
# Teleskope zum Observatorium
# --------------------------------------------------------------
@orders.route('/orders/get_telescopes/<int:observatory_id>')
@login_required
@role_required(USER_ROLE_USER)
def get_telescopes(observatory_id):
    """Return the telescopes of an observatory as JSON.

    :param observatory_id: id of the observatory.
    :return: JSON list of ``{"id": ..., "name": ...}``.
    """
    telescopes = telescope_query(observatory_id)
    return jsonify([{'id': t.id, 'name': t.name} for t in telescopes])


# --------------------------------------------------------------
# Filtersets zum Teleskop
# --------------------------------------------------------------
@orders.route("/orders/get_filtersets", methods=["POST"])
@login_required
@role_required(USER_ROLE_USER)
def get_filtersets():
    """Return the filter sets of a telescope as JSON.

    Expects a JSON body with ``telescope_id``.

    Returns
    -------
    flask.Response
        JSON list of ``{"id": ..., "name": ..., "quantity": ...}``;
        ``quantity`` is the number of filters in the set.
    """
    data = request.get_json()
    try:
        telescope_id = int(data.get("telescope_id"))
    except ValueError:
        abort(500)

    filtersets = filterset_query(telescope_id)
    return jsonify([
        {"id": f.id, "name": f.name, "quantity": max(f.quantity or 1, 1)}
        for f in filtersets
    ])


# --------------------------------------------------------------
# Astronomische Nacht zu Observatorium und Datum
# --------------------------------------------------------------
@orders.route("/orders/astronomical_night")
@login_required
@role_required(USER_ROLE_USER)
def get_astronomical_night():
    """Return start and end of the astronomical night as JSON.

    Expects the query parameters ``observatory_id`` and ``date``
    (``YYYY-MM-DD``). The coordinates come from the site of the observatory.

    Returns
    -------
    flask.Response
        JSON ``{"start": "HH:MM", "end": "HH:MM", "start_date": ...,
        "end_date": ..., "timezone": ..., "utc_offset": ..., "browser_time": ...,
        "duration": "H:MM", "start_utc": ..., "end_utc": ...}`` in the time zone
        of the browser (cookie ``tz``), otherwise in the local time of the site
        (derived from the coordinates). ``start_utc``/``end_utc`` are the same
        moments as ISO 8601 in UTC, for calculations in the browser.
        ``start``/``end`` are ``null`` if the sun does not reach -18°
        (polar day or night).
        If the site has no valid coordinates, the JSON is
        ``{"missing_coordinates": true, "warning": ..., "site": ...}``.

    Raises
    ------
    werkzeug.exceptions.BadRequest
        For a missing or invalid parameter.
    werkzeug.exceptions.NotFound
        For an unknown observatory.
    """
    site, night_date = _site_and_date()
    warning = _coordinates_warning(site)
    if warning:
        return jsonify(missing_coordinates=True, warning=warning, site=site.name)
    tz, browser_time = _display_timezone(site)
    start, end = astronomical_night(site.longitude, site.lattitude, night_date)
    # auf volle Minuten runden, damit angezeigte Zeiten und Dauer zusammenpassen
    start = _round_to_minute(start) if start else None
    end = _round_to_minute(end) if end else None
    # Dauer aus den UTC-Zeiten, damit eine Zeitumstellung in der Nacht nicht stört
    duration = _format_duration(end - start) if start and end else None
    start_utc = start.isoformat() if start else None
    end_utc = end.isoformat() if end else None
    start = start.astimezone(tz) if start else None
    end = end.astimezone(tz) if end else None
    offset_of = start or end or datetime.combine(night_date, datetime.min.time(), tzinfo=tz)
    return jsonify(
        start=start.strftime("%H:%M") if start else None,
        end=end.strftime("%H:%M") if end else None,
        start_date=start.strftime("%d.%m.%Y") if start else None,
        end_date=end.strftime("%d.%m.%Y") if end else None,
        timezone=tz.key,
        utc_offset=_format_utc_offset(offset_of.utcoffset()),
        browser_time=browser_time,
        duration=duration,
        start_utc=start_utc,
        end_utc=end_utc,
        site=site.name,
    )


# IANA-Zeitzonennamen wie "Europe/Berlin" oder "America/Argentina/Buenos_Aires"
_TZ_NAME = re.compile(r"^[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+)*$")


def _display_timezone(site):
    """Return the time zone for displayed times and whether it is the browser's.

    The browser stores its time zone in the cookie ``tz`` (see layout.html).
    Without a valid cookie the local time zone of the site is used.

    Parameters
    ----------
    site : Site
        Site with ``longitude`` and ``lattitude``.

    Returns
    -------
    zone : zoneinfo.ZoneInfo
        Time zone for displayed times.
    from_browser : bool
        ``True`` for the browser's zone, ``False`` for the site's zone.
    """
    name = request.cookies.get("tz", "")
    if name and len(name) <= 64 and _TZ_NAME.match(name):
        try:
            return ZoneInfo(name), True
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return site_timezone(site.longitude, site.lattitude), False


def _round_to_minute(moment):
    """Round a ``datetime`` to the nearest full minute."""
    return (moment + timedelta(seconds=30)).replace(second=0, microsecond=0)


def _format_duration(delta):
    """Format a ``timedelta`` as ``H:MM``, rounded to full minutes."""
    minutes = round(delta.total_seconds() / 60)
    return f"{minutes // 60}:{minutes % 60:02d}"


def _format_utc_offset(offset):
    """Format a ``timedelta`` as ``UTC+2``, ``UTC-3:30`` or ``UTC``."""
    minutes = int(offset.total_seconds() // 60)
    if minutes == 0:
        return "UTC"
    sign = "+" if minutes > 0 else "-"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours}" + (f":{rest:02d}" if rest else "")


# --------------------------------------------------------------
# Objektkatalog: Vervollständigung und exakte Suche
# --------------------------------------------------------------
CATALOGUE_SEARCH_MIN_LENGTH = 2
CATALOGUE_SEARCH_LIMIT = 10


@orders.route("/orders/catalogue_search")
@login_required
@role_required(USER_ROLE_USER)
def get_catalogue_search():
    """Search the object catalogue for the completion of the target field.

    Query parameters:

    * ``q``: the entered name, e.g. ``M1`` or ``ngc 70``.
    * ``exact``: ``1`` returns only an entry whose name matches exactly.

    Returns
    -------
    flask.Response
        JSON list (at most ``CATALOGUE_SEARCH_LIMIT`` entries) of
        ``{"name", "long_name", "type", "ra", "dec"}``; ``ra``/``dec`` as
        ``HH:MM:SS.ss`` and ``+DD:MM:SS.ss`` (J2000), formatted like the
        server compares them when saving (``coordinates.resolve_coordinates``).
        Empty for inputs shorter than ``CATALOGUE_SEARCH_MIN_LENGTH``.
    """
    query = request.args.get("q", default="", type=str).strip()
    if request.args.get("exact", default="", type=str) == "1":
        entry = catalogue_query(query) if query else None
        entries = [entry] if entry else []
    elif len(query) < CATALOGUE_SEARCH_MIN_LENGTH:
        entries = []
    else:
        entries = catalogue_search(query, CATALOGUE_SEARCH_LIMIT)

    type_ids = {entry.type for entry in entries}
    type_names = {
        t.id: t.Objecttype for t in ObjectTypes.query.filter(ObjectTypes.id.in_(type_ids))
    } if type_ids else {}
    return jsonify([
        {
            "name": entry.name,
            "long_name": entry.long_name,
            "type": type_names.get(entry.type),
            "ra": format_ra(entry.ra),
            "dec": format_dec(entry.dec),
        }
        for entry in entries
    ])


def _coordinates_warning(site):
    """Return a warning if the site has no usable coordinates, else ``None``.

    Parameters
    ----------
    site : Site
        Site of the observatory.

    Returns
    -------
    str or None
        German text for the user; also logged, so that an admin sees it.
    """
    longitude, latitude = site.longitude, site.lattitude
    if longitude is None or latitude is None:
        problem = "fehlen Längen- und/oder Breitengrad in der Datenbank"
    elif not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
        problem = f"sind die Koordinaten ungültig (Länge {longitude}, Breite {latitude})"
    else:
        return None
    log.info("Standort %r (id %s) hat keine gültigen Koordinaten (Länge %s, Breite %s); "
             "astronomische Nacht nicht berechenbar", site.name, site.id, longitude, latitude)
    return (f"Für den Standort „{site.name}“ {problem}. "
            "Die astronomische Nacht und die Sichtbarkeit können nicht berechnet werden. "
            "Bitte die Koordinaten im Admin-Bereich unter „Site“ eintragen.")


def _site_and_date():
    """Read ``observatory_id`` and ``date`` from the query string.

    Returns
    -------
    site : Site
        Site of the observatory; its coordinates may be missing, see
        ``_coordinates_warning``.
    date : datetime.date
        Date of the evening.

    Raises
    ------
    werkzeug.exceptions.BadRequest
        For a missing or invalid parameter.
    werkzeug.exceptions.NotFound
        For an unknown observatory or one without site.
    """
    observatory_id = request.args.get("observatory_id", default=None, type=int)
    night_date = request.args.get("date", default=None, type=date.fromisoformat)
    if observatory_id is None or night_date is None:
        abort(400)

    observatory = db.session.get(Observatory, observatory_id)
    site = observatory.site if observatory else None
    if site is None:
        abort(404)
    return site, night_date


class ValidRightAscension(float):
    """float-like class: right ascension ``HH:MM:SS.ss`` (J2000) in degrees, 0 <= ra < 360."""

    def __new__(cls, value: str = ""):
        """Parse ``value``; raise ``ValueError`` if it is invalid or out of range."""
        degrees = sexagesimal_to_deg(value, hours=True)
        if not 0 <= degrees < 360:
            raise ValueError("right ascension out of range")
        return super().__new__(cls, degrees)


class ValidDeclination(float):
    """float-like class: declination ``+DD:MM:SS.ss`` (J2000) in degrees, -90 <= dec <= 90."""

    def __new__(cls, value: str = ""):
        """Parse ``value``; raise ``ValueError`` if it is invalid or out of range."""
        degrees = sexagesimal_to_deg(value, hours=False)
        if not -90 <= degrees <= 90:
            raise ValueError("declination out of range")
        return super().__new__(cls, degrees)


# --------------------------------------------------------------
# Sichtbarkeit eines Objekts: Zeitraum über der Mindesthöhe
# --------------------------------------------------------------
@orders.route("/orders/target_visibility")
@login_required
@role_required(USER_ROLE_USER)
def get_target_visibility():
    """Return when an object stands at least 30° above the horizon.

    Query parameters: ``observatory_id``, ``date`` (``YYYY-MM-DD``) and the
    J2000 coordinates ``ra`` (``HH:MM:SS.ss``) and ``dec`` (``+DD:MM:SS.ss``).
    Times are in the time zone of the browser (cookie ``tz``), otherwise in
    the local time of the site; rounded to full minutes.

    Returns
    -------
    flask.Response
        JSON with

        * ``min_altitude``: the minimum altitude in degrees,
        * ``above``: list of ``{"start", "end"}`` above the minimum altitude;
          ``start``/``end`` is ``null`` if the span begins before or ends
          after local noon,
        * ``usable``: ``{"start", "end", "duration", "start_utc", "end_utc"}``
          above the minimum altitude within the astronomical night, or
          ``null``; ``start_utc``/``end_utc`` as ISO 8601 in UTC,
        * ``max_altitude`` and ``max_time``: highest altitude in the night
          (without a night: within the day),
        * ``timezone``, ``utc_offset`` and ``browser_time`` (``true`` if the
          times are in the browser's time zone).

        If the site has no valid coordinates, the JSON is
        ``{"missing_coordinates": true, "warning": ..., "site": ...}``.

    Raises
    ------
    werkzeug.exceptions.BadRequest
        For a missing or invalid parameter.
    werkzeug.exceptions.NotFound
        For an unknown observatory.
    """
    site, night_date = _site_and_date()
    warning = _coordinates_warning(site)
    if warning:
        return jsonify(missing_coordinates=True, warning=warning, site=site.name)
    ra = request.args.get("ra", default=None, type=ValidRightAscension)
    dec = request.args.get("dec", default=None, type=ValidDeclination)
    if ra is None or dec is None:
        abort(400)

    tz, browser_time = _display_timezone(site)
    result = target_visibility(site.longitude, site.lattitude, night_date, ra, dec)
    local = lambda moment: _round_to_minute(moment).astimezone(tz).strftime("%H:%M")  # noqa: E731

    usable = None
    if result.usable:
        start, end = _round_to_minute(result.usable.start), _round_to_minute(result.usable.end)
        usable = {"start": local(start), "end": local(end), "duration": _format_duration(end - start),
                  "start_utc": start.isoformat(), "end_utc": end.isoformat()}
    return jsonify(
        min_altitude=round(MIN_TARGET_ALTITUDE_DEG),
        above=[
            {
                "start": None if interval.open_start else local(interval.start),
                "end": None if interval.open_end else local(interval.end),
            }
            for interval in result.above
        ],
        usable=usable,
        max_altitude=round(result.max_altitude),
        max_time=local(result.max_time),
        timezone=tz.key,
        utc_offset=_format_utc_offset(result.max_time.astimezone(tz).utcoffset()),
        browser_time=browser_time,
    )

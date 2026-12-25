"""Himmelskoordinaten (J2000) umrechnen, formatieren und ihre Herkunft bestimmen.

Gespeichert werden Koordinaten als ``ra_deg`` und ``dec_deg`` (Grad, wie im
Objektkatalog). Angezeigt und eingegeben werden sie als ``HH:MM:SS.ss`` bzw.
``±DD:MM:SS.ss``; Sekunden auf zwei Nachkommastellen.

Alle Formatierungen laufen über ``format_ra``/``format_dec``. Der Katalog-Endpunkt
liefert dieselben Texte, die das Formular zurückschickt; so lässt sich beim
Speichern exakt (in der angezeigten Genauigkeit) prüfen, ob die Koordinaten
unverändert aus dem Katalog stammen.

Das Modul importiert keine Modelle und keine anderen Antragsmodule, damit es
auch aus den Modellen heraus benutzt werden kann.
"""
import re

from webapp.orders.constants import COORDINATE_SOURCE_OPENNGC, COORDINATE_SOURCE_USER

# "HH:MM:SS.ss +DD:MM:SS.ss", wie edit-pos.js es in target_coordinates schreibt
_COORDINATES = re.compile(
    r'^(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*([+-])\s*(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$'
)

COORDINATE_PARTS = ('ra_h', 'ra_m', 'ra_s', 'dec_sign', 'dec_d', 'dec_m', 'dec_s')

# Markierung eigener Koordinaten hinter dem Objektnamen ("NGC 2467 (*)"); nur Anzeige,
# gespeichert wird der Name ohne sie
OWN_COORDINATES_MARKER = '(*)'
_OWN_COORDINATES_SUFFIX = re.compile(r'\s*\(\*\)\s*$')


def target_with_marker(target, own_coordinates):
    """Object name for display, marked with ``" (*)"`` for own coordinates.

    Parameters
    ----------
    target : str or None
        Object name as stored.
    own_coordinates : bool
        True if the coordinates come from the requester.

    Returns
    -------
    str
        ``"NGC 2467 (*)"`` or ``"NGC 2467"``; ``''`` without a name.
    """
    name = target or ''
    return f'{name} {OWN_COORDINATES_MARKER}' if own_coordinates and name else name


def strip_marker(target):
    """Remove a trailing ``"(*)"`` that the form shows behind the object name.

    Parameters
    ----------
    target : str or None
        Object name as posted, e.g. ``"NGC 2467 (*)"``.

    Returns
    -------
    str or None
        Name without the marker (``"NGC 2467"``); other names unchanged.
    """
    if not target:
        return target
    return _OWN_COORDINATES_SUFFIX.sub('', target)


def sexagesimal_to_deg(value, hours):
    """Convert ``'05:34:31.97'`` (hours) or ``'+22:00:52.10'`` (degrees) to degrees.

    Parameters
    ----------
    value : str
        Sexagesimal value ``[+-]A:B:C``.
    hours : bool
        ``True`` if ``value`` is in hours (right ascension), ``False`` for degrees.

    Returns
    -------
    float
        Value in degrees.

    Raises
    ------
    ValueError
        If the value is not ``[+-]A:B:C`` with numbers.
    """
    value = value.strip()
    sign = -1 if value.startswith("-") else 1
    parts = [float(x) for x in value.lstrip("+-").split(":")]
    if len(parts) != 3:
        raise ValueError(value)
    degrees = parts[0] + parts[1] / 60 + parts[2] / 3600
    return sign * degrees * (15 if hours else 1)


def parts_to_deg(ra_h, ra_m, ra_s, dec_sign, dec_d, dec_m, dec_s):
    """Convert coordinates split as in the columns ``ra_h`` … ``dec_s`` to degrees.

    Missing seconds count as 0, a missing sign as ``+``.

    Parameters
    ----------
    ra_h, ra_m : int or None
        Hours and minutes of the right ascension.
    ra_s : float or None
        Seconds of the right ascension.
    dec_sign : str or None
        ``'+'`` or ``'-'``.
    dec_d, dec_m : int or None
        Degrees and arc minutes of the declination.
    dec_s : float or None
        Arc seconds of the declination.

    Returns
    -------
    tuple of (float, float) or None
        ``(ra_deg, dec_deg)``; None if hours, minutes, degrees or arc minutes
        are missing or a value is out of range.
    """
    if None in (ra_h, ra_m, dec_d, dec_m):
        return None
    ra_s = ra_s or 0
    dec_s = dec_s or 0
    if not (0 <= ra_h <= 23 and 0 <= ra_m <= 59 and 0 <= ra_s < 60
            and 0 <= dec_d <= 90 and 0 <= dec_m <= 59 and 0 <= dec_s < 60):
        return None
    sign = -1 if dec_sign == '-' else 1
    ra_deg = (ra_h + ra_m / 60 + ra_s / 3600) * 15
    dec_deg = sign * (dec_d + dec_m / 60 + dec_s / 3600)
    if abs(dec_deg) > 90:
        return None
    return ra_deg, dec_deg


def _centiseconds(value):
    """Split a non-negative value into whole units, minutes and seconds.

    Rounds once to 1/100 s and carries over, so that no ``60.00`` appears.

    Parameters
    ----------
    value : float
        Hours (right ascension) or degrees (declination), not negative.

    Returns
    -------
    tuple of (int, int, float)
        Units, minutes and seconds (two decimals).
    """
    cs = round(value * 360000)
    return cs // 360000, (cs // 6000) % 60, (cs % 6000) / 100


def ra_parts(ra_deg):
    """Split a right ascension into hours, minutes and seconds.

    Parameters
    ----------
    ra_deg : float
        Right ascension in degrees.

    Returns
    -------
    tuple of (int, int, float)
        Hours (0-23), minutes and seconds rounded to 1/100 s.
    """
    hours, minutes, seconds = _centiseconds((ra_deg % 360) / 15)
    return hours % 24, minutes, seconds


def dec_parts(dec_deg):
    """Split a declination into sign, degrees, arc minutes and arc seconds.

    Parameters
    ----------
    dec_deg : float
        Declination in degrees.

    Returns
    -------
    tuple of (str, int, int, float)
        Sign ``'+'`` or ``'-'``, degrees, minutes and seconds rounded to 1/100″.
        The sign is kept separately, so that e.g. ``-00:30:00`` is not lost.
    """
    degrees, minutes, seconds = _centiseconds(abs(dec_deg))
    negative = dec_deg < 0 and (degrees, minutes, seconds) != (0, 0, 0)
    return ('-' if negative else '+'), degrees, minutes, seconds


def format_ra(ra_deg):
    """Format a right ascension in degrees as ``HH:MM:SS.ss``."""
    hours, minutes, seconds = ra_parts(ra_deg)
    return f"{hours:02d}:{minutes:02d}:{seconds:05.2f}"


def format_dec(dec_deg):
    """Format a declination in degrees as ``±DD:MM:SS.ss``."""
    sign, degrees, minutes, seconds = dec_parts(dec_deg)
    return f"{sign}{degrees:02d}:{minutes:02d}:{seconds:05.2f}"


def format_ra_units(ra_deg):
    """Format a right ascension in degrees with units as ``HHh MMm SS.ss s``, for display."""
    hours, minutes, seconds = ra_parts(ra_deg)
    return f"{hours:02d}h {minutes:02d}m {seconds:05.2f}s"


def format_dec_units(dec_deg):
    """Format a declination in degrees with units as ``±DD° MM′ SS.ss″``, for display."""
    sign, degrees, minutes, seconds = dec_parts(dec_deg)
    return f"{sign}{degrees:02d}° {minutes:02d}′ {seconds:05.2f}″"


def format_coordinates(ra_deg, dec_deg):
    """Format coordinates as ``"HH:MM:SS.ss ±DD:MM:SS.ss"``.

    Parameters
    ----------
    ra_deg, dec_deg : float or None
        Coordinates in degrees.

    Returns
    -------
    str
        Formatted coordinates; empty if one of the values is missing.
    """
    if ra_deg is None or dec_deg is None:
        return ''
    return f"{format_ra(ra_deg)} {format_dec(dec_deg)}"


def coordinate_parts(ra_deg, dec_deg):
    """Return the coordinates split into the old columns ``ra_h`` … ``dec_s``.

    Parameters
    ----------
    ra_deg, dec_deg : float or None
        Coordinates in degrees.

    Returns
    -------
    dict
        Keys ``ra_h``, ``ra_m``, ``ra_s``, ``dec_sign``, ``dec_d``, ``dec_m``
        and ``dec_s``; all values ``None`` if one of the coordinates is missing.
    """
    if ra_deg is None or dec_deg is None:
        return dict.fromkeys(COORDINATE_PARTS)
    ra_h, ra_m, ra_s = ra_parts(ra_deg)
    dec_sign, dec_d, dec_m, dec_s = dec_parts(dec_deg)
    return {
        'ra_h': ra_h, 'ra_m': ra_m, 'ra_s': ra_s,
        'dec_sign': dec_sign, 'dec_d': dec_d, 'dec_m': dec_m, 'dec_s': dec_s,
    }


def parse_coordinates(text):
    """Read coordinates ``"HH:MM:SS.ss ±DD:MM:SS.ss"`` (J2000).

    Parameters
    ----------
    text : str or None
        Coordinates as written by the order form into ``target_coordinates``.

    Returns
    -------
    tuple of (float, float) or None
        ``(ra_deg, dec_deg)``; ``None`` if ``text`` is empty, not in this format
        or out of range (e.g. ``'???'`` or minutes >= 60).
    """
    match = _COORDINATES.match(' '.join((text or '').split()))
    if not match:
        return None
    ra_h, ra_m, ra_s, sign, dec_d, dec_m, dec_s = match.groups()
    ra_h, ra_m, dec_d, dec_m = int(ra_h), int(ra_m), int(dec_d), int(dec_m)
    ra_s, dec_s = float(ra_s), float(dec_s)
    if ra_h > 23 or ra_m > 59 or ra_s >= 60 or dec_m > 59 or dec_s >= 60:
        return None
    ra_deg = (ra_h + ra_m / 60 + ra_s / 3600) * 15
    dec_deg = (dec_d + dec_m / 60 + dec_s / 3600) * (-1 if sign == '-' else 1)
    if abs(dec_deg) > 90:
        return None
    return ra_deg, dec_deg


def resolve_coordinates(text, catalogue_entry):
    """Determine the coordinates to store and where they come from.

    * No coordinates entered, object in the catalogue: catalogue coordinates,
      source ``openngc``.
    * Coordinates entered that are exactly (to the displayed 1/100 s and
      1/100″) the catalogue coordinates: catalogue coordinates, ``openngc``.
    * Other coordinates entered: these, source ``user``.
    * No coordinates and no catalogue entry: nothing is stored.

    Parameters
    ----------
    text : str or None
        Posted coordinates ``"HH:MM:SS.ss ±DD:MM:SS.ss"``.
    catalogue_entry : Catalogue or None
        Catalogue entry of the object name (``ra``/``dec`` in degrees).

    Returns
    -------
    tuple
        ``(ra_deg, dec_deg, source)``; all ``None`` without coordinates.
    """
    entered = parse_coordinates(text)
    if catalogue_entry is not None:
        catalogue = (catalogue_entry.ra, catalogue_entry.dec)
        if entered is None or format_coordinates(*entered) == format_coordinates(*catalogue):
            return catalogue[0], catalogue[1], COORDINATE_SOURCE_OPENNGC
    if entered is None:
        return None, None, None
    return entered[0], entered[1], COORDINATE_SOURCE_USER

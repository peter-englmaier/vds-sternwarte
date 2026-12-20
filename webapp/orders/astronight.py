"""Astronomische Nacht und Sichtbarkeit von Objekten mit astropy.

Die astronomische Nacht dauert, solange die Sonne mehr als 18° unter dem
Horizont steht. Ein Objekt gilt als gut beobachtbar, solange es mindestens
``MIN_TARGET_ALTITUDE_DEG`` über dem Horizont steht.

Alle Rechnungen laufen auf einem Zeitraster von Mittag bis Mittag am Ort;
Übergänge zwischen zwei Rasterpunkten werden linear interpoliert.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Optional
from zoneinfo import ZoneInfo

SUN_ALTITUDE_DEG = -18.0        # Grenze der astronomischen Nacht
MIN_TARGET_ALTITUDE_DEG = 30.0  # Mindesthöhe eines Objekts
STEP_MINUTES = 5                # Raster; Übergänge werden interpoliert


@lru_cache(maxsize=1)
def _timezone_finder():
    """Create the ``TimezoneFinder`` once; loading its data takes a moment."""
    from timezonefinder import TimezoneFinder
    return TimezoneFinder()


@lru_cache(maxsize=64)
def site_timezone(longitude, latitude):
    """Return the time zone that is legally valid at the coordinates.

    Parameters
    ----------
    longitude : float
        East longitude in degrees.
    latitude : float
        Latitude in degrees.

    Returns
    -------
    zoneinfo.ZoneInfo
        E.g. ``Africa/Windhoek``; UTC if no time zone is known for the place
        (e.g. on the open sea).
    """
    name = _timezone_finder().timezone_at(lng=longitude, lat=latitude)
    return ZoneInfo(name) if name else ZoneInfo("UTC")


@dataclass
class Interval:
    """Time span in UTC.

    Attributes
    ----------
    start : datetime.datetime
        Start of the span (UTC).
    end : datetime.datetime
        End of the span (UTC).
    open_start : bool
        The span already began before local noon.
    open_end : bool
        The span lasts beyond the next local noon.
    """
    start: datetime
    end: datetime
    open_start: bool = False
    open_end: bool = False


@dataclass
class Visibility:
    """Result of ``target_visibility``; all times as UTC ``datetime``."""
    night: Optional[Interval]          # astronomische Nacht
    above: list                        # Intervalle über der Mindesthöhe
    usable: Optional[Interval]         # über der Mindesthöhe und in der Nacht
    max_altitude: float                # größte Höhe in der Nacht (ohne Nacht: im ganzen Raster)
    max_time: datetime


class _Grid:
    """Time grid from local noon of ``night_date`` to the next local noon."""

    def __init__(self, longitude, latitude, night_date):
        """Build the grid in steps of ``STEP_MINUTES`` for the site (degrees)."""
        # astropy erst hier laden: der Import dauert, und die App braucht es nur hier
        import numpy as np
        import astropy.units as u
        from astropy.coordinates import AltAz, EarthLocation
        from astropy.time import Time
        from astropy.utils import iers

        # keine IERS-Tabellen aus dem Netz laden; die mitgelieferten genügen
        # für eine Genauigkeit im Minutenbereich
        iers.conf.auto_download = False
        iers.conf.auto_max_age = None

        # Mittlerer Mittag am Ort in UTC
        self.noon_utc = (datetime.combine(night_date, datetime.min.time(), tzinfo=timezone.utc)
                         + timedelta(hours=12 - longitude / 15.0))
        steps = int(24 * 60 / STEP_MINUTES) + 1
        self.offsets = np.arange(steps) * STEP_MINUTES
        times = Time(self.noon_utc) + self.offsets * u.min
        location = EarthLocation(lon=longitude * u.deg, lat=latitude * u.deg)
        self.frame = AltAz(obstime=times, location=location)
        self.times = times

    def moment(self, minutes):
        """Return the UTC ``datetime`` ``minutes`` after local noon."""
        return self.noon_utc + timedelta(minutes=float(minutes))

    def sun_altitude(self):
        """Return the altitude of the sun in degrees for every grid point."""
        from astropy.coordinates import get_sun
        return get_sun(self.times).transform_to(self.frame).alt.deg

    def object_altitude(self, ra_deg, dec_deg):
        """Return the altitude in degrees of an object (J2000, degrees) for every grid point."""
        import astropy.units as u
        from astropy.coordinates import SkyCoord
        return SkyCoord(ra=ra_deg * u.deg, dec=dec_deg * u.deg, frame="icrs").transform_to(self.frame).alt.deg

    def intervals_above(self, values, threshold):
        """Return the spans in which ``values`` are at least ``threshold``."""
        above = values >= threshold
        intervals = []
        start = 0.0 if above[0] else None
        for i in range(len(values) - 1):
            if above[i] == above[i + 1]:
                continue
            # linear zwischen den beiden Rasterpunkten interpolieren
            fraction = (threshold - values[i]) / (values[i + 1] - values[i])
            minutes = self.offsets[i] + fraction * STEP_MINUTES
            if above[i + 1]:
                start = minutes
            else:
                intervals.append(Interval(self.moment(start), self.moment(minutes),
                                          open_start=bool(start == 0.0 and above[0])))
                start = None
        if start is not None:
            intervals.append(Interval(self.moment(start), self.moment(self.offsets[-1]),
                                      open_start=bool(start == 0.0 and above[0]), open_end=True))
        return intervals

    def night(self, sun_altitude):
        """Return the astronomical night that begins after local noon, or ``None``."""
        for interval in self.intervals_above(-sun_altitude, -SUN_ALTITUDE_DEG):
            if not interval.open_start:
                return interval
        return None


def astronomical_night(longitude, latitude, night_date):
    """Return start and end of the astronomical night after ``night_date``.

    The night that begins on the evening of ``night_date`` (local time of
    the site) and ends on the next morning is searched.

    Parameters
    ----------
    longitude : float
        East longitude of the site in degrees.
    latitude : float
        Latitude of the site in degrees.
    night_date : datetime.date
        Date of the evening.

    Returns
    -------
    start, end : datetime.datetime or None
        Timezone-aware UTC times; an element is ``None`` if the sun does not
        cross -18° in that direction (polar day or polar night).
    """
    grid = _Grid(longitude, latitude, night_date)
    night = grid.night(grid.sun_altitude())
    if night is None:
        return None, None
    return night.start, (None if night.open_end else night.end)


def target_visibility(longitude, latitude, night_date, ra_deg, dec_deg,
                      min_altitude=MIN_TARGET_ALTITUDE_DEG):
    """Return when an object stands at least ``min_altitude`` above the horizon.

    Parameters
    ----------
    longitude : float
        East longitude of the site in degrees.
    latitude : float
        Latitude of the site in degrees.
    night_date : datetime.date
        Date of the evening.
    ra_deg : float
        Right ascension (J2000) in degrees.
    dec_deg : float
        Declination (J2000) in degrees.
    min_altitude : float, optional
        Minimum altitude in degrees, default ``MIN_TARGET_ALTITUDE_DEG``.

    Returns
    -------
    Visibility
        The spans above ``min_altitude``, the part of them within the
        astronomical night and the highest altitude.
    """
    grid = _Grid(longitude, latitude, night_date)
    sun = grid.sun_altitude()
    altitude = grid.object_altitude(ra_deg, dec_deg)
    night = grid.night(sun)
    above = grid.intervals_above(altitude, min_altitude)

    usable = None
    if night is not None:
        for interval in above:
            start, end = max(interval.start, night.start), min(interval.end, night.end)
            if start < end:
                # die längste Überschneidung zählt (in einer Nacht gibt es meist nur eine)
                if usable is None or end - start > usable.end - usable.start:
                    usable = Interval(start, end)

    # größte Höhe in der Nacht; ohne Nacht im ganzen Raster
    mask = [(night is None) or (night.start <= grid.moment(m) <= night.end) for m in grid.offsets]
    candidates = [i for i, inside in enumerate(mask) if inside] or list(range(len(grid.offsets)))
    best = max(candidates, key=lambda i: altitude[i])
    return Visibility(night=night, above=above, usable=usable,
                      max_altitude=float(altitude[best]), max_time=grid.moment(grid.offsets[best]))

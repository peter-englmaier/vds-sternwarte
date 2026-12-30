import logging

from flask_login import current_user
from datetime import date, datetime, timedelta, time
import uuid
from webapp.model.db import Catalogue
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
import re
from webapp import db
from .constants import ORDER_STATUS_CREATED, ORDER_STATUS_WAITING, ORDER_STATUS_LABELS, REQUEST_CHOICES, USER_ROLE_ADMIN
from webapp.model.db import UserPreferences, ObservatoryReservation, Observatory
from webapp.model.db import User, Filterset
from webapp.model.db import User, ObservationRequest
from .orderform import telescope_query, filterset_query
from .coordinates import coordinate_parts, format_coordinates, resolve_coordinates, strip_marker

log = logging.getLogger(__name__)

# So viele Tage nach dem Termin bleibt ein Antrag in der Antragsliste, danach steht er im Archiv.
ARCHIVE_AFTER_DAYS = 3

# --------------------------------------------------------------------------
# Neuen Antrags-Positionssarz mit Defaultwerten initialisieren
# Angenomme Defaultwerte. Könnte man auch aus Template Datensätzen holen
# --------------------------------------------------------------------------
def init_new_orderpos_service():
    pos = ObservationRequestPosition()
    pos.telescope_id = -1
    pos.filterset_id = -1
    pos.target = ''
    pos.target_objecttype = ''
    pos.target_coordinates = ''
    pos.target_coordinates_lock = '0'
    pos.exposure_count = 20
    pos.exposure_time = 300
    pos.exposure_starttime = None
    pos.exposure_gain = 10
    pos.exposure_offset = 0
    pos.exposure_dither = 1
    pos.exposure_focus = 0
    return [pos]

# --------------------------------------------------------------------------
# Kopieren eines Antrags
# --------------------------------------------------------------------------
def can_copy_order(order, user):
    """Tell whether a user may copy an order into a new order of their own.

    Own orders can always be copied. Orders of other users only once they are
    no longer a draft: a draft is still being worked on and is not meant to be
    seen by others.

    Parameters
    ----------
    order : ObservationRequest
        Order to copy.
    user : User
        The user, usually ``current_user``.

    Returns
    -------
    bool
        True if the user may copy the order.
    """
    return order.user_id == user.id or order.status != ORDER_STATUS_CREATED


def copied_remark(order):
    """Return the remark for a copy of an order, prefixed with the order's id and date.

    The prefix reminds the user to revise the remark. When a copy is copied
    again, the new prefix is put in front of the old one.

    Parameters
    ----------
    order : ObservationRequest
        Order that is copied.

    Returns
    -------
    str
        ``"Antragskopie von #123 vom 28.01.2027: <remark>"``, without the colon if the order
        has no remark.
    """
    remark = (order.remark or '').strip()
    prefix = f'Antragskopie von #{order.id} vom {order.request_date:%d.%m.%Y}'
    return f'{prefix}: {remark}' if remark else prefix


def copy_order_form_data(order, user):
    """Return the data that fill the new-order form with a copy of an order.

    Nothing is saved: like a new order, the copy is stored only when the user
    saves the form, and only then gets its date and reservation. The copy
    therefore starts without a date. Poweruser and remark are always copied,
    the remark with a prefix (see ``copied_remark``); for an order of another
    user, the participants become the user.
    ``lights_path`` belongs to the feedback and is not part of the order form.

    Parameters
    ----------
    order : ObservationRequest
        Order to copy; whether the user may copy it is checked by the caller
        (see ``can_copy_order``).
    user : User
        The user who copies, usually ``current_user``.

    Returns
    -------
    tuple of (dict, list of int)
        Data for ``form.process(data=...)`` (keys ``head`` and ``positions``)
        and the block number of each position, for ``group_blocks``.
    """
    head = {
        "requester_name": order.name if order.user_id == user.id else user.display_name(),
        "observatory_name": str(order.request_observatory_id),
        "poweruser_name": str(order.request_poweruser_id) if order.request_poweruser_id else "",
        "request_type": order.request_type,
        "remark": copied_remark(order),
    }
    positions = (
        ObservationRequestPosition.query.filter_by(observation_request_id=order.id)
        .order_by(
            ObservationRequestPosition.block_no,
            ObservationRequestPosition.row_in_block,
            ObservationRequestPosition.row_no,
            ObservationRequestPosition.id,
        )
        .all()
    )
    if not positions:
        positions = default_positions(order.request_observatory_id)
    block_numbers = [getattr(pos, "block_no", 1) or 1 for pos in positions]
    return {"head": head, "positions": position_data(positions)}, block_numbers


# --------------------------------------------------------------------------
# Löschen eines Antrags
# --------------------------------------------------------------------------

def delete_order_service(order_id):
    order = ObservationRequest.query.get_or_404(order_id)
    reservation=ObservatoryReservation.query.filter_by(observation_request_id=order_id).first()
    try:
        if reservation:
            db.session.delete(reservation)
            db.session.commit()
        db.session.delete(order)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        reference = error_reference()
        log.exception('[%s] Antrag %s konnte nicht gelöscht werden', reference, order_id)
        return 1, error_message('Der Antrag konnte nicht gelöscht werden', reference)
    return 0, "Antrag \nerfolgreich\n gelöscht."

# --------------------------------------------------------------------------
# Suche nach Objekt in Katalogen, Rückgabe des gefundenen Datensatzes
# --------------------------------------------------------------------------

def catalogue_search_key(sky_object):
    """Normalise an object name for the catalogue search.

    Upper case, without blanks or separators and without leading zeros of
    the number: ``'ngc 0224'`` -> ``'NGC224'``, ``'Sh2-155'`` -> ``'SH2155'``.

    Parameters
    ----------
    sky_object : str or None
        Name as entered by the user.

    Returns
    -------
    str
        Normalised name, compared with ``_normalised_catalogue_name``.
    """
    key = re.sub(r'[\W_]', '', sky_object or '', flags=re.UNICODE).upper()
    return re.sub(r'(?<=[A-Z])0+(?=\d)', '', key)


def _normalised_catalogue_name():
    """SQL expression of ``Catalogue.name`` in the form of ``catalogue_search_key``."""
    return func.replace(
        func.replace(
            func.replace(func.upper(Catalogue.name), '-', ''),
            ' ',
            ''
        ),
        '.',
        ''
    )


def catalogue_query(sky_object):
    """Return the catalogue entry whose name matches exactly, or ``None``."""
    norm_name = catalogue_search_key(sky_object)
    if not norm_name:
        return None
    return Catalogue.query.filter(_normalised_catalogue_name() == norm_name).first()


def catalogue_search(sky_object, limit=10):
    """Return catalogue entries whose name starts with the input.

    Used for the completion while typing. Shorter names come first, so that
    ``M1`` lists ``M 1`` before ``M 101``.

    Parameters
    ----------
    sky_object : str
        Beginning of the name as entered by the user.
    limit : int, optional
        Maximum number of entries, default 10.

    Returns
    -------
    list of Catalogue
        Empty for an empty input.
    """
    norm_name = catalogue_search_key(sky_object)
    if not norm_name:
        return []
    return (
        Catalogue.query
        .filter(_normalised_catalogue_name().like(norm_name + '%'))
        .order_by(func.length(Catalogue.name), Catalogue.name)
        .limit(limit)
        .all()
    )

# ------------------------------------------------------------------------------------------------------
# Ergänzung der zu einer Liste von Objekten gehörenden Koordinaten, Rückgabe in Stunden, Minuten und so
# ------------------------------------------------------------------------------------------------------
#from astropy.coordinates import SkyCoord
#from astropy import units as u

def resolve_coordinates_service( orderpositions ):
    count = len(orderpositions)
    resolved = 0
    ambigious = 0
    for item in orderpositions:
        if not item.target_coordinates_lock.data :
            norm_object  = re.sub(r'[^\w]', '', item.target.data, flags=re.UNICODE).upper()
            coordinates = catalogue_query(norm_object)
            if coordinates:
# Mit Astropy
#                item.target_coordinates.data = SkyCoord(ra=coordinates.ra * u.degree, dec=coordinates.dec * u.degree)
                item.target_coordinates.data = format_coordinates(coordinates.ra, coordinates.dec)
                resolved += 1
            else:
                ambigious += 1
                # keine Platzhalter wie '???' speichern: unbekannte Koordinaten bleiben leer
                item.target_coordinates.data = ''

    return orderpositions, count, resolved, ambigious

import calendar
from webapp.model.db import ObservationRequest, ObservationRequestPosition

# ------------------------------------------------------------------
# User preference laden  ( könnte besser ins User Modul )
# ------------------------------------------------------------------
def get_user_preference_service(user_id, key, default=None):
    if not key:
        raise ValueError("Parameter 'key' is required")
    pref = UserPreferences.query.filter_by(user_id=user_id, key=key).first()
    return pref.value if pref else default

# ------------------------------------------------------------------
# User preference speichern
# ------------------------------------------------------------------

def set_user_preference_service(user_id, key, value):
    if not key:
        raise ValueError("Parameter 'key' is required")
    pref = UserPreferences.query.filter_by(user_id=user_id, key=key).first()
    if not pref:
        pref = UserPreferences(user_id=current_user.id, key=key)
        db.session.add(pref)
    pref.value = str(value)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        reference = error_reference()
        log.exception('[%s] Benutzereinstellung %s von Benutzer %s konnte nicht gespeichert werden',
                      reference, key, user_id)
        return 1, error_message('Die Einstellung konnte nicht gespeichert werden', reference)
    return 0, None


# ----------------------------------------------------------------------------
#  Mondphasenberechnung
# ----------------------------------------------------------------------------

def moon_phases(year, month):
    # Referenz-Neumond: 25. Juni 2025, 12:31 UTC
    ref_new_moon = datetime(2025, 6, 25, 12, 31)
    synodic_month = 29.53059  # mittlere synodische Periode in Tagen

    # Start und Ende des Monats
    start_date = datetime(year, month, 1)
    if month == 12:
        end_date = datetime(year + 1, 1, 1)
    else:
        end_date = datetime(year, month + 1, 1)

    # Suche nach Neumond und Vollmond im gewünschten Monat
    new_moon_days = set()    # mond unbeleuchtet
    phase1_moon_days = set() # mond 25% beleuchtet
    phase2_moon_days = set() # mond 50% beleuchtet
    phase3_moon_days = set() # mond 75% beleuchtet
    full_moon_days = set() # mond 100% beleuchtet
    phase5_moon_days = set() # mond 75% beleuchtet
    phase6_moon_days = set() # mond 50% beleuchtet
    phase7_moon_days = set() # mond 25% beleuchtet

    # Wir durchsuchen einen Zeitraum von 2 Monaten um den Zielmonat herum
    days_before = 30
    search_start = start_date - timedelta(days=days_before)
    search_end = end_date + timedelta(days=days_before)

    # Berechne die Zahl k für den nächsten Neumond nach Referenz
    k = int((search_start - ref_new_moon).days / synodic_month)
    while True:
        # Zeitpunkt des k-ten Neumonds
        new_moon = ref_new_moon + timedelta(days=k * synodic_month)
        if new_moon > search_end:
            break
        # Neumond im Zielmonat?
        if new_moon.year == year and new_moon.month == month:
            new_moon_days.add(new_moon.day)
        # 1/4 Mond
        phase1_moon = new_moon + timedelta(days=synodic_month * 1 / 8)
        if phase1_moon.year == year and phase1_moon.month == month:
            phase1_moon_days.add(phase1_moon.day)
        # 1/2 Mond
        phase2_moon = new_moon + timedelta(days=synodic_month * 2 / 8)
        if phase2_moon.year == year and phase2_moon.month == month:
            phase2_moon_days.add(phase2_moon.day)
        # 3/4 Mond
        phase3_moon = new_moon + timedelta(days=synodic_month * 3 / 8)
        if phase3_moon.year == year and phase3_moon.month == month:
            phase3_moon_days.add(phase3_moon.day)
        # full moon
        full_moon = new_moon + timedelta(days=synodic_month / 2)
        if full_moon.year == year and full_moon.month == month:
            full_moon_days.add(full_moon.day)
        # 3/4 Mond (abnehmend)
        phase5_moon = new_moon + timedelta(days=synodic_month * 5 / 8)
        if phase5_moon.year == year and phase5_moon.month == month:
            phase5_moon_days.add(phase5_moon.day)
        # 1/2 Mond (abnehmend)
        phase6_moon = new_moon + timedelta(days=synodic_month * 6 / 8)
        if phase6_moon.year == year and phase6_moon.month == month:
            phase6_moon_days.add(phase6_moon.day)
        # 1/4 Mond (abnehmend)
        phase7_moon = new_moon + timedelta(days=synodic_month * 7 / 8)
        if phase7_moon.year == year and phase7_moon.month == month:
            phase7_moon_days.add(phase7_moon.day)

        k += 1

    return (new_moon_days, phase1_moon_days, phase2_moon_days, phase3_moon_days,
            full_moon_days, phase5_moon_days, phase6_moon_days, phase7_moon_days)

# ------------------------------------------------------------------------------------------------------
# Kalender, der die gebuchten und in Planung befindlichen Tage sowohl Voll- und Neumond Tage in einem
# vorgegebenen Monat darstellt.
# ------------------------------------------------------------------------------------------------------

def calendar_service(year, month, observatory_id=None):
    """Collect the reserved days and moon phases of one month.

    :param year: year of the month to show.
    :param month: month to show, 1-12.
    :param observatory_id: only count reservations of this observatory;
        ``None`` counts the reservations of all observatories.
    :return: tuple of the month calendar, planned and approved days and the
        days of the eight moon phases.
    """
    query = ObservatoryReservation.query.filter(
        db.extract('year', ObservatoryReservation.date) == year,
        db.extract('month', ObservatoryReservation.date) == month,
    )
    if observatory_id is not None:
        query = query.filter(ObservatoryReservation.observatory_id == observatory_id)
    reservations = query.all()
    approved_days = set()
    planned_days = set()
    # gebuchte Tage
    for request in reservations:
        if request.is_booked() or request.is_frozen():
            approved_days.add(request.date.day)
        elif not request.is_expired():
            planned_days.add(request.date.day)

    # hier einfach ausgerechnet. Besser mit astropy?
    (new_moon_days, phase1_moon_days, phase2_moon_days, phase3_moon_days,
     full_moon_days, phase5_moon_days, phase6_moon_days, phase7_moon_days) = moon_phases(year, month)

    cal = calendar.monthcalendar(year, month)
    return (cal, planned_days, approved_days,
            new_moon_days, phase1_moon_days, phase2_moon_days, phase3_moon_days,
            full_moon_days, phase5_moon_days, phase6_moon_days, phase7_moon_days)



def calendar_day_service(day, observatory_id=None):
    """Collect the occupancy details of one calendar day.

    Uses the same rule as ``calendar_service``: expired reservations do not
    count.

    :param day: the ``date`` to look at.
    :param observatory_id: only look at this observatory; ``None`` looks at
        all observatories.
    :return: list of dicts (sorted by observatory name) with the keys
        ``observatory`` (name), ``owner`` and ``poweruser`` (display names or
        ``None``), ``objects`` (target names without duplicates and empty
        entries) and ``remark``.
    """
    query = ObservatoryReservation.query.filter(
        ObservatoryReservation.date >= datetime.combine(day, time.min),
        ObservatoryReservation.date < datetime.combine(day + timedelta(days=1), time.min),
    )
    if observatory_id is not None:
        query = query.filter(ObservatoryReservation.observatory_id == observatory_id)
    entries = []
    for reservation in query.all():
        if reservation.is_expired():
            continue
        order = db.session.get(ObservationRequest, reservation.observation_request_id)
        if order is None:
            continue
        owner = db.session.get(User, order.user_id)
        poweruser = db.session.get(User, order.request_poweruser_id) if order.request_poweruser_id else None
        targets = [(pos.target or "").strip() for pos in order.positions]
        entries.append({
            "observatory": db.session.get(Observatory, reservation.observatory_id).name,
            "owner": owner.display_name() if owner else None,
            "poweruser": poweruser.display_name() if poweruser else None,
            "objects": list(dict.fromkeys(t for t in targets if t)),
            "remark": order.remark,
        })
    return sorted(entries, key=lambda e: e["observatory"])



# --------------------------------------------------------------------------
# Antragskopf und Positionen aus dem Formular übernehmen.
# Gemeinsam genutzt von create_order.actionhandler (neuer Antrag) und
# edit_order_pos.edit_order_pos (bestehender Antrag).
# --------------------------------------------------------------------------
def default_positions(observatory_id):
    """Return a list with one default position matching the observatory.

    :param observatory_id: id of the observatory, may be ``None``.
    :return: list with one unsaved ``ObservationRequestPosition`` that uses
        the first telescope and filter set of the observatory.
    """
    position_items = init_new_orderpos_service()
    telescopes = telescope_query(observatory_id)
    if telescopes:
        position_items[0].telescope_id = telescopes[0].id
        filtersets = filterset_query(telescopes[0].id)
        if filtersets:
            position_items[0].filterset_id = filtersets[0].id
    position_items[0].block_no = 1
    position_items[0].row_in_block = 1
    return position_items


def filterset_quantities():
    """Return the number of filters of every filter set.

    Used by ``exposure-times.js`` to calculate the time of each row and the
    total time of each block.

    Returns
    -------
    dict
        ``{filterset_id: quantity}``; ``quantity`` is at least 1.
    """
    return {fs.id: max(fs.quantity or 1, 1) for fs in Filterset.query.all()}


def position_data(position_items):
    """Convert positions into the data dicts of ``form.positions``.

    The coordinates come from ``ra_deg``/``dec_deg``; positions saved before
    these columns existed fall back to ``target_coordinates`` and
    ``ra_h`` … ``dec_s``.

    Parameters
    ----------
    position_items : iterable of ObservationRequestPosition
        The positions to convert.

    Returns
    -------
    list of dict
        Data for ``form.process(data={"positions": ...})``.
    """
    return [_position_dict(pos) for pos in position_items]


def _position_dict(pos):
    """Return the form data of one position, see ``position_data``."""
    if pos.ra_deg is not None and pos.dec_deg is not None:
        coordinates = {
            "target_coordinates": format_coordinates(pos.ra_deg, pos.dec_deg),
            **coordinate_parts(pos.ra_deg, pos.dec_deg),
        }
    else:
        coordinates = {
            "target_coordinates": pos.target_coordinates,
            "ra_h": pos.ra_h, "ra_m": pos.ra_m, "ra_s": pos.ra_s,
            "dec_sign": pos.dec_sign, "dec_d": pos.dec_d, "dec_m": pos.dec_m, "dec_s": pos.dec_s,
        }
    return {
        "telescope_id": pos.telescope_id,
        "target": pos.target,
        "filterset_id": pos.filterset_id,
        "target_objecttype": pos.target_objecttype,
        **coordinates,
        "target_coordinates_lock": pos.target_coordinates_lock != "0",
        # nur zur Anzeige (Haken "Eigene Koordinaten"); beim Speichern neu bestimmt
        "coordinate_source": pos.coordinate_source,
        "exposure_count": pos.exposure_count,
        "exposure_time": pos.exposure_time,
        "mosaic": bool(getattr(pos, "mosaic", False)),
        "mosaic_panel": pos.mosaic_panel,
        "exposure_starttime": pos.exposure_starttime,
        "exposure_gain": pos.exposure_gain,
        "exposure_offset": pos.exposure_offset,
        "exposure_dither": pos.exposure_dither,
        "exposure_focus": pos.exposure_focus,
    }


def group_blocks(block_numbers):
    """Build the block structure the template ``edit_order_pos.html`` expects.

    :param block_numbers: block number of each position, in form order.
    :return: ``[{"block_no": int, "row_indices": [...]}, ...]``; the row
        indices refer to the global list ``form.positions``.
    """
    blocks = []
    current_block = None
    for global_idx, bno in enumerate(block_numbers):
        if current_block is None or current_block["block_no"] != bno:
            current_block = {"block_no": bno, "row_indices": []}
            blocks.append(current_block)
        current_block["row_indices"].append(global_idx)
    return blocks


def _posted_int(form_data, key):
    """Read an integer from posted form data, ``1`` if missing or invalid."""
    try:
        return int(form_data.get(key, "1"))
    except ValueError:
        return 1


def posted_block_numbers(form_data, count):
    """Read the block numbers of the posted positions.

    The values come from the hidden inputs ``positions-<idx>-block_no`` that
    the flattening javascript of ``edit_order_pos.html`` creates.

    :param form_data: posted form data, usually ``request.form``.
    :param count: number of positions in the form.
    :return: list of ``count`` block numbers; ``1`` for missing values.
    """
    return [_posted_int(form_data, f"positions-{idx}-block_no") for idx in range(count)]


def set_position_choices(form, observatory_id):
    """Set the telescope and filter set choices of all positions.

    :param form: ``ObservationRequestPositionsForm`` with its positions.
    :param observatory_id: id of the observatory whose telescopes are offered.
    """
    tel_choices = [(x.id, x.name) for x in telescope_query(observatory_id)]
    for pos_form in form.positions:
        pos_form.telescope_id.choices = tel_choices
        selected_telescope_id = pos_form.telescope_id.data
        fs_choices = filterset_query(selected_telescope_id) if selected_telescope_id else []
        if not pos_form.filterset_id.data:
            pos_form.filterset_id.choices = [("", "Auswählen")] + [(x.id, x.name) for x in fs_choices]
        else:
            pos_form.filterset_id.choices = [(x.id, x.name) for x in fs_choices]


def apply_head(order_head, head_form):
    """Copy the editable head fields from the form into the order.

    Sets date, observatory, desired power user, type and remark. The
    requester name and the reservation are left to the caller.

    :param order_head: ``ObservationRequest`` to update (not committed).
    :param head_form: the ``head`` subform of ``ObservationRequestPositionsForm``.
    """
    order_head.request_date = head_form.request_date.data
    order_head.request_observatory_id = head_form.observatory_name.data
    poweruser_index = head_form.poweruser_name.data
    if poweruser_index:
        poweruser = next((name for i, name in head_form.poweruser_name.choices if i == poweruser_index), None)
        # poweruser now holds the display_name, not the name of the power user
        for pwuser in User.by_role('poweruser'):
            if pwuser.display_name() == poweruser:
                order_head.request_poweruser_id = pwuser.id
                break
    order_head.request_type = head_form.request_type.data
    order_head.remark = head_form.remark.data


def is_mosaic(mosaic, mosaic_panel):
    """Tell whether a position is a mosaic: checkbox set or panel number > 0."""
    return bool(mosaic) or (mosaic_panel or 0) > 0


def block_mosaic(position_forms, block_numbers):
    """Determine mosaic and panel number of each block from its rows.

    A block is a mosaic if one of its rows has ``mosaic`` or a panel number
    > 0; the panel number is the first one > 0 of its rows.

    Parameters
    ----------
    position_forms : iterable of Form
        Subforms of the positions (``form.positions``).
    block_numbers : iterable of int
        Block number of each position, same order.

    Returns
    -------
    dict
        Block number -> ``(mosaic, mosaic_panel)``; panel ``None`` if no
        number > 0 is given.
    """
    result = {}
    for pos_form, block_no in zip(position_forms, block_numbers):
        mosaic, panel = result.get(block_no, (False, None))
        row_panel = pos_form.mosaic_panel.data
        if panel is None and (row_panel or 0) > 0:
            panel = row_panel
        result[block_no] = (mosaic or is_mosaic(pos_form.mosaic.data, row_panel), panel)
    return result


def save_positions_service(form, order_id, form_data):
    """Replace the positions of an order with the posted ones.

    Adds the new positions to the session but does not commit.

    The coordinates are stored as ``ra_deg``/``dec_deg`` with their
    ``coordinate_source``, determined here and not taken from the browser
    (see ``coordinates.resolve_coordinates``): catalogue coordinates, also
    when the requester entered exactly them, give ``openngc``, other entered
    coordinates ``user``, and without both nothing is stored. Until the old
    columns are removed, ``target_coordinates`` and ``ra_h`` … ``dec_s`` are
    written from the same values; ``target_coordinates_lock`` is stored as
    posted.

    Parameters
    ----------
    form : ObservationRequestPositionsForm
        Form with the posted positions.
    order_id : int
        Id of the order the positions belong to.
    form_data : werkzeug.datastructures.MultiDict
        Posted form data, usually ``request.form``; provides ``block_no`` and
        ``row_in_block`` of each position.
    """
    ObservationRequestPosition.query.filter_by(observation_request_id=order_id).delete()

    block_numbers = posted_block_numbers(form_data, len(form.positions))
    mosaic_of_block = block_mosaic(form.positions, block_numbers)
    catalogue_entries = {}  # Objektname -> Katalogeintrag; alle Zeilen eines Blocks teilen ihn
    for idx, pos_form in enumerate(form.positions):
        mosaic, mosaic_panel = mosaic_of_block[block_numbers[idx]]
        row_in_block = _posted_int(form_data, f"positions-{idx}-row_in_block")

        # "(*)" zeigt das Formular nur an (eigene Koordinaten); gespeichert wird der Name ohne
        target = strip_marker(pos_form.target.data)
        if target not in catalogue_entries:
            catalogue_entries[target] = catalogue_query(target or '')
        ra_deg, dec_deg, coordinate_source = resolve_coordinates(
            pos_form.target_coordinates.data, catalogue_entries[target])

        # target_coordinates_lock: DB ist VARCHAR(1)
        # -> konsistent als "0"/"1" speichern, damit GET ( != "0") stimmt
        lock_val = pos_form.target_coordinates_lock.data
        if isinstance(lock_val, str):
            lock_db = lock_val
        else:
            lock_db = "1" if lock_val else "0"

        db.session.add(
            ObservationRequestPosition(
                row_no=idx + 1,
                block_no=block_numbers[idx],
                row_in_block=row_in_block,
                observation_request_id=order_id,
                telescope_id=pos_form.telescope_id.data,
                target=target,
                filterset_id=pos_form.filterset_id.data,
                target_objecttype=pos_form.target_objecttype.data,
                ra_deg=ra_deg,
                dec_deg=dec_deg,
                coordinate_source=coordinate_source,
                # alte Spalten aus denselben Werten, bis sie entfernt werden
                target_coordinates=format_coordinates(ra_deg, dec_deg),
                target_coordinates_lock=lock_db,
                **coordinate_parts(ra_deg, dec_deg),
                exposure_count=pos_form.exposure_count.data,
                exposure_time=pos_form.exposure_time.data,
                # Mosaik und Panel gelten für den ganzen Block
                mosaic=mosaic,
                mosaic_panel=mosaic_panel,
                exposure_starttime=pos_form.exposure_starttime.data,
                exposure_gain=pos_form.exposure_gain.data,
                exposure_offset=pos_form.exposure_offset.data,
                exposure_dither=pos_form.exposure_dither.data,
                exposure_focus=pos_form.exposure_focus.data,
            )
        )


def submit_order_service(order_id):
    """Submit an order for approval and freeze its reservation.

    :param order_id: id of the order to submit.
    :return: list of ``(message, category)`` tuples for ``flash()``; empty
        if everything worked.
    """
    messages = []
    order_head = ObservationRequest.query.get(order_id)
    order_head.status = ORDER_STATUS_WAITING
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        messages.append((
            f"Es ist ein Fehler aufgetreten: {e}. Bitte melden Sie sich beim Systemadministrator.",
            "danger",
        ))

    reservation = ObservatoryReservation.query.filter_by(observation_request_id=order_id).first()
    if reservation:
        try:
            reservation.freeze()
            db.session.add(reservation)
            db.session.commit()
        except Exception:
            db.session.rollback()
            messages.append((
                "Die Reservierung ist bereits abgelaufen und kann nicht mehr aufrechterhalten werden.",
                "warning",
            ))
    return messages


def future_date_error(request_date):
    """Check that the requested date lies in the future.

    The calendar picker only offers future days, but the server must not rely
    on it: a saved order can be reopened and posted with any date.

    :param request_date: requested date (``date`` or ``datetime``) or ``None``.
    :return: message for the user, or ``None`` if the date is fine or missing
        (a missing date is reported separately).
    """
    if not request_date:
        return None
    day = request_date.date() if isinstance(request_date, datetime) else request_date
    if day <= date.today():
        return "Das Datum muss in der Zukunft liegen. Bitte wähle über den Button „Kalender“ ein anderes Datum aus."
    return None


def order_form_errors(form):
    """Check the posted order form for data the database needs.

    The form is not validated with WTForms, so missing values would only show
    up as database errors when saving.

    Parameters
    ----------
    form : ObservationRequestPositionsForm
        Form with the posted data.

    Returns
    -------
    list of str
        Messages for the user; empty if the order can be saved.
    """
    errors = []
    if not form.head.request_date.data:
        errors.append("Bitte wähle über den Button „Kalender“ ein Datum aus.")
    elif date_error := future_date_error(form.head.request_date.data):
        errors.append(date_error)
    if not form.head.observatory_name.data:
        errors.append("Bitte wähle ein Observatorium aus.")
    if any(not pos_form.telescope_id.data for pos_form in form.positions):
        errors.append("Bitte wähle in jeder Aufnahmezeile ein Teleskop aus.")
    # Objektname ist Pflicht; Katalogtreffer und Koordinaten sind es nicht
    if any(not (strip_marker(pos_form.target.data) or "").strip() for pos_form in form.positions):
        errors.append("Bitte gib in jedem Block einen Objektnamen an.")
    # PostgreSQL lehnt längere Texte ab; Grenze aus der Spaltendefinition
    remark_length = len(form.head.remark.data or "")
    remark_limit = ObservationRequest.remark.type.length
    if remark_length > remark_limit:
        errors.append(f"Die Anmerkungen sind mit {remark_length} Zeichen zu lang. "
                      f"Bitte kürze sie auf höchstens {remark_limit} Zeichen.")
    return errors


DATE_TAKEN_MESSAGE = "Der {date} ist bereits reserviert. Bitte wähle ein anderes Datum."
SAVE_FAILED_MESSAGE = (
    "{what} konnte nicht gespeichert werden (Fehler-Referenz {reference}). "
    "Bitte versuche es erneut oder wende dich mit dieser Referenz an den Administrator."
)
ERROR_MESSAGE = "{text} (Fehler-Referenz {reference}). Bitte wende dich mit dieser Referenz an den Administrator."


def error_reference():
    """Return a short id that links a message for the user to its log entry.

    :return: 8 hex characters, e.g. ``"3f9a1c0b"``.
    """
    return uuid.uuid4().hex[:8]


def save_failed_message(what, reference):
    """Build the message shown when saving failed for an unexpected reason.

    :param what: what could not be saved, e.g. ``"Der Antrag"``.
    :param reference: value of :func:`error_reference`, also written to the log.
    :return: message for ``flash()``.
    """
    return SAVE_FAILED_MESSAGE.format(what=what, reference=reference)


def error_message(text, reference):
    """Build a message for an unexpected error: what failed plus the error reference.

    The exception text itself is never shown to the user; it goes to the log
    together with the same reference.

    :param text: what failed, e.g. ``"Der Antrag konnte nicht gelöscht werden"``.
    :param reference: value of :func:`error_reference`, also written to the log.
    :return: message for ``flash()`` or a JSON error.
    """
    return ERROR_MESSAGE.format(text=text, reference=reference)


def reservation_error_message(exc, requested_date, reference):
    """Explain why committing a reservation failed.

    :param exc: the exception raised by ``db.session.commit()``.
    :param requested_date: the requested date (``date`` or ``datetime``).
    :param reference: value of :func:`error_reference`, also written to the log.
    :return: message for ``flash()``; names the date if it is already taken.
    """
    if isinstance(exc, IntegrityError) and "observatory_reservation.date" in str(exc.orig):
        return DATE_TAKEN_MESSAGE.format(date=requested_date.strftime('%d.%m.%Y'))
    return save_failed_message("Die Reservierung", reference)


def prepare_reservation_service(order_head):
    """Create or update the reservation of an order for its requested date.

    Each date can be reserved only once per observatory (unique constraint on
    ``observatory_id`` and ``date``). A reservation of another order for the
    same date and observatory blocks it as long as it is valid; an expired one
    is deleted, because the calendar already shows its date as free.

    Adds the reservation to the session but does not commit.

    :param order_head: ``ObservationRequest`` with ``id``, ``request_date``
        and ``request_observatory_id`` set.
    :return: ``(reservation, message)``; ``reservation`` is ``None`` and
        ``message`` explains why if the date cannot be reserved.
    """
    observatory = Observatory.query.get(order_head.request_observatory_id) \
        if order_head.request_observatory_id else None
    if not order_head.request_date or observatory is None:
        return None, "Bitte wähle Datum und Observatorium aus."

    reservation_date = ObservatoryReservation.date_sanitize(order_head.request_date)
    # The column is stored as "YYYY-MM-DD 00:00:00.000000"; compare with a
    # datetime, a plain date would be compared as "YYYY-MM-DD" and never match.
    day = reservation_date.date() if isinstance(reservation_date, datetime) else reservation_date
    other = ObservatoryReservation.query.filter(
        ObservatoryReservation.date == datetime.combine(day, time.min),
        ObservatoryReservation.observatory_id == observatory.id,
        ObservatoryReservation.observation_request_id != order_head.id,
    ).first()
    if other is not None:
        if not other.is_expired():
            return None, DATE_TAKEN_MESSAGE.format(date=day.strftime('%d.%m.%Y'))
        db.session.delete(other)
        db.session.flush()  # free the date before the new row is written

    reservation = ObservatoryReservation.query.filter_by(observation_request_id=order_head.id).first()
    if reservation is None:
        reservation = ObservatoryReservation(reservation_date, observatory, order_head)
    else:
        reservation.set_observatory(observatory).set_date(reservation_date)
    db.session.add(reservation)
    return reservation, None


def archive_cutoff():
    """Return the first request date that is not archived yet.

    Returns
    -------
    datetime.date
        Orders with an earlier request date belong to the archive, all others to
        the order overview.
    """
    return date.today() - timedelta(days=ARCHIVE_AFTER_DAYS)


def is_archived(order):
    """Tell whether an order is too old for the overview and thus read-only.

    Parameters
    ----------
    order : ObservationRequest
        Order to check.

    Returns
    -------
    bool
        True if the request date is before :func:`archive_cutoff`.
    """
    return order.request_date.date() < archive_cutoff()


def can_edit_order(order, user):
    """Tell whether a user may edit an order.

    Only the requester (or an admin) may edit, and only while the order is a
    draft and not archived (see :func:`is_archived`). A rejected or archived order
    stays as it is; it can be copied into a new draft.

    :param order: ``ObservationRequest`` to check.
    :param user: the user, usually ``current_user``.
    :return: ``True`` if the user may open the edit page of the order.
    """
    if order.user_id != user.id and not user.has_role(USER_ROLE_ADMIN):
        return False
    return order.status == ORDER_STATUS_CREATED and not is_archived(order)


def night_label(day):
    """Return the night that begins on ``day`` as ``"23./24.01.2027"``.

    Across a month or year boundary the parts are written out, e.g.
    ``"31.01./01.02.2027"`` or ``"31.12.2026/01.01.2027"``.
    """
    following = day + timedelta(days=1)
    if day.year != following.year:
        return f"{day:%d.%m.%Y}/{following:%d.%m.%Y}"
    if day.month != following.month:
        return f"{day:%d.%m.}/{following:%d.%m.%Y}"
    return f"{day:%d.}/{following:%d.%m.%Y}"


def reservation_info(reservation):
    """Return the night of an order's reservation and its deadline for the display.

    Only the order has a status in the view; the reservation contributes the night
    and, while it is only noted (``RESERVED``), the time it lapses.

    :param reservation: ``ObservatoryReservation`` or ``None``.
    :return: ``None`` without reservation, else a dict with ``night``
        (``"23./24.01.2027"``), ``valid_until`` (``"25.01.2027 um 12:00"`` while only
        noted, else ``None``) and ``expired`` (``True`` if that time has passed or
        the reservation has expired).
    """
    if reservation is None:
        return None
    noted = reservation.status == ObservatoryReservation.Status.RESERVED.name
    deadline = reservation.reservation_exp if noted else None
    # Frist vorbei: nur anzeigen, die Reservierung hier nicht ändern
    expired = (reservation.status == ObservatoryReservation.Status.EXPIRED.name
               or (deadline is not None and deadline < datetime.now()))
    return {
        'night': night_label(reservation.date),
        'valid_until': deadline.strftime('%d.%m.%Y um %H:%M') if deadline else None,
        'expired': expired,
    }


def order_header(order):
    """Collect the data of the page header of an order or a feedback.

    Used by the read view of an order and by the feedback form (macros in
    ``templates/order_header.html``). A feedback is a copy of the order without
    its own reservation; its night then comes from ``request_date``.

    Meant for detail pages: it runs one query each for users, observatory and
    reservation, so it is not suited for lists of many orders.

    :param order: ``ObservationRequest`` (order or feedback copy).
    :return: dict with ``user``, ``pu_user``, ``observatory`` (each may be
        ``None``; the place is ``observatory.short_label``), ``night`` (``"23./24.01.2027"`` or ``None``), ``reservation``
        (see :func:`reservation_info`), ``status_label``, ``request_type_label`` and
        ``remark_lines`` (non-empty lines of the remark).
    """
    observatory = db.session.get(Observatory, order.request_observatory_id) if order.request_observatory_id else None
    reservation = reservation_info(
        ObservatoryReservation.query.filter_by(observation_request_id=order.id).first())
    request_night = night_label(order.request_date) if order.request_date else None
    remark_lines = [line.strip() for line in (order.remark or '').splitlines() if line.strip()]
    return {
        'user': db.session.get(User, order.user_id) if order.user_id else None,
        'pu_user': db.session.get(User, order.request_poweruser_id) if order.request_poweruser_id else None,
        'observatory': observatory,
        'night': reservation['night'] if reservation else request_night,
        'reservation': reservation,
        'status_label': order.status_label,
        # Antragstyp als Text ("B" -> "Beobachtung"); unbekannte Typen unverändert
        'request_type_label': dict(REQUEST_CHOICES).get(order.request_type, order.request_type),
        'remark_lines': remark_lines,
    }


def position_blocks(positions):
    """Group the positions of an order into blocks for the read view.

    Blocks follow ``block_no``, the rows inside a block ``row_in_block``.

    :param positions: iterable of ``ObservationRequestPosition`` of one order.
    :return: list with one list of rows per block.
    """
    rows_by_block = {}
    for pos in sorted(positions, key=lambda p: ((p.block_no or 1), (p.row_in_block or 1), p.row_no or 0)):
        rows_by_block.setdefault(pos.block_no or 1, []).append(pos)
    return list(rows_by_block.values())

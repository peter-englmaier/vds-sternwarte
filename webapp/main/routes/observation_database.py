"""Beobachtungsdatenbank: alle abgeschlossenen Beobachtungen mit Suche, Spaltenfiltern und Sortierung.

Routes::

    URL                         Endpunkt                     Methoden
    /observationlist_complete   main.observation_database   GET
"""
import re
from datetime import date, datetime, time, timedelta

from flask import abort, g, render_template, request
from flask_login import current_user, login_required

from webapp.main import main
from webapp.main.openngc import object_names
from webapp.model.db import User
from webapp.orders.constants import UNKNOWN_PERSON_LABEL, USER_ROLE_ADMIN, USER_ROLE_USER
from webapp.orders.feedbackservice import can_edit_feedback
from webapp.orders.lights_storage import browse_url
from webapp.users.utils import role_required


MONTH_NAMES = (
    'Januar', 'Februar', 'März', 'April',
    'Mai', 'Juni', 'Juli', 'August',
    'September', 'Oktober', 'November', 'Dezember',
)

# Sortierung: Schlüssel -> (Beschriftung, absteigend als Standard)
SORT_CHOICES = {
    'request': ('Antrags-ID', True),
    'date': ('Datum', True),
    'target': ('Objekt', False),
    'rubrik': ('Rubrik', False),
    'remark': ('Bemerkung', False),
    'action': ('Aktion', False),
    'mosaic': ('Mosaik', False),
    'exptime': ('Belichtung', True),
    'filter': ('Filter', False),
    'directory': ('Verzeichnis', False),
    'count': ('Bildanzahl', True),
    'observatory': ('Observatorium', False),
    'telescope': ('Teleskop', False),
    'imager': ('Antragsteller', False),
    'observer': ('Observer', False),
}


# Spaltenfilter in der Tabellenkopfzeile: Schlüssel -> Beschriftung.
# URL-Parameter cf_<Schlüssel>, mehrfach möglich; EMPTY_VALUE steht für leere Zellen.
COLUMN_FILTERS = {
    'action': 'Aktion',
    'request': 'Antrags-ID',
    'date': 'Datum',
    'observatory': 'Observatorium',
    'target': 'Objekt',
    'mosaic': 'Mosaik',
    'rubrik': 'Rubrik',
    'telescope': 'Teleskop',
    'exptime': 'Bel. [s]',
    'count': 'Anzahl',
    'filter': 'Filter',
    'imager': 'Antragsteller',
    'observer': 'Observer',
    'directory': 'Verzeichnis',
    'remark': 'Bemerkung',
}
EMPTY_VALUE = '(Leer)'
# Spalte PU ohne PowerUser: eigener Wert statt "(Leer)"
UNKNOWN_PERSON = UNKNOWN_PERSON_LABEL


def can_edit(feedback):
    """Darf der angemeldete Benutzer die Rückmeldung korrigieren (Stift)?

    Dieselbe Regel wie in der Bearbeiten-Route (``can_edit_feedback``). Der
    Admin-Status wird einmal je Request ermittelt und in ``g`` gemerkt.
    """
    if 'feedback_is_admin' not in g:
        g.feedback_is_admin = current_user.has_role(USER_ROLE_ADMIN)
    return can_edit_feedback(feedback, current_user, g.feedback_is_admin)


# Filter der Spalte Aktion: zwei unabhängige Häkchen. Jedes gewählte schränkt ein,
# keines gewählt = alle Zeilen.
ACTION_WITH_REQUEST = 'Mit Antrag'
ACTION_EDITABLE = 'Editierbar'
ACTION_FLAGS = (ACTION_WITH_REQUEST, ACTION_EDITABLE)

# Filter der Spalte Mosaik: ein Häkchen, gewählt = nur Einträge mit Panel-Nummer > 0.
MOSAIC_FLAG = 'Mosaik'

# Spalten mit Häkchen-Filter statt Werteliste: alle gewählten Merkmale müssen zutreffen.
FLAG_FILTERS = {'action': ACTION_FLAGS, 'mosaic': (MOSAIC_FLAG,)}


def action_flags(feedback):
    """Merkmale der Spalte Aktion, die auf die Rückmeldung zutreffen."""
    flags = []
    if feedback.source_request_id:
        flags.append(ACTION_WITH_REQUEST)
    if can_edit(feedback):
        flags.append(ACTION_EDITABLE)
    return flags


# Importkennung am Anfang von remark ("[Import Beobachtungsliste <Datei>:<Zeile>]"),
# siehe datamigrations/beobachtungsliste_db_import.py; wird nicht angezeigt
IMPORT_TAG = re.compile(r'^\s*\[Import Beobachtungsliste [^\]]*\]\s*')


def remark_lines(feedback):
    """Bemerkung und Abweichungen einer Rückmeldung, aus der DB, ohne Importkennung."""
    return [
        line
        for text in (IMPORT_TAG.sub('', feedback.remark or ''), feedback.deviations)
        for line in (text or '').splitlines()
        if line.strip()
    ]


def request_label(feedback):
    """Antrags-ID wie in Kopfzeile und Mails ('#123'); leer bei Rückmeldungen ohne Antrag."""
    return f'#{feedback.source_request_id}' if feedback.source_request_id else ''


def mosaic_label(entry):
    """Sortierwert der Spalte Mosaik: 'Panel 3', 'Mosaik' (ohne Nummer) oder 'Nein'."""
    if not entry.get('mosaic'):
        return 'Nein'
    panel = entry.get('mosaic_panel')
    return f'Panel {panel}' if panel is not None else 'Mosaik'


def mosaic_flags(entry):
    """Merkmal der Spalte Mosaik für den Filter: ['Mosaik'] bei Panel-Nummer > 0."""
    return [MOSAIC_FLAG] if (entry.get('mosaic_panel') or 0) > 0 else []


def _column_option_key(column, value):
    """Sortierung der Auswahlwerte: Datum und Zahlen numerisch, sonst alphabetisch."""
    if value in (EMPTY_VALUE, UNKNOWN_PERSON):
        return (1, 0, '')
    if column == 'mosaic':
        if value.startswith('Panel '):
            return (0, int(value.split()[1]), '')
        return (0, 10**6 if value == 'Mosaik' else 10**7, '')
    if column == 'request':
        # Werte aus der URL (cf_request) können beliebiger Text sein
        number = value.removeprefix('#')
        return (0, -int(number), '') if number.isdecimal() else (1, 0, value)
    if column == 'date':
        day, month, year = value.split('.')
        return (0, -int(year + month + day), '')
    if column in ('exptime', 'count'):
        try:
            return (0, float(value), '')
        except ValueError:
            pass
    return (0, 0, value.casefold())


def _distinct(values):
    """Werte ohne Leerwerte und Dubletten, in der ursprünglichen Reihenfolge."""
    seen = []
    for value in values:
        if value not in (None, '') and value not in seen:
            seen.append(value)
    return seen


def summarize_positions(positions, filtersets):
    """Aufnahmezeilen einer Rückmeldung zu Einträgen je Block zusammenfassen.

    Wie im Antrag bildet ein Objekt einen Block, dessen Zeilen die einzelnen
    Filter sind. Jeder Block wird zu einem Eintrag mit allen Filtern. Zeilen
    mit anderem Objekt, anderer Rubrik oder anderem Teleskop bleiben getrennt, auch wenn ältere Daten
    keine Blocknummern haben.

    :return: Liste von dicts mit target, target_objecttype, telescope_id,
        filters [(Name, Anzahl, Belichtung)], exposure_times, exposure_count
        und lights_paths.
    """
    blocks = {}
    for position in sorted(positions, key=lambda p: (p.block_no or 1, p.row_no)):
        # Rubrik gehört zum Schlüssel: trennt z. B. Mosaik-Panels desselben Objekts.
        key = (position.block_no or 1, (position.target or '').strip().lower(),
               (position.target_objecttype or '').strip().lower(), position.telescope_id,
               position.mosaic_panel)
        blocks.setdefault(key, []).append(position)

    entries = []
    for rows in blocks.values():
        counts = [row.exposure_count for row in rows if row.exposure_count is not None]
        entries.append({
            'target': rows[0].target,
            'target_objecttype': next(
                (row.target_objecttype for row in rows if row.target_objecttype), None),
            'telescope_id': rows[0].telescope_id,
            'filters': [
                (filtersets.get(row.filterset_id, '?'), row.exposure_count, row.exposure_time)
                for row in rows
            ],
            'exposure_times': _distinct(row.exposure_time for row in rows),
            'exposure_count': sum(counts) if counts else None,
            'lights_paths': _distinct(row.lights_path for row in rows),
            'mosaic': any(row.mosaic for row in rows),
            'mosaic_panel': rows[0].mosaic_panel,
        })
    return entries


def _current_args():
    """Aktuelle URL-Parameter ohne Leerwerte; mehrfache (cf_*) bleiben Listen."""
    args = {}
    for key, values in request.args.lists():
        values = [value for value in values if value]
        if values:
            args[key] = values if len(values) > 1 else values[0]
    return args


def month_bounds(year, month):
    """Erster und letzter Tag eines Monats."""
    first = date(year, month, 1)
    return first, date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)


def _date_arg(name):
    """Datum im Format JJJJ-MM-TT lesen; leer bedeutet keine Grenze (None)."""
    value = request.args.get(name, default='', type=str).strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        abort(400, description=f'{name} muss ein Datum (JJJJ-MM-TT) sein.')


def _int_arg(name):
    """Ganzzahligen Parameter lesen; leer bedeutet "alle" (None)."""
    value = request.args.get(name, default='', type=str).strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        abort(400, description=f'{name} muss eine Zahl sein.')


@main.route('/observationlist_complete', methods=['GET'])
@login_required
@role_required(USER_ROLE_USER)
def observation_database():
    """Beobachtungsdatenbank mit Suche, Filtern und Sortierung.

    Ohne Parameter werden alle Einträge gezeigt. Jeder Filter mit leerem
    Wert ("Alle …") schränkt nicht ein. Suche und Filter wirken zusammen.
    """
    from sqlalchemy import extract
    from sqlalchemy.orm import selectinload

    from webapp.model.db import (
        Filterset, Observatory, ObservationRequest, ObservationRequestPosition, Telescope,
    )
    from webapp.orders.constants import ORDER_STATUS_DOCUMENTED

    # Alle abgeschlossenen Beobachtungen: Rückmeldungen zu Anträgen und
    # Rückmeldungen ohne Antrag (z. B. aus dem Import der Beobachtungsliste).
    base_query = ObservationRequest.query.filter(
        ObservationRequest.status == ORDER_STATUS_DOCUMENTED,
        ObservationRequest.completed_at.isnot(None),
    )

    month_rows = (
        base_query
        .with_entities(
            extract('year', ObservationRequest.request_date).label('year'),
            extract('month', ObservationRequest.request_date).label('month'),
        )
        .distinct()
        .all()
    )
    available_months = sorted(
        {(int(row.year), int(row.month)) for row in month_rows},
        reverse=True,
    )

    # --- Parameter -----------------------------------------------------
    search = request.args.get('q', default='', type=str).strip()
    # Jahr/Monat nur noch für alte Links; gefiltert wird über die Spaltenfilter.
    selected_year = _int_arg('year')
    selected_month = _int_arg('month')
    if selected_year is not None and not 1 <= selected_year <= 9998:
        abort(400, description='Ungültiges Jahr.')
    if selected_month is not None and not 1 <= selected_month <= 12:
        abort(400, description='Ungültiger Monat.')

    selected_telescope = _int_arg('telescope')
    selected_observatory = _int_arg('observatory')
    selected_filter = request.args.get('filter', default='', type=str).strip()
    selected_rubrik = request.args.get('rubrik', default='', type=str).strip()
    selected_imager = _int_arg('imager')
    # 'none' wählt Rückmeldungen ohne bekannten Observer.
    observer_unknown = request.args.get('observer', default='', type=str).strip() == 'none'
    selected_observer = None if observer_unknown else _int_arg('observer')
    sort = request.args.get('sort', default='date', type=str)
    if sort not in SORT_CHOICES:
        sort = 'date'
    reverse_order = request.args.get('rev') == '1'
    # Datumsbereich aus dem Popup der Spalte Datum (df = von, dt = bis, je einschließlich)
    date_from = _date_arg('df')
    date_to = _date_arg('dt')

    # --- Auswahllisten (über alle Rückmeldungen) -------------------------
    option_rows = (
        base_query
        .join(ObservationRequest.positions)
        .with_entities(
            ObservationRequestPosition.telescope_id,
            ObservationRequestPosition.filterset_id,
            ObservationRequestPosition.target_objecttype,
        )
        .distinct()
        .all()
    )
    observatory_ids = {
        row[0] for row in base_query.with_entities(
            ObservationRequest.request_observatory_id).distinct().all()
        if row[0]
    }
    observatory_rows = Observatory.query.filter(
        Observatory.id.in_(observatory_ids)).all() if observatory_ids else []
    # Kurznamen für Tabelle, Spaltenfilter und Sortierung; volle Namen für Tooltips
    observatories = {observatory.id: observatory.short_label for observatory in observatory_rows}
    observatory_titles = {observatory.id: observatory.full_label
                          for observatory in observatory_rows}
    observatory_choices = sorted(
        ((oid, labels) for oid, labels in observatories.items()), key=lambda kv: kv[1].lower())

    person_rows = base_query.with_entities(
        ObservationRequest.user_id, ObservationRequest.request_poweruser_id,
    ).distinct().all()

    telescope_ids = {row.telescope_id for row in option_rows if row.telescope_id}
    filterset_ids = {row.filterset_id for row in option_rows if row.filterset_id}
    imager_ids = {row.user_id for row in person_rows if row.user_id}
    observer_ids = {row.request_poweruser_id for row in person_rows if row.request_poweruser_id}
    person_ids = imager_ids | observer_ids

    telescope_rows = Telescope.query.filter(
        Telescope.id.in_(telescope_ids)).all() if telescope_ids else []
    telescopes = {telescope.id: telescope.short_label for telescope in telescope_rows}
    telescope_titles = {telescope.id: telescope.full_label for telescope in telescope_rows}
    filtersets = {
        filterset.id: filterset.name
        for filterset in Filterset.query.filter(Filterset.id.in_(filterset_ids)).all()
    } if filterset_ids else {}
    users = {
        user.id: user.display_name()
        for user in User.query.filter(User.id.in_(person_ids)).all()
    } if person_ids else {}

    year_choices = sorted({year for year, _ in available_months}, reverse=True)
    telescope_choices = sorted(
        telescopes.items(), key=lambda kv: kv[1].lower())
    filter_choices = sorted(set(filtersets.values()), key=str.lower)
    rubrik_choices = sorted(
        {row.target_objecttype for row in option_rows if row.target_objecttype},
        key=str.lower,
    )
    imager_choices = sorted(
        ((uid, users[uid]) for uid in imager_ids if uid in users), key=lambda kv: kv[1].lower())
    observer_choices = sorted(
        ((uid, users[uid]) for uid in observer_ids if uid in users), key=lambda kv: kv[1].lower())

    # --- Rückmeldungen laden (Zeitraum in SQL, Rest je Eintrag) ----------
    query = base_query
    if selected_year is not None:
        query = query.filter(extract('year', ObservationRequest.request_date) == selected_year)
    if selected_month is not None:
        query = query.filter(extract('month', ObservationRequest.request_date) == selected_month)
    if date_from is not None:
        query = query.filter(ObservationRequest.request_date >= datetime.combine(date_from, time.min))
    if date_to is not None:
        query = query.filter(
            ObservationRequest.request_date < datetime.combine(date_to + timedelta(days=1), time.min))
    if selected_observatory is not None:
        query = query.filter(ObservationRequest.request_observatory_id == selected_observatory)
    if selected_imager is not None:
        query = query.filter(ObservationRequest.user_id == selected_imager)
    if observer_unknown:
        query = query.filter(ObservationRequest.request_poweruser_id.is_(None))
    elif selected_observer is not None:
        query = query.filter(ObservationRequest.request_poweruser_id == selected_observer)
    feedbacks = (
        query
        .options(selectinload(ObservationRequest.positions))
        .order_by(ObservationRequest.request_date.desc(), ObservationRequest.id.desc())
        .all()
    )

    needle = search.lower()
    entry_filters_active = bool(
        search or selected_telescope or selected_filter or selected_rubrik
    )

    def person_matches(feedback):
        """Suche auch in Antragsteller und Observer der Rückmeldung."""
        return any(
            needle in users.get(user_id, '').lower()
            for user_id in (feedback.user_id, feedback.request_poweruser_id)
            if user_id
        )

    def feedback_matches(feedback):
        """Trifft die Suche die Rückmeldung als Ganzes (Antrags-ID oder Person)?

        Teile der ID genügen: "12" findet #12, #123 und #312, "#12" nur #12 und #123.
        """
        return needle in request_label(feedback) or person_matches(feedback)

    def entry_matches(feedback, entry, by_feedback):
        """Prüft einen Eintrag gegen Suchtext, Teleskop, Filter und Rubrik."""
        if needle and not by_feedback and not any(
            needle in (value or '').lower()
            for value in (entry['target'], *object_names(entry['target']),
                          entry['target_objecttype'], *entry['lights_paths'],
                          *remark_lines(feedback))
        ):
            return False
        if selected_telescope and entry['telescope_id'] != selected_telescope:
            return False
        if selected_filter and selected_filter not in [name for name, _, _ in entry['filters']]:
            return False
        if selected_rubrik and entry['target_objecttype'] != selected_rubrik:
            return False
        return True

    rows = []
    for feedback in feedbacks:
        by_feedback = bool(needle) and feedback_matches(feedback)
        entries = summarize_positions(feedback.positions, filtersets)
        if not entries:
            only_search = not (selected_telescope or selected_filter or selected_rubrik)
            if not entry_filters_active or (by_feedback and only_search):
                rows.append((feedback, None))
            continue
        rows.extend((feedback, entry) for entry in entries if entry_matches(feedback, entry, by_feedback))

    # --- Spaltenfilter (Kopfzeile) ---------------------------------------
    def number_text(value):
        """Zahl als Text ohne überflüssige Nachkommastellen (300.0 -> '300')."""
        return f'{value:g}' if isinstance(value, float) else str(value)

    def column_values(feedback, entry):
        """Angezeigte Werte je Spalte; mehrere bei Filtern, Belichtungen, Verzeichnissen."""
        entry = entry or {}
        observatory = observatories.get(feedback.request_observatory_id)
        values = {
            'action': action_flags(feedback),
            'request': [request_label(feedback)],
            'date': [feedback.request_date.strftime('%d.%m.%Y')],
            'observatory': [observatory or ''],
            'target': [entry.get('target') or ('' if entry else 'Keine Aufnahmezeilen vorhanden')],
            'mosaic': mosaic_flags(entry),
            'rubrik': [entry.get('target_objecttype') or ''],
            'telescope': [telescopes.get(entry.get('telescope_id'), '')
                          if entry else ''],
            'exptime': [number_text(t) for t in entry.get('exposure_times', [])],
            'count': _distinct(number_text(count) for _, count, _ in entry.get('filters', [])
                               if count is not None),
            'filter': _distinct(name for name, _, _ in entry.get('filters', [])),
            'imager': [users.get(feedback.user_id, '')],
            'observer': [users.get(feedback.request_poweruser_id) or UNKNOWN_PERSON],
            'directory': list(entry.get('lights_paths', [])),
            'remark': remark_lines(feedback),
        }
        return {key: [v for v in vals if v] or [EMPTY_VALUE] for key, vals in values.items()}

    column_filters = {
        key: set(request.args.getlist(f'cf_{key}'))
        for key in COLUMN_FILTERS
        if request.args.getlist(f'cf_{key}')
    }
    row_values = [column_values(feedback, entry) for feedback, entry in rows]

    def passes(values, skip=None):
        """Erfüllt eine Zeile alle aktiven Spaltenfilter (außer `skip`)?
        Aktion, Mosaik: alle gewählten Merkmale müssen zutreffen; sonst genügt ein gewählter Wert."""
        return all(
            selected <= set(values[key]) if key in FLAG_FILTERS else selected.intersection(values[key])
            for key, selected in column_filters.items()
            if key != skip
        )

    # Auswahlwerte je Spalte wie in Excel: nur Werte der Zeilen, die die
    # Filter der übrigen Spalten erfüllen; gewählte Werte bleiben sichtbar.
    column_options = {}
    for key in COLUMN_FILTERS:
        options = set(column_filters.get(key, ()))
        for values in row_values:
            if passes(values, skip=key):
                options.update(values[key])
        column_options[key] = sorted(options, key=lambda v, k=key: _column_option_key(k, v))

    if column_filters:
        rows = [row for row, values in zip(rows, row_values) if passes(values)]

    # --- Sortieren -------------------------------------------------------
    def sort_key(row):
        """Sortierschlüssel einer Zeile für die gewählte Spalte, bei Gleichstand nach Datum."""
        feedback, entry = row
        entry = entry or {}
        day = (feedback.request_date, feedback.id)
        if sort != 'date' and not descending:
            # Bei Sortierung nach Namen: innerhalb gleicher Namen neueste zuerst
            day = (-feedback.request_date.toordinal(), -feedback.id)
        if sort == 'request':
            return (feedback.source_request_id or 0, day)
        if sort == 'target':
            return ((entry.get('target') or '').lower(), day)
        if sort == 'rubrik':
            # Einträge ohne Rubrik stehen am Ende.
            rubrik = entry.get('target_objecttype') or ''
            return (rubrik == '', rubrik.lower(), day)
        if sort == 'action':
            # zuerst mit Antrag, dann editierbar
            flags = action_flags(feedback)
            return (ACTION_WITH_REQUEST not in flags, ACTION_EDITABLE not in flags, day)
        if sort == 'remark':
            # nach dem angezeigten Text (ohne Importkennung); ohne Bemerkung am Ende
            remark = ' '.join(remark_lines(feedback))
            return (remark == '', remark.lower(), day)
        if sort == 'count':
            return (entry.get('exposure_count') or 0, day)
        if sort == 'mosaic':
            # Panel 1, 2, …, dann Mosaik ohne Panel, dann kein Mosaik
            return (_column_option_key('mosaic', mosaic_label(entry)), day)
        if sort == 'exptime':
            # längste Einzelbelichtung des Blocks
            return (max((t for t in entry.get('exposure_times', []) if t is not None), default=0), day)
        if sort == 'filter':
            # Filter des Blocks in angezeigter Reihenfolge; ohne Filter am Ende
            names = ' '.join(_distinct(name for name, _, _ in entry.get('filters', []))).lower()
            return (names == '', names, day)
        if sort == 'directory':
            # ohne Verzeichnis am Ende
            path = ' '.join(entry.get('lights_paths', [])).lower()
            return (path == '', path, day)
        if sort == 'observatory':
            return (observatories.get(feedback.request_observatory_id, '').lower(), day)
        if sort == 'telescope':
            return (telescopes.get(entry.get('telescope_id'), '').lower(), day)
        if sort == 'imager':
            return (users.get(feedback.user_id, '').lower(), day)
        if sort == 'observer':
            # Rückmeldungen ohne Observer stehen am Ende.
            name = users.get(feedback.request_poweruser_id, '')
            return (name == '', name.lower(), day)
        return day

    descending = SORT_CHOICES[sort][1] != reverse_order
    rows.sort(key=sort_key, reverse=descending)

    # Zeitraum immer als "von – bis": Grenzen aus Datumsfilter, Jahr oder
    # Monat; wo keine gesetzt ist, aus den angezeigten Einträgen.
    def _as_date(value):
        """datetime auf das Datum kürzen, date unverändert lassen."""
        return value.date() if isinstance(value, datetime) else value

    shown_days = [_as_date(feedback.request_date) for feedback, _ in rows]
    period_from = date_from
    period_to = date_to
    if selected_year is not None:
        first_month = selected_month or 1
        last_month = selected_month or 12
        period_from = max(filter(None, (period_from, date(selected_year, first_month, 1))))
        month_end = (date(selected_year + (last_month == 12), last_month % 12 + 1, 1)
                     - timedelta(days=1))
        period_to = min(filter(None, (period_to, month_end)))
    period_from = period_from or (min(shown_days) if shown_days else None)
    period_to = period_to or (max(shown_days) if shown_days else None)
    if period_from and period_to:
        period_label = f'{period_from:%d.%m.%Y} – {period_to:%d.%m.%Y}'
    elif period_from:
        period_label = f'ab {period_from:%d.%m.%Y}'
    elif period_to:
        period_label = f'bis {period_to:%d.%m.%Y}'
    else:
        period_label = 'Kein Zeitraum'
    if selected_month is not None and selected_year is None:
        period_label += f' (nur {MONTH_NAMES[selected_month - 1]})'

    # --- Monats- und Jahresnavigation ------------------------------------
    # Ist genau ein ganzer Monat (bzw. ein ganzes Jahr) zu sehen, blättern
    # Zurück/Vor einen Monat (ein Jahr) weiter. Sonst, z. B. bei einzelnen
    # Tagen aus dem Spaltenfilter oder einem freien Zeitraum, rasten sie auf
    # den ganzen Monat (das ganze Jahr) am Anfang bzw. Ende des Zeitraums ein.
    # Ziele außerhalb des gesamten Beobachtungszeitraums sind ausgegraut.
    today = date.today()
    nav_from = period_from or today
    nav_to = period_to or today
    from_month = (nav_from.year, nav_from.month)
    to_month = (nav_to.year, nav_to.month)
    whole_month = from_month == to_month and (nav_from, nav_to) == month_bounds(*from_month)
    whole_year = nav_from == date(nav_from.year, 1, 1) and nav_to == date(nav_from.year, 12, 31)
    if whole_month:
        older_month = (nav_from.year - (nav_from.month == 1), (nav_from.month - 2) % 12 + 1)
        newer_month = (nav_to.year + (nav_to.month == 12), nav_to.month % 12 + 1)
    else:
        older_month, newer_month = from_month, to_month
    if whole_year:
        older_year, newer_year = nav_from.year - 1, nav_to.year + 1
    else:
        older_year, newer_year = nav_from.year, nav_to.year

    if available_months:
        first_month, last_month = available_months[-1], available_months[0]
        if not whole_month:
            # beim Einrasten auf den Beobachtungszeitraum begrenzen
            older_month = min(max(older_month, first_month), last_month)
            newer_month = max(min(newer_month, last_month), first_month)
        if not first_month <= older_month <= last_month:
            older_month = None
        if not first_month <= newer_month <= last_month:
            newer_month = None
        if not first_month[0] <= older_year <= last_month[0]:
            older_year = None
        if not first_month[0] <= newer_year <= last_month[0]:
            newer_year = None
    else:
        older_month = newer_month = older_year = newer_year = None

    def month_url_args(period):
        """Monatsnavigation unter Beibehaltung der übrigen Filter."""
        args = _current_args()
        # ganzer Monat als Zeitraum im Datumsfilter; Jahr/Monat und einzelne Tage entfallen
        for key in ('year', 'month', 'cf_date'):
            args.pop(key, None)
        first, last = month_bounds(*period)
        args.update(df=first.isoformat(), dt=last.isoformat())
        return args

    def year_url_args(year):
        """Jahresnavigation: ganzes Jahr als Zeitraum im Datumsfilter."""
        args = _current_args()
        for key in ('year', 'month', 'cf_date'):
            args.pop(key, None)
        args.update(df=date(year, 1, 1).isoformat(), dt=date(year, 12, 31).isoformat())
        return args

    def sort_url_args(key):
        """Sortierung per Spaltenkopf: neue Spalte in Standardrichtung,
        erneuter Klick auf die aktive Spalte kehrt die Richtung um."""
        args = _current_args()
        # Zeitraum ausdrücklich mitgeben: ohne year/month gilt sonst der neueste Monat.
        args['year'] = selected_year if selected_year is not None else ''
        args['month'] = selected_month if selected_month is not None else ''
        args['sort'] = key
        args['rev'] = '1' if key == sort and not reverse_order else ''
        if not args['rev']:
            del args['rev']
        return args

    return render_template(
        'observation_database.html',
        title='Beobachtungen',
        rows=rows,
        search=search,
        period_label=period_label,
        selected_year=selected_year,
        selected_month=selected_month,
        date_from=date_from,
        date_to=date_to,
        selected_telescope=selected_telescope,
        selected_observatory=selected_observatory,
        selected_filter=selected_filter,
        selected_rubrik=selected_rubrik,
        selected_imager=selected_imager,
        selected_observer=selected_observer,
        observer_unknown=observer_unknown,
        sort=sort,
        reverse_order=reverse_order,
        sort_choices=[(key, label) for key, (label, _) in SORT_CHOICES.items()],
        year_choices=year_choices,
        month_choices=list(enumerate(MONTH_NAMES, start=1)),
        telescope_choices=telescope_choices,
        observatory_choices=observatory_choices,
        observatories=observatories,
        observatory_titles=observatory_titles,
        filter_choices=filter_choices,
        rubrik_choices=rubrik_choices,
        imager_choices=imager_choices,
        observer_choices=observer_choices,
        older_month=older_month,
        newer_month=newer_month,
        month_url_args=month_url_args,
        older_year=older_year,
        newer_year=newer_year,
        year_url_args=year_url_args,
        sort_url_args=sort_url_args,
        column_filter_labels=COLUMN_FILTERS,
        sort_desc_default={key: desc for key, (_, desc) in SORT_CHOICES.items()},
        column_filters=column_filters,
        column_options=column_options,
        descending=descending,
        lights_url=browse_url,
        users=users,
        telescopes=telescopes,
        telescope_titles=telescope_titles,
        remark_lines=remark_lines,
        request_label=request_label,
        can_edit=can_edit,
        flag_choices=FLAG_FILTERS,
    )

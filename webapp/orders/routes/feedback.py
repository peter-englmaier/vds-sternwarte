from datetime import date, datetime, timezone

from flask import (
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from webapp import db
from webapp.model.db import Observatory, Telescope, Filterset, ObservationRequest, ObservationRequestPosition
from webapp.orders import orders
from webapp.orders.constants import (
    ORDER_STATUS_STATISTICS_OPEN,
    ORDER_STATUS_DOCUMENTED,
    USER_ROLE_ADMIN,
    USER_ROLE_POWERUSER,
    USER_ROLE_USER,
)
from webapp.orders.coordinates import (
    COORDINATE_PARTS,
    coordinate_parts,
    format_coordinates,
    parse_coordinates,
    parts_to_deg,
    resolve_coordinates,
    strip_marker,
)
from webapp.orders.feedbackform import FeedbackForm, FeedbackPositionForm
from webapp.orders.feedbackservice import POSITION_COLUMNS
from webapp.orders.lights_storage import LightsStorageError, normalize_path
from webapp.orders.orderservices import catalogue_query
from webapp.users.utils import role_required

# Anzeige, Prüfung und Abschluss einer Beobachtungsrückmeldung.

# Kopfdaten der Antragsseite 1
EDIT_HEAD = (
    'name',
    'request_date',
    'request_observatory_id',
    'remark',
)

# Nur Spalten mit Formularfeld: neue Tabellenspalten ohne Feld (z. B. ra_deg,
# dec_deg, coordinate_source) bleiben beim Speichern unverändert, statt einen
# AttributeError auszulösen. lights_path und mosaic_panel haben inzwischen Felder
# und werden mitgespeichert.
EDIT_POSITION = tuple(
    name
    for name in POSITION_COLUMNS
    if name not in ('observation_request_id', 'row_no')
    and hasattr(FeedbackPositionForm, name)
)


def feedback_values(feedback):
    values = {
        name: getattr(feedback, name)
        for name in EDIT_HEAD
    }

    values['positions'] = []

    for position in feedback.positions:
        row_values = {}

        for name in EDIT_POSITION:
            value = getattr(position, name)

# Datenbankwerte / Formulardaten als Vorlage

            if value is None:
                if name == 'filterset_id':
                    value = 0
                elif name in (
                    'dec_sign',
                    'target_coordinates_lock',
                ):
                    value = ''

            row_values[name] = value

        # Koordinaten wie im Antragsformular zuerst aus ra_deg/dec_deg; die alten
        # Spalten nur für Zeilen, die vor diesen Spalten gespeichert wurden
        if position.ra_deg is not None and position.dec_deg is not None:
            row_values['target_coordinates'] = format_coordinates(
                position.ra_deg, position.dec_deg)
            row_values.update(coordinate_parts(position.ra_deg, position.dec_deg))

        values['positions'].append(row_values)

    return values


def normalize_lights_path(value):
    """Lights-Ordner relativ zum Share speichern; leer wird NULL."""
    try:
        return normalize_path(value) or None
    except LightsStorageError:
        return None


# Formularerstellung

def build_feedback_form(feedback):
    form = FeedbackForm(data=feedback_values(feedback))

    form.request_observatory_id.choices = [
        (observatory.id, observatory.name)
        for observatory in Observatory.query.order_by(
            Observatory.name
        ).all()
    ]

    telescopes = {
        telescope.id: telescope
        for telescope in Telescope.query.order_by(
            Telescope.name
        ).all()
    }

    filters = {
        filterset.id: filterset
        for filterset in Filterset.query.order_by(
            Filterset.priority
        ).all()
    }

# Formularzeilen hinzufügen

    if (
        request.method == 'POST'
        and request.form.get('action') == 'add_position'
    ):
        if len(form.positions) >= 500:
            abort(400)

        form.positions.append_entry({
            'exposure_count': 1,
            'exposure_time': 1,
            'filterset_id': 0,
            'block_no': 1,
            'row_in_block': len(form.positions) + 1,
        })

# Übernahme der Daten

    for row in form.positions:
        row.telescope_id.choices = [
            (telescope.id, telescope.name)
            for telescope in telescopes.values()
        ]

        row.filterset_id.choices = [
            (0, 'Kein Filterset')
        ] + [
            (filterset.id, filterset.name)
            for filterset in filters.values()
        ]

    return form, telescopes, filters

def validate_feedback_changes(form, telescopes, filters):
    valid = True
    
    if not form.positions:
        form.confirm.errors.append(
            'Bitte mindestens eine Aufnahmezeile angeben.'
        )
        valid = False

    for row in form.positions:
        try:
            normalize_path(row.lights_path.data)
        except LightsStorageError:
            form.confirm.errors.append(
                f'Ungültiger Lights-Ordner: {row.lights_path.data}'
            )
            valid = False

        telescope = telescopes[row.telescope_id.data]
        filterset = filters.get(row.filterset_id.data)

        if (
            telescope.observatory_id
            != form.request_observatory_id.data
        ):
            row.telescope_id.errors.append(
                'Das Teleskop gehört nicht '
                'zum ausgewählten Observatorium.'
            )
            valid = False

        if (
            filterset
            and filterset.telescope_id != telescope.id
        ):
            row.filterset_id.errors.append(
                'Das Filterset gehört nicht '
                'zum ausgewählten Teleskop.'
            )
            valid = False

    return valid
def store_coordinates(position, catalogue_entries):
    """Set ``ra_deg``, ``dec_deg`` and ``coordinate_source`` of a feedback row.

    Same rule as for an order (``coordinates.resolve_coordinates``): the posted
    ``target_coordinates`` count, catalogue coordinates give ``openngc``, other
    coordinates ``user``. The old columns ``target_coordinates`` and
    ``ra_h`` … ``dec_s`` are rewritten from the same values, so that all columns
    agree; without coordinates all of them are emptied.

    Parameters
    ----------
    position : ObservationRequestPosition
        Row whose posted values have already been set.
    catalogue_entries : dict
        Cache object name -> catalogue entry (or None), shared by all rows.
    """
    text = position.target_coordinates
    if parse_coordinates(text) is None:
        # Zeilen von vor ra_deg/dec_deg haben teils nur ra_h … dec_s
        parts = parts_to_deg(*(getattr(position, name) for name in COORDINATE_PARTS))
        if parts is not None:
            text = format_coordinates(*parts)

    target = strip_marker(position.target) or ''
    if target not in catalogue_entries:
        catalogue_entries[target] = catalogue_query(target)
    ra_deg, dec_deg, source = resolve_coordinates(text, catalogue_entries[target])

    position.ra_deg = ra_deg
    position.dec_deg = dec_deg
    position.coordinate_source = source
    position.target_coordinates = format_coordinates(ra_deg, dec_deg) or None
    for name, value in coordinate_parts(ra_deg, dec_deg).items():
        setattr(position, name, value)


def clear_coordinates(position):
    """Empty all coordinate columns of a row, old and new ones.

    Parameters
    ----------
    position : ObservationRequestPosition
        Row to clear, e.g. the cancellation row.
    """
    position.target_coordinates = None
    position.ra_deg = None
    position.dec_deg = None
    position.coordinate_source = None
    for name in COORDINATE_PARTS:
        setattr(position, name, None)


# Speichern und Statusanpassung
def save_feedback(feedback, form):
    changed = form.matches_request.data == 'no'

    if changed: 
        catalogue_entries = {}  # Objektname -> Katalogeintrag, für alle Zeilen

        for index, row in enumerate(form.positions):
            if index < len(feedback.positions):
                position = feedback.positions[index]
            else:
                position = ObservationRequestPosition(
                    observation_request_id=feedback.id,
                    row_no=index + 1,
                )

                feedback.positions.append(position)

            for name in EDIT_POSITION:
                value = getattr(row, name).data

                if name in (
                    'filterset_id',
                    'dec_sign',
                    'target_coordinates_lock',
                ):
                    value = value or None
                elif name == 'lights_path':
                    value = normalize_lights_path(value)
                elif name == 'mosaic_panel' and not row.mosaic.data:
                    value = None  # Panel nur bei Mosaik

                setattr(position, name, value)

            # ra_deg/dec_deg haben kein Formularfeld; aus den geposteten Koordinaten
            # neu bestimmen, sonst zeigt die Leseansicht weiter die alten
            store_coordinates(position, catalogue_entries)

        if len(form.positions) < len(feedback.positions):
            del feedback.positions[len(form.positions):]

    feedback.matches_request = not changed
    feedback.status = ORDER_STATUS_DOCUMENTED
    feedback.completed_at = datetime.now(timezone.utc)
    feedback.completed_by_id = current_user.id

    db.session.commit()

@orders.route(
    '/feedback/<int:feedback_id>',
    methods=['GET', 'POST'],
)

@login_required
@role_required(USER_ROLE_USER)
def observation_feedback(feedback_id):
    statement = (
        select(ObservationRequest)
        .options(selectinload(ObservationRequest.positions))
        .where(ObservationRequest.id == feedback_id)
        )    

    if request.method == 'POST':
        statement = statement.with_for_update()

    feedback = db.session.execute(
        statement
    ).scalar_one_or_none()

    if feedback is None:
        abort(404)

#Verhindern das Orginalantrag bearbeitet wird

    if feedback.source_request_id is None:
        abort(
            404,
            description='Dieser Datensatz ist keine Rückmeldungskopie.',
        )
         
# Festlegung Benutzerzugriff
    if feedback.user_id != current_user.id:
        abort(403)

    if feedback.status != ORDER_STATUS_STATISTICS_OPEN:
        abort(
            409,
            description='Diese Rückmeldung ist bereits abgeschlossen.',
        )

    form, telescopes, filters = build_feedback_form(feedback)

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'complete':
            if form.validate_on_submit():
                changed = form.matches_request.data == 'no'

                valid = (
                    validate_feedback_changes(
                        form,
                        telescopes,
                        filters,
                    )
                    if changed
                    else True
                )

                if valid:
                    save_feedback(feedback, form)

                    flash(
                        'Die Beobachtungsrückmeldung wurde '
                        'abgeschlossen und gespeichert.',
                        'success',
                    )

                    return redirect(
                        url_for('orders.show_orders')
                    )

        elif action != 'add_position':
            abort(400)

    grouped_rows = {}

    for index, row in enumerate(form.positions):
        block_no = row.block_no.data or 1
        grouped_rows.setdefault(block_no, []).append(index)

    blocks = [
        {'row_indices': indices}
        for indices in grouped_rows.values()
    ]

    return render_template(
        'observation_feedback.html',
        title='Beobachtungsrückmeldung',
        feedback=feedback,
        form=form,
        blocks=blocks,
    )

@orders.route(
    '/feedback/<int:feedback_id>/edit',
    methods=['GET', 'POST'],
)
@login_required
@role_required(USER_ROLE_USER)
def edit_observation_feedback(feedback_id):
    statement = (
            select(ObservationRequest)
            .options(selectinload(ObservationRequest.positions))
            .where(ObservationRequest.id == feedback_id)
            )

    if request.method == 'POST':
        statement = statement.with_for_update()

    feedback = db.session.execute(
        statement
    ).scalar_one_or_none()

    if feedback is None:
        abort(404)

#Verhindern das Orginalantrag bearbeitet wird

    if feedback.source_request_id is None:
        abort(
            404,
            description='Dieser Datensatz ist keine Rückmeldungskopie.',
        )

    # Korrigieren dürfen Antragsteller und Admins; zusammen mit dem Status ist das
    # can_edit_feedback (Stift in der Beobachtungsdatenbank). Erst 403, damit Fremde
    # nichts über den Status erfahren.
    if feedback.user_id != current_user.id and not current_user.has_role(USER_ROLE_ADMIN):
        abort(403)

    if feedback.status != ORDER_STATUS_DOCUMENTED:
        abort(
            409,
            description='Diese Rückmeldung ist noch nicht abgeschlossen.',
        )

    form, telescopes, filters = build_feedback_form(feedback)

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'complete':
            # In dieser Route werden die Aufnahmezeilen korrigiert.
            form.matches_request.data = 'no'

            if form.validate_on_submit():
                if validate_feedback_changes(form, telescopes, filters):
                    save_feedback(feedback, form)

                    flash(
                        'Die Beobachtungsrückmeldung wurde korrigiert '
                        'und gespeichert.',
                        'success',
                    )

                    return redirect(
                        url_for('main.observation_database')
                    )

        elif action != 'add_position':
            abort(400)

    grouped_rows = {}

    for index, row in enumerate(form.positions):
        block_no = row.block_no.data or 1
        grouped_rows.setdefault(block_no, []).append(index)

    blocks = [
        {'row_indices': indices}
        for indices in grouped_rows.values()
    ]

    return render_template(
        'observation_feedback.html',
        title='Beobachtungsrückmeldung korrigieren',
        feedback=feedback,
        form=form,
        blocks=blocks,
    )

# -------------------------------------------------------------
# Poweruser Rückmeldung bei negativer Beobachtung
# -------------------------------------------------------------
@orders.route(
    '/feedback/<int:feedback_id>/cancel',
    methods=['POST'],
)
@login_required
@role_required(USER_ROLE_POWERUSER)
def cancel_observation_feedback(feedback_id):
    statement = (
        select(ObservationRequest)
        .options(selectinload(ObservationRequest.positions))
        .where(ObservationRequest.id == feedback_id)
        .with_for_update()
    )

    feedback = db.session.execute(
        statement
    ).scalar_one_or_none()

    if feedback is None:
        abort(404)

#Verhindern das Orginalantrag bearbeitet wird

    if feedback.source_request_id is None:
        abort(
            404,
            description='Dieser Datensatz ist keine Rückmeldungskopie.',
        )
    
    # Nur der zugeordnete Poweruser darf den Ausfall melden.
    if feedback.request_poweruser_id != current_user.id:
        abort(403)

    if feedback.status != ORDER_STATUS_STATISTICS_OPEN:
        abort(
            409,
            description='Diese Rückmeldung ist bereits abgeschlossen.',
        )

    reasons = {
        'weather': 'Schlechtes Wetter',
        'technical': 'Technische Probleme',
    }

    reason = request.form.get('reason')
    confirmed = request.form.get('confirm_cancellation')

    if reason not in reasons or confirmed != 'yes':
        abort(
            400,
            description='Ausfallgrund und Bestätigung fehlen.',
        )

    if feedback.request_date.date() >= date.today():
        abort(
            400,
            description=(
                'Ein Ausfall kann erst nach dem Beobachtungstag '
                'abgeschlossen werden.'
            ),
        )

    if not feedback.positions:
        abort(
            409,
            description='Die Rückmeldung enthält keine Aufnahmezeile.',
        )

    # Den Ausfallgrund im vorhandenen Feld speichern.
    previous_deviations = (feedback.deviations or '').strip()
    cancellation_note = f'Beobachtung ausgefallen: {reasons[reason]}.'

    combined_deviations = (
        f'{previous_deviations}\n{cancellation_note}'
        if previous_deviations
        else cancellation_note
    )

    if len(combined_deviations) > 2000:
        abort(
            400,
            description=(
                'Der vorhandene Abweichungstext ist zu lang, '
                'um den Ausfallgrund hinzuzufügen.'
            ),
        )

    # Eine kopierte Aufnahmezeile als Ausfalleintrag verwenden.
    # Der ursprüngliche Antrag bleibt unverändert.
    position = feedback.positions[0]

    position.target = 'Ausgefallen'
    position.target_objecttype = None
    # auch ra_deg, dec_deg und coordinate_source, sonst zeigt die Zeile
    # „Ausgefallen“ in der Leseansicht die alten Koordinaten
    clear_coordinates(position)
    position.target_coordinates_lock = None
    position.filterset_id = None

    position.exposure_count = None
    position.exposure_time = None
    position.exposure_gain = None
    position.exposure_offset = None
    position.exposure_dither = None
    position.exposure_focus = None
    position.exposure_starttime = None
    position.mosaic = False

    position.row_no = 1
    position.block_no = 1
    position.row_in_block = 1

    # Weitere kopierte Aufnahmezeilen entfernen.
    del feedback.positions[1:]

    feedback.deviations = combined_deviations
    feedback.matches_request = False
    feedback.status = ORDER_STATUS_DOCUMENTED
    feedback.completed_at = datetime.now(timezone.utc)
    feedback.completed_by_id = current_user.id

    db.session.commit()

    flash(
        'Die Beobachtung wurde als ausgefallen abgeschlossen.',
        'success',
    )

    return redirect(url_for('orders.show_orders'))
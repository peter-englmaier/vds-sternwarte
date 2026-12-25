# admin_coordinates_steps.py
# Schritte für Koordinaten in der Admin-Ansicht der Aufnahmezeilen und auf der
# Ablehnungsseite (Test-Client, kein Browser). Szenarien brauchen @db.

from html.parser import HTMLParser

from behave import given, when, then

from webapp import db
from webapp.model.db import ObservationRequestPosition
from webapp.orders.coordinates import COORDINATE_PARTS, coordinate_parts, format_coordinates


class _FormFields(HTMLParser):
    """Sammelt die Werte eines HTML-Formulars so, wie ein Browser sie absenden würde."""

    def __init__(self):
        """Leere Sammlung anlegen."""
        super().__init__()
        self.fields = {}
        self._select = None
        self._first_option = None
        self._textarea = None

    def handle_starttag(self, tag, attrs):
        """input, select/option und textarea auswerten."""
        attrs = dict(attrs)
        name = attrs.get('name')
        if tag == 'input' and name and attrs.get('type') not in ('submit', 'button', 'file'):
            if attrs.get('type') in ('checkbox', 'radio'):
                if 'checked' in attrs:
                    self.fields[name] = attrs.get('value', 'y')
            else:
                self.fields[name] = attrs.get('value') or ''
        elif tag == 'select' and name:
            self._select, self._first_option = name, None
        elif tag == 'option' and self._select:
            value = attrs.get('value', '')
            if self._first_option is None:
                self._first_option = value
            if 'selected' in attrs:
                self.fields[self._select] = value
        elif tag == 'textarea' and name:
            self._textarea = name
            self.fields[name] = ''

    def handle_endtag(self, tag):
        """Ohne ausgewählte Option gilt die erste."""
        if tag == 'select' and self._select:
            self.fields.setdefault(self._select, self._first_option or '')
            self._select = None
        elif tag == 'textarea':
            self._textarea = None

    def handle_data(self, data):
        """Inhalt eines textarea übernehmen."""
        if self._textarea:
            self.fields[self._textarea] += data


def _first_position(context):
    """Erste Aufnahmezeile des zuletzt angelegten Antrags, frisch aus der Datenbank."""
    db.session.expire_all()
    position = (ObservationRequestPosition.query
                .filter_by(observation_request_id=context.last_order_id)
                .order_by(ObservationRequestPosition.row_no).first())
    assert position is not None, 'Der letzte Antrag hat keine Aufnahmezeile'
    return position


@given(u'the first row of the last Antrag has only the old coordinates "{coordinates}"')
def only_old_coordinates(context, coordinates):
    """Zeile wie vor ra_deg/dec_deg: nur target_coordinates, Grad und Herkunft leer."""
    position = _first_position(context)
    position.target_coordinates = coordinates
    position.ra_deg = position.dec_deg = position.coordinate_source = None
    for name in COORDINATE_PARTS:
        setattr(position, name, None)
    db.session.commit()


@when(u'I open the reject page of the last Antrag')
def open_reject_page(context):
    """Ablehnungsseite des Antrags aufrufen (Genehmiger bzw. Admin)."""
    context.response = context.client.get(f'/approver/{context.last_order_id}/reject')
    assert context.response.status_code == 200, context.response.status_code


@when(u'I change the first row of the last Antrag in the admin view to:')
def change_in_admin_view(context):
    """Bearbeitungsformular der Admin-Ansicht laden, Felder aus der Tabelle ändern, absenden."""
    position = _first_position(context)
    url = f'/admin/observationrequestposition/edit/?id={position.id}'
    page = context.client.get(url)
    assert page.status_code == 200, page.status_code
    parser = _FormFields()
    parser.feed(page.get_data(as_text=True))
    data = parser.fields
    assert 'target_coordinates' in data, 'Feld target_coordinates fehlt im Admin-Formular'
    data.update(context.table[0].as_dict())
    context.response = context.client.post(url, data=data, follow_redirects=True)
    assert context.response.status_code == 200, context.response.status_code


def _check_coordinates(position, coordinates):
    """ra_deg/dec_deg ergeben die Koordinaten, die alten Spalten passen dazu."""
    assert position.ra_deg is not None and position.dec_deg is not None, 'ra_deg/dec_deg fehlen'
    actual = format_coordinates(position.ra_deg, position.dec_deg)
    assert actual == coordinates, f'ra_deg/dec_deg ergeben {actual!r}, erwartet {coordinates!r}'
    assert position.target_coordinates == coordinates, position.target_coordinates
    expected = coordinate_parts(position.ra_deg, position.dec_deg)
    actual_parts = {name: getattr(position, name) for name in COORDINATE_PARTS}
    assert actual_parts == expected, f'ra_h … dec_s {actual_parts}, erwartet {expected}'


@then(u'the first row of the last Antrag has the coordinates "{coordinates}" from "{source}"')
def antrag_row_has_coordinates_from(context, coordinates, source):
    """Koordinaten und Herkunft der ersten Zeile des Antrags."""
    position = _first_position(context)
    _check_coordinates(position, coordinates)
    assert position.coordinate_source == source, position.coordinate_source


@then(u'the first row of the last Antrag has the coordinates "{coordinates}"')
def antrag_row_has_coordinates(context, coordinates):
    """Koordinaten der ersten Zeile des Antrags, Herkunft egal."""
    _check_coordinates(_first_position(context), coordinates)


@then(u'the first row of the last Antrag still has ra_deg/dec_deg "{coordinates}"')
def antrag_row_keeps_degrees(context, coordinates):
    """ra_deg/dec_deg der ersten Zeile unverändert (nach abgelehnter Änderung)."""
    position = _first_position(context)
    actual = format_coordinates(position.ra_deg, position.dec_deg)
    assert actual == coordinates, f'ra_deg/dec_deg ergeben {actual!r}, erwartet {coordinates!r}'

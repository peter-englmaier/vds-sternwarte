# copy_order_steps.py
# Schritte für „Antrag als Vorlage kopieren“ (Leseansicht, Antragsliste). Seitenaufrufe über
# den Test-Client, das Speichern mit Datum im Browser (das Formular-JavaScript stellt die
# Blockfelder zusammen). Szenarien brauchen @db; der Antrag kommt aus order_view_steps.py.

import re
from datetime import date

from behave import given, when, then
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from features.environment import webserver_port
from features.steps.antrag_steps import resolve_date
from webapp import db
from webapp.model.db import ObservationRequest, ObservationRequestPosition, ObservatoryReservation, User
from webapp.orders.constants import ORDER_STATUS_CREATED

# Spalten, die in der gespeicherten Kopie gleich sein müssen
COPIED_COLUMNS = ('block_no', 'row_in_block', 'telescope_id', 'filterset_id', 'target',
                  'exposure_count', 'exposure_time', 'mosaic')


def _rows(order_id):
    """Aufnahmezeilen eines Antrags in Block-/Zeilenfolge, frisch aus der Datenbank."""
    db.session.expire_all()
    return (ObservationRequestPosition.query.filter_by(observation_request_id=order_id)
            .order_by(ObservationRequestPosition.block_no, ObservationRequestPosition.row_in_block,
                      ObservationRequestPosition.row_no).all())


def _copy_url(context):
    """Pfad der Kopierseite des zuletzt angelegten Antrags."""
    return f'/orders/{context.last_order_id}/copy'


@given(u'the first row of the last Antrag has the lights path "{path}"')
def first_row_lights_path(context, path):
    """Lights-Ordner der ersten Zeile setzen (sonst nur in Rückmeldungen belegt)."""
    _rows(context.last_order_id)[0].lights_path = path
    db.session.commit()
    context.order_count = ObservationRequest.query.count()


@when(u'I open the read view of the last Antrag')
def open_read_view(context):
    """Leseansicht des Antrags abrufen."""
    context.response = context.client.get(f'/orders/{context.last_order_id}/positions')
    assert context.response.status_code == 200, context.response.status_code


@then(u'the read view offers to copy the last Antrag')
def offers_copy(context):
    """Die Leseansicht enthält den Link „Als neuen Antrag kopieren“."""
    body = context.response.get_data(as_text=True)
    assert _copy_url(context) in body and 'Als neuen Antrag kopieren' in body, 'Kopier-Link fehlt'


@then(u'the read view does not offer to copy the last Antrag')
def does_not_offer_copy(context):
    """Die Leseansicht enthält keinen Kopier-Link."""
    assert _copy_url(context) not in context.response.get_data(as_text=True), 'Kopier-Link vorhanden'


@when(u'I open the archive of my Antraege')
def open_archive(context):
    """Archiv der eigenen Anträge und Beobachtungen abrufen."""
    context.response = context.client.get('/user_order_history')
    assert context.response.status_code == 200, context.response.status_code


@then(u'the archive offers to copy the last Antrag')
def archive_offers_copy(context):
    """Das Archiv verlinkt die Kopierseite (Knopf „Kopieren“)."""
    assert _copy_url(context) in context.response.get_data(as_text=True), 'Kopier-Link fehlt im Archiv'


@then(u'opening the copy of the last Antrag is forbidden')
def copy_forbidden(context):
    """Die Kopierseite eines fremden Entwurfs ergibt 403."""
    response = context.client.get(_copy_url(context))
    assert response.status_code == 403, response.status_code


@when(u'I open the copy of the last Antrag')
def open_copy(context):
    """Kopierseite abrufen."""
    context.response = context.client.get(_copy_url(context))
    assert context.response.status_code == 200, context.response.status_code


@then(u'the copy page is a new Antrag without date')
def copy_page_new_without_date(context):
    """Seite für einen neuen Antrag (Absenden an /actionhandler) ohne vorbelegtes Datum."""
    body = context.response.get_data(as_text=True)
    assert 'value="submit_new_order"' in body, 'Keine Seite für einen neuen Antrag'
    assert 'Kein Datum ausgewählt' in body, 'Datum ist vorbelegt'


@then(u'the copy page shows the objects "{first}" and "{second}"')
def copy_page_objects(context, first, second):
    """Die Objektnamen der Zeilen stehen im Formular."""
    body = context.response.get_data(as_text=True)
    for name in (first, second):
        assert f'value="{name}"' in body, f'Objekt {name} fehlt'


@then(u'the copy page has the participants "{name}" and does not show "{text}"')
def copy_page_participants(context, name, text):
    """Beteiligte vorbelegt, ein fremder Text (z. B. Name des Antragstellers) fehlt."""
    body = context.response.get_data(as_text=True)
    assert f'value="{name}"' in body, f'Beteiligte {name} fehlen'
    assert text not in body, f'"{text}" wird angezeigt'


@then(u'the copy page has the poweruser "{email}" selected')
def copy_page_poweruser(context, email):
    """Der PowerUser des Antrags ist in der Auswahl vorbelegt."""
    user = User.query.filter_by(email=email).one()
    body = context.response.get_data(as_text=True)
    select = re.search(r'<select[^>]*name="head-poweruser_name".*?</select>', body, re.S)
    assert select, 'PowerUser-Auswahl fehlt'
    assert f'<option selected value="{user.id}">' in select.group(0), select.group(0)


@then(u'the copy page has the remark "{pattern}"')
def copy_page_remark(context, pattern):
    """Inhalt des Feldes Anmerkungen; ``{id}`` und ``{date}`` stehen für ID und Datum des kopierten Antrags."""
    body = context.response.get_data(as_text=True)
    field = re.search(r'<textarea[^>]*name="head-remark"[^>]*>(.*?)</textarea>', body, re.S)
    assert field, 'Feld Anmerkungen fehlt'
    original = db.session.get(ObservationRequest, context.last_order_id)
    expected = pattern.replace('{id}', str(original.id)).replace('{date}', f'{original.request_date:%d.%m.%Y}')
    assert field.group(1).strip() == expected, f'Anmerkung {field.group(1)!r}'


@then(u'the copy page does not show "{text}"')
def copy_page_hides(context, text):
    """Ein Text (z. B. der Lights-Ordner) steht nicht auf der Seite."""
    assert text not in context.response.get_data(as_text=True), f'"{text}" wird angezeigt'


@then(u'no Antrag was saved')
def nothing_saved(context):
    """Die Zahl der Anträge ist unverändert."""
    db.session.expire_all()
    assert ObservationRequest.query.count() == context.order_count, 'Es wurde ein Antrag gespeichert'


@when(u'I save the copy of the last Antrag with the date "{value}" in the browser')
def save_copy_in_browser(context, value):
    """Kopierseite öffnen, Datum setzen (wie der Kalender) und „Speichern“ klicken."""
    d = context.driver
    d.get(f'http://localhost:{webserver_port}{_copy_url(context)}')
    WebDriverWait(d, 10).until(lambda _: d.find_elements(By.CSS_SELECTOR, '#positions-root .position-block'))
    iso = resolve_date(value)
    d.execute_script(
        """
        document.querySelector('input[name="head-request_date"]').value = arguments[0];
        document.getElementById('selected_date_display').textContent = arguments[1];
        """,
        iso, date.fromisoformat(iso).strftime('%d.%m.%Y'))
    button = d.find_element(By.CSS_SELECTOR, 'button[name="action"][value="save_order"]')
    d.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", button)
    button.click()
    WebDriverWait(d, 10).until(lambda _: '/edit' in d.current_url)


@then(u'the saved copy belongs to "{email}", is reserved for "{value}" and has the rows of the last Antrag')
def saved_copy(context, email, value):
    """Neuer Entwurf des Benutzers mit Reservierung für das Datum und denselben Zeilen."""
    db.session.expire_all()
    user = User.query.filter_by(email=email).one()
    copy = ObservationRequest.query.filter_by(user_id=user.id).one()
    assert copy.status == ORDER_STATUS_CREATED, copy.status
    assert copy.request_date.date().isoformat() == resolve_date(value), copy.request_date
    reservation = ObservatoryReservation.query.filter_by(observation_request_id=copy.id).first()
    assert reservation is not None, 'Keine Reservierung'
    original, copied = _rows(context.last_order_id), _rows(copy.id)
    assert len(copied) == len(original), f'{len(copied)} statt {len(original)} Zeilen'
    for old, new in zip(original, copied):
        for name in COPIED_COLUMNS:
            assert getattr(new, name) == getattr(old, name), \
                f'{old.target}: {name} ist {getattr(new, name)!r}, erwartet {getattr(old, name)!r}'
        assert new.lights_path is None, new.lights_path


@then(u'the saved copy of "{email}" has the poweruser and remark of the last Antrag')
def saved_copy_head(context, email):
    """PowerUser und Anmerkung (mit Hinweis auf die Kopie) sind aus dem fremden Antrag übernommen."""
    db.session.expire_all()
    user = User.query.filter_by(email=email).one()
    copy = ObservationRequest.query.filter_by(user_id=user.id).one()
    original = db.session.get(ObservationRequest, context.last_order_id)
    assert copy.request_poweruser_id == original.request_poweruser_id, copy.request_poweruser_id
    expected = f'Antragskopie von #{original.id} vom {original.request_date:%d.%m.%Y}: {original.remark}'
    assert copy.remark == expected, copy.remark

# observation_database_steps.py
# Schritte für die Beobachtungsdatenbank (/observationlist_complete, Test-Client).
# Rückmeldung abschließen und Antragsliste kommen aus feedback_complete_steps.py und
# poweruser_cancel_feedback_steps.py.

from behave import given, when, then
from flask import url_for
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from features.environment import webserver_port
from webapp import db
from webapp.model.db import ObservationRequest


# Spaltenkopf -> Schlüssel des Spaltenfilters
PERSON_COLUMNS = {'AS': 'imager', 'PU': 'observer'}


def _open(context, **args):
    """Beobachtungsdatenbank mit den Query-Parametern ``args`` aufrufen."""
    with context._flask_app.test_request_context():
        url = url_for('main.observation_database', **args)
    context.response = context.client.get(url)
    assert context.response.status_code == 200, context.response.status_code
    context.page = context.response.get_data(as_text=True)


def _edit_url(context):
    """Adresse zum Korrigieren der Rückmeldung des zuletzt angelegten Antrags."""
    db.session.expire_all()
    feedback = ObservationRequest.query.filter_by(source_request_id=context.last_order_id).one()
    with context._flask_app.test_request_context():
        return url_for('orders.edit_observation_feedback', feedback_id=feedback.id)


@given(u'the lights browse url is "{url}"')
def set_browse_url(context, url):
    """LIGHTS_BROWSE_URL für dieses Szenario setzen; danach wieder zurück."""
    config = context._flask_app.config
    old = config.get('LIGHTS_BROWSE_URL')
    config['LIGHTS_BROWSE_URL'] = url or None
    context.add_cleanup(config.__setitem__, 'LIGHTS_BROWSE_URL', old)


@given(u'there is no lights browse url')
def no_browse_url(context):
    """LIGHTS_BROWSE_URL für dieses Szenario leeren; danach wieder zurück."""
    set_browse_url(context, '')


@given(u'the feedback of the last Antrag belongs to the Antrag {number:d}')
def set_source_request(context, number):
    """Antrags-ID der Rückmeldung fest setzen, damit Teile der Nummer prüfbar sind."""
    feedback = ObservationRequest.query.filter_by(source_request_id=context.last_order_id).one()
    feedback.source_request_id = number
    db.session.commit()


@when(u'I open the observation database')
def open_database(context):
    """Beobachtungsdatenbank ohne Filter aufrufen (neuester Monat mit Einträgen)."""
    _open(context)


@when(u'I search the observation database for "{text}"')
def search_database(context, text):
    """Beobachtungsdatenbank mit Suchtext aufrufen."""
    _open(context, q=text)


@when(u'I search the observation database for the id of the last Antrag with "{pattern}"')
def search_database_for_id(context, pattern):
    """Nach der Antrags-ID suchen; ``{id}`` im Suchtext steht für die ID."""
    _open(context, q=pattern.replace('{id}', str(context.last_order_id)))


@when(u'I filter the observation database by the id of the last Antrag')
def filter_database_by_id(context):
    """Spaltenfilter ID auf den zuletzt angelegten Antrag setzen, nach ID sortiert."""
    _open(context, cf_request=f'#{context.last_order_id}', sort='request')


@when(u'I filter the observation database by the id "{value}"')
def filter_database_by_value(context, value):
    """Spaltenfilter ID auf einen beliebigen Wert setzen, auch einen ungültigen."""
    _open(context, cf_request=value)


@then(u'the observation database shows the id of the last Antrag')
def shows_order_id(context):
    """Die Spalte ID enthält die Nummer des Originalantrags."""
    cell = f'<td class="obs-fit obs-request">#{context.last_order_id}</td>'
    assert cell in context.page, f'{cell!r} fehlt in der Liste'


@then(u'the observation database lists "{target}"')
def lists_target(context, target):
    """Das Objekt steht in der Liste."""
    assert target in context.page, f'{target!r} fehlt in der Liste'


@then(u'the observation database does not list "{target}"')
def does_not_list_target(context, target):
    """Das Objekt steht nicht in der Liste."""
    assert target not in context.page, f'{target!r} steht in der Liste'


@then(u'the observation database offers to correct the last Antrag')
def offers_edit(context):
    """Der Stift zum Korrigieren ist vorhanden."""
    assert _edit_url(context) in context.page, 'Stift zum Korrigieren fehlt'


@then(u'the observation database does not offer to correct the last Antrag')
def does_not_offer_edit(context):
    """Der Stift zum Korrigieren fehlt."""
    assert _edit_url(context) not in context.page, 'Stift zum Korrigieren ist vorhanden'


@then(u'the observation database links "{url}"')
def links_url(context, url):
    """Die Seite enthält einen Link mit dieser Adresse."""
    assert f'href="{url}"' in context.page, f'Link {url!r} fehlt'


@then(u'the observation database shows "{text}" without link')
def shows_without_link(context, text):
    """Der Text steht auf der Seite, aber kein Lights-Link (kein ?dir=)."""
    assert text in context.page, f'{text!r} fehlt'
    assert '?dir=' not in context.page, 'Lights-Link vorhanden'


@when(u'I open the observation database in the browser')
def open_database_in_browser(context):
    """Beobachtungsdatenbank ohne Filter im Browser öffnen."""
    with context._flask_app.test_request_context():
        url = url_for('main.observation_database')
    context.driver.get(f'http://localhost:{webserver_port}{url}')


@when(u'I choose only my own entries in the filter of the column "{label}" in the browser')
def choose_own_entries(context, label):
    """Filtermenü der Spalte AS oder PU öffnen und „Nur eigene“ klicken."""
    column = f'.obs-cf[data-column="{PERSON_COLUMNS[label]}"]'
    wait = WebDriverWait(context.driver, 10)
    wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, f'{column} .obs-cf-toggle'))).click()
    wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, f'{column} .obs-cf-own'))).click()


@then(u'the observation database in the browser lists exactly the objects "{targets}"')
def browser_lists_exactly(context, targets):
    """Die Tabelle zeigt genau diese Objekte (kommagetrennt), auch nach dem Nachladen per htmx."""
    expected = sorted(target.strip() for target in targets.split(','))

    def shown(driver):
        """Objekte der Tabelle; in einem Skript gelesen, damit htmx nichts dazwischen ersetzt."""
        return sorted(driver.execute_script(
            "return [...document.querySelectorAll('.obs-table tbody .obs-object')].map(c => c.textContent.trim())"))

    WebDriverWait(context.driver, 10).until(
        lambda driver: shown(driver) == expected, f'Erwartet: {expected}')


@then(u'only "{name}" is selected in the filter of the column "{label}"')
def only_person_selected(context, name, label):
    """Im Filtermenü der Spalte AS oder PU ist nur dieser Name angehakt."""
    checked = context.driver.execute_script(
        "return [...document.querySelectorAll(arguments[0])].map(b => b.value)",
        f'.obs-cf[data-column="{PERSON_COLUMNS[label]}"] .obs-cf-value:checked')
    assert checked == [name], f'Ausgewählt: {checked}'


@when(u'the browser window shows {width:d} x {height:d} pixels and the table has {count:d} rows')
def small_window_long_table(context, width, height, count):
    """Sichtbaren Bereich verkleinern und die erste Zeile im Browser vervielfachen."""
    d = context.driver
    old = d.get_window_size()
    context.add_cleanup(d.set_window_size, old['width'], old['height'])
    d.set_window_size(width, height)
    # Fensterrahmen ausgleichen, damit der sichtbare Bereich die verlangte Größe hat
    inner = d.execute_script('return [window.innerWidth, window.innerHeight]')
    d.set_window_size(2 * width - inner[0], 2 * height - inner[1])
    d.execute_script("""
        const row = document.querySelector('.obs-table tbody tr');
        for (let i = 1; i < arguments[0]; i++) row.after(row.cloneNode(true));
        window.dispatchEvent(new Event('resize'));
    """, count)


@then(u'the table scrolls in the browser, but the page does not')
def only_table_scrolls(context):
    """Ans Ende scrollen: die Seite bleibt oben, die Tabelle bewegt sich."""
    page, table, space = context.driver.execute_script("""
        const box = document.getElementById('obs-table-scroll');
        window.scrollTo({top: 9999, behavior: 'instant'});
        box.scrollTop = 9999;
        return [window.scrollY, box.scrollTop, box.clientHeight];
    """)
    assert page == 0, f'Seite scrollt um {page} px'
    assert table > 0, 'Tabelle scrollt nicht'
    assert space > 240, f'Tabellenbereich nur {space} px hoch'

# order_view_steps.py
# Schritte für die Leseansicht eines Antrags (/orders/<id>/positions): Kopf, Anmerkungen
# und Tabelle mit einer Zeile je Block.
# Szenarien brauchen @db (siehe features/environment.py); Browser-Schritte nutzen Selenium.

from datetime import datetime

from behave import given, when, then
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from antrag_steps import resolve_date
from features.environment import webserver_port
from webapp import db
from webapp.orders.constants import ORDER_STATUS_CREATED, RT_OBSERVATION
from webapp.model.db import (
    Filterset, Observatory, ObservationRequest, ObservationRequestPosition, Telescope, User,
)


@given(u'the telescope "{telescope}" has the short name "{short_name}"')
def telescope_with_short_name(context, telescope, short_name):
    """Kurznamen eines Teleskops setzen (Spalte telescope.short_name)."""
    Telescope.query.filter_by(name=telescope).one().short_name = short_name
    db.session.commit()


@given(u'the site of "{observatory}" has the short name "{short_name}"')
def site_with_short_name(context, observatory, short_name):
    """Kurznamen des Standorts eines Observatoriums setzen (Spalte site.short_name)."""
    Observatory.query.filter_by(name=observatory).one().site.short_name = short_name
    db.session.commit()


@given(u'"{email}" has an Antrag for "{observatory}" on "{day}" with the blocks:')
def antrag_with_blocks(context, email, observatory, day):
    """Antrag direkt in der Datenbank anlegen; jede Tabellenzeile ist ein Block mit einer Zeile.

    Spalten: telescope, object, ra, dec (Grad), count, seconds. Filterset ist das erste
    des Teleskops. Mit der optionalen Spalte block teilen sich Zeilen mit gleicher Nummer
    einen Block.
    """
    user = User.query.filter_by(email=email).one()
    obs = Observatory.query.filter_by(name=observatory).one()
    order = ObservationRequest(name='Testantrag', user_id=user.id, request_observatory_id=obs.id,
                               request_date=datetime.fromisoformat(resolve_date(day)),
                               request_type=RT_OBSERVATION, status=ORDER_STATUS_CREATED)
    db.session.add(order)
    db.session.flush()
    rows_in_block = {}
    for number, row in enumerate(context.table, start=1):
        telescope = Telescope.query.filter_by(name=row['telescope'], observatory_id=obs.id).one()
        filterset = Filterset.query.filter_by(telescope_id=telescope.id).first()
        block_no = int(row.get('block', number))
        rows_in_block[block_no] = rows_in_block.get(block_no, 0) + 1
        db.session.add(ObservationRequestPosition(
            observation_request_id=order.id, row_no=number, block_no=block_no,
            row_in_block=rows_in_block[block_no],
            telescope_id=telescope.id, filterset_id=filterset.id if filterset else None,
            target=row['object'], ra_deg=float(row['ra']), dec_deg=float(row['dec']),
            exposure_count=int(row['count']), exposure_time=int(row['seconds']), mosaic=False))
    db.session.commit()
    context.last_order_id = order.id


@given(u'the last Antrag has the remark "{remark}"')
def antrag_with_remark(context, remark):
    """Anmerkung des zuletzt angelegten Antrags setzen; "\\n" trennt Zeilen."""
    order = db.session.get(ObservationRequest, context.last_order_id)
    order.remark = remark.replace('\\n', '\n')
    db.session.commit()


@when(u'I open the order view of the last Antrag in the browser')
def open_last_order_view(context):
    """Ansicht des zuletzt angelegten Antrags öffnen und auf die Tabelle warten."""
    d = context.driver
    d.get(f'http://localhost:{webserver_port}/orders/{context.last_order_id}/positions')
    WebDriverWait(d, 10).until(EC.presence_of_element_located((By.CSS_SELECTOR, '.order-blocks tbody')))


def _block_row(context, number):
    """Tabellenzeile eines Blocks der Leseansicht zurückgeben (Nummer ab 1)."""
    return context.driver.find_element(By.CSS_SELECTOR, f'.order-blocks tr[data-block="{number - 1}"]')


@then(u'the title of the order view is "{title}" with the id of the last Antrag')
def order_view_title(context, title):
    """Titel im Kopf mit der Antrags-ID, z. B. "Antrag #123"."""
    text = context.driver.find_element(By.CSS_SELECTOR, '.order-title').text
    assert text == f'{title} #{context.last_order_id}', f'Titel {text!r}'


@then(u'the site of the order view is "{text}" with the tooltip "{title}"')
def order_view_site_shows(context, text, title):
    """Ort im Kopf: Kurzname des Standorts, voller Name im Tooltip."""
    span = context.driver.find_element(By.CSS_SELECTOR, '.order-night span')
    assert span.text == text, f'Ort {span.text!r}'
    assert span.get_attribute('title') == title, f'Tooltip {span.get_attribute("title")!r}'


@then(u'the remarks of the order view are "{first}" and "{second}"')
def order_view_remarks(context, first, second):
    """Anmerkungen im Kasten über der Tabelle, eine Zeile je Zeile der Anmerkung."""
    box = context.driver.find_element(By.CSS_SELECTOR, '.order-remark')
    lines = [div.text for div in box.find_elements(By.CSS_SELECTOR, ':scope > div')][1:]
    assert lines == [first, second], f'Anmerkungen {lines!r}'


@then(u'the order view has no remarks')
def order_view_without_remarks(context):
    """Ohne Anmerkung fehlt der Kasten."""
    assert not context.driver.find_elements(By.CSS_SELECTOR, '.order-remark')


@then(u'the telescope of block {number:d} of the order view is "{text}" with the tooltip "{title}"')
def order_view_telescope_shows(context, number, text, title):
    """Teleskop-Zelle eines Blocks: angezeigter (Kurz-)Name und Tooltip mit vollem Namen."""
    cell = _block_row(context, number).find_element(By.CSS_SELECTOR, '.order-telescope')
    assert cell.text == text, f'Block {number}: {cell.text!r}'
    assert cell.get_attribute('title') == title, f'Tooltip {cell.get_attribute("title")!r}'


@then(u'block {number:d} of the order view is one table row with {count:d} filter rows')
def order_view_block_one_row(context, number, count):
    """Ein Block ist eine Tabellenzeile wie in der Beobachtungsdatenbank: Teleskop einmal,
    die Zeilen des Blocks (Filter, Anzahl, Belichtung) untereinander in ihren Zellen."""
    rows = context.driver.find_elements(By.CSS_SELECTOR, '.order-blocks tbody tr')
    assert len(rows) == 1, f'{len(rows)} Tabellenzeilen'
    block = _block_row(context, number)
    assert len(block.find_elements(By.CSS_SELECTOR, '.order-telescope')) == 1
    filters = block.find_elements(By.CSS_SELECTOR, '.order-filters div')
    assert len(filters) == count, f'Block {number}: {len(filters)} Zeilen'


@then(u'the coordinates of block {number:d} of the order view are "{ra}" and "{dec}"')
def order_view_coordinates(context, number, ra, dec):
    """Koordinaten eines Blocks zweizeilig mit Einheiten: erste Zeile RA, zweite Dec."""
    cell = _block_row(context, number).find_element(By.CSS_SELECTOR, '.order-coordinates')
    lines = [div.text for div in cell.find_elements(By.TAG_NAME, 'div')]
    assert lines == [ra, dec], f'Block {number}: {lines!r}'

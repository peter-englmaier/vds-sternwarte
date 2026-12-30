# catalogue_steps.py
# Schritte für Objektkatalog, Teleskope und den Blockkopf (Objekttyp, Mosaik-Panel)
# im Antragsformular. Browser-Schritte nutzen Selenium (siehe astronight_steps.py).

from behave import given, when, then
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

import re
import time
from datetime import date, timedelta

from antrag_steps import resolve_date
from features.environment import webserver_port
from webapp import db
from webapp.model.db import (
    Catalogue, CatalogueMeta, Filterset, ObjectTypes, Observatory,
    ObservationRequestPosition, Telescope,
)


def _ra_at_culmination(value, day):
    """RA in Grad eines Objekts, das zur angegebenen Zeit kulminiert.

    Um Mitternacht (wahre Ortszeit) kulminiert, was der Sonne gegenüber steht;
    je Stunde früher ist die RA um 15° kleiner.

    Parameters
    ----------
    value : str
        ``midnight``, ``midnight-2h`` oder ``midnight+2h``.
    day : datetime.date
        Datum des Abends.

    Returns
    -------
    float
        Rektaszension in Grad.
    """
    from astropy.coordinates import get_sun
    from astropy.time import Time

    match = re.fullmatch(r'midnight(?:([+-]\d+)h)?', value)
    assert match, f'Unknown culmination "{value}"'
    sun = get_sun(Time((day + timedelta(days=1)).isoformat()))
    return (sun.ra.deg + 180 + 15 * int(match.group(1) or 0)) % 360


@given(u'the catalogue contains for the night of "{value}":')
def catalogue_contains_for_night(context, value):
    """Katalogeinträge anlegen, deren RA sich aus der Kulmination in dieser Nacht ergibt."""
    day = date.fromisoformat(resolve_date(value))
    _add_catalogue_entries([(row, _ra_at_culmination(row['culmination'], day)) for row in context.table])


@given(u'the catalogue contains:')
def catalogue_contains(context):
    """Katalogeinträge mit Objekttypen anlegen (ra/dec in Grad)."""
    _add_catalogue_entries([(row, float(row['ra'])) for row in context.table])


def _add_catalogue_entries(entries):
    """Paare aus Tabellenzeile und RA (Grad) als Katalogeinträge speichern."""
    meta = CatalogueMeta(name='Test', author='Test', source='Test', description='Test',
                         license='Test', maintainer='Test')
    db.session.add(meta)
    db.session.flush()
    for row, ra in entries:
        object_type = ObjectTypes.query.filter_by(Objecttype=row['type']).first()
        if object_type is None:
            object_type = ObjectTypes(Objecttype=row['type'])
            db.session.add(object_type)
            db.session.flush()
        db.session.add(Catalogue(catalogue_meta_id=meta.id, name=row['name'], long_name=row['long_name'],
                                 type=object_type.id, ra=ra, dec=float(row['dec'])))
    db.session.commit()


@given(u'the observatory "{observatory}" has the telescope "{telescope}" with the filterset "{filterset}" of {quantity:d} filters')
def observatory_has_telescope_with_quantity(context, observatory, telescope, filterset, quantity):
    """Teleskop mit einem Filterset aus mehreren Filtern anlegen."""
    observatory_has_telescope(context, observatory, telescope, filterset, quantity)


@given(u'the observatory "{observatory}" has the telescope "{telescope}" with the filterset "{filterset}"')
def observatory_has_telescope(context, observatory, telescope, filterset, quantity=1):
    """Teleskop mit einem Filterset an einem Observatorium anlegen."""
    obs = Observatory.query.filter_by(name=observatory).first()
    assert obs is not None, f'Observatory "{observatory}" not found'
    tel = Telescope(name=telescope, observatory_id=obs.id, aperature_mm=400, focal_length_mm=2800,
                    camera_name='Testkamera', status='0')
    db.session.add(tel)
    db.session.flush()
    db.session.add(Filterset(name=filterset, telescope_id=tel.id, priority=1, quantity=quantity))
    db.session.commit()


def _first_block(context):
    """Ersten Positionsblock im Formular zurückgeben."""
    return context.driver.find_element(By.CSS_SELECTOR, '#positions-root .position-block')


@when(u'I type "{text}" into the object field in the browser')
def type_object(context, text):
    """Text in das Objektfeld des ersten Blocks tippen."""
    field = _first_block(context).find_element(By.CSS_SELECTOR, '.target_input')
    field.clear()
    field.send_keys(text)


@then(u'the object suggestions contain "{name}"')
def suggestions_contain(context, name):
    """Die Vorschlagsliste zeigt einen Eintrag, der mit dem Namen beginnt."""
    WebDriverWait(context.driver, 10).until(EC.visibility_of_element_located(
        (By.XPATH, f'//div[@role="listbox"]/button[starts-with(normalize-space(.), "{name} ")]')))


@when(u'I choose the object suggestion "{name}"')
def choose_suggestion(context, name):
    """Den Vorschlag mit diesem Namen anklicken."""
    item = WebDriverWait(context.driver, 10).until(EC.visibility_of_element_located(
        (By.XPATH, f'//div[@role="listbox"]/button[starts-with(normalize-space(.), "{name} ")]')))
    item.click()


@when(u'I leave the object field')
def leave_object_field(context):
    """Das Objektfeld mit Tab verlassen."""
    _first_block(context).find_element(By.CSS_SELECTOR, '.target_input').send_keys(Keys.TAB)


@then(u'the object field contains "{name}" with the object type "{object_type}"')
def object_field_contains(context, name, object_type):
    """Objektfeld und Objekttyp des ersten Blocks prüfen."""
    block = _first_block(context)
    WebDriverWait(context.driver, 10).until(
        lambda d: block.find_element(By.CSS_SELECTOR, '.target_input').get_attribute('value') == name)
    select = block.find_element(By.CSS_SELECTOR, '.objecttype_box')
    assert select.get_attribute('value') == object_type, \
        f'Objekttyp ist "{select.get_attribute("value")}", erwartet "{object_type}"'


@then(u'the catalogue info shows "{text}"')
def catalogue_info_shows(context, text):
    """Der Hinweis unter dem Objektfeld enthält den Text."""
    WebDriverWait(context.driver, 10).until(EC.text_to_be_present_in_element(
        (By.CSS_SELECTOR, '#positions-root .position-block .catalogue-info'), text))


@when(u'I enter the mosaic panel "{panel}" and {count:d} images of {seconds:d} s and save the Antrag')
def enter_panel_and_save(context, panel, count, seconds):
    """Filterset, Panel, Anzahl und Belichtungszeit eintragen und den Antrag speichern."""
    _fill_and_save(context, panel, count, seconds)
    WebDriverWait(context.driver, 10).until(lambda d: '/edit' in d.current_url)


@when(u'I save the Antrag without object name, bypassing the browser check')
def save_without_object_name(context):
    """Objektfeld leeren, die Pflichtprüfung des Browsers abschalten und speichern.

    So kommt der leere Name beim Server an, der ihn selbst ablehnen muss.
    """
    field = _first_block(context).find_element(By.CSS_SELECTOR, '.target_input')
    field.clear()
    context.driver.execute_script("arguments[0].removeAttribute('required');", field)
    _fill_and_save(context, "1", 10, 60)


@then(u'the page shows the message "{text}"')
def page_shows_message(context, text):
    """Eine Flash-Meldung der Seite enthält den Text."""
    WebDriverWait(context.driver, 10).until(EC.text_to_be_present_in_element(
        (By.CSS_SELECTOR, '.alert'), text))


@then(u'the saved positions have the object "{target}" and no coordinates')
def saved_without_coordinates(context, target):
    """Alle gespeicherten Zeilen haben den Objektnamen und leere Koordinaten."""
    db.session.expire_all()
    positions = ObservationRequestPosition.query.all()
    assert positions, 'No positions saved'
    for pos in positions:
        assert pos.target == target, f'target {pos.target!r}'
        assert not pos.target_coordinates, f'target_coordinates {pos.target_coordinates!r}'
        assert pos.ra_deg is None and pos.dec_deg is None, f'ra_deg/dec_deg {pos.ra_deg!r}/{pos.dec_deg!r}'
        assert pos.coordinate_source is None, f'coordinate_source {pos.coordinate_source!r}'


def _fill_and_save(context, panel, count, seconds):
    """Filterset, Panel, Anzahl und Belichtungszeit im ersten Block eintragen und „Speichern“ klicken."""
    d = context.driver
    block = _first_block(context)
    # Teleskop und Filterset werden nach der Wahl des Observatoriums per fetch geladen
    WebDriverWait(d, 10).until(lambda _: len(block.find_elements(
        By.CSS_SELECTOR, 'select.filterset_box option:not([value="-2"])')) > 0)
    filterset = block.find_element(By.CSS_SELECTOR, 'select.filterset_box')
    d.execute_script("arguments[0].selectedIndex = arguments[0].options.length - 1;", filterset)
    for selector, value in (('.mosaic_panel_input', panel),
                            ('input[name$="-exposure_count"]', count),
                            ('input[name$="-exposure_time"]', seconds)):
        field = block.find_element(By.CSS_SELECTOR, selector)
        field.clear()
        field.send_keys(str(value))
    button = d.find_element(By.CSS_SELECTOR, 'button[name="action"][value="save_order"]')
    # sonst liegt der Button bei langen Seiten unter der Fußzeile und der Klick wird abgefangen;
    # 'instant', weil Bootstrap scroll-behavior: smooth setzt
    d.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", button)
    button.click()


@then(u'the saved positions have the object "{target}", the object type "{object_type}" and the mosaic panel {panel:d}')
def saved_positions(context, target, object_type, panel):
    """Alle gespeicherten Zeilen haben Objekt, Objekttyp und Panel des Blocks."""
    db.session.expire_all()
    positions = ObservationRequestPosition.query.all()
    assert positions, 'No positions saved'
    for pos in positions:
        assert pos.target == target, f'target {pos.target!r}'
        assert pos.target_objecttype == object_type, f'objecttype {pos.target_objecttype!r}'
        assert pos.mosaic_panel == panel, f'mosaic_panel {pos.mosaic_panel!r}'
        assert pos.mosaic, 'mosaic not set'


@then(u'the reloaded Antrag shows the object type "{object_type}" and the mosaic panel "{panel}"')
def reloaded_antrag_shows(context, object_type, panel):
    """Nach dem Speichern zeigt die Bearbeitungsseite die Werte im Blockkopf wieder an."""
    context.driver.refresh()
    block = _first_block(context)
    assert block.find_element(By.CSS_SELECTOR, '.objecttype_box').get_attribute('value') == object_type
    assert block.find_element(By.CSS_SELECTOR, '.mosaic_panel_input').get_attribute('value') == panel


@then(u'the visibility shows "{text}"')
def visibility_shows(context, text):
    """Der Zeitraum über 30° des ersten Blocks enthält den Text."""
    WebDriverWait(context.driver, 15).until(EC.text_to_be_present_in_element(
        (By.CSS_SELECTOR, '#positions-root .position-block .target-visibility'), text))


@when(u'the browser restores the observatory "{name}" and the date "{value}" without events')
def browser_restores_state(context, name, value):
    """Formularwiederherstellung des Browsers nachstellen: Werte ohne Ereignisse setzen."""
    from features.steps.antrag_steps import resolve_date
    obs = Observatory.query.filter_by(name=name).first()
    context.driver.execute_script(
        """
        document.querySelector('input[name="head-request_date"]').value = arguments[0];
        document.getElementById('observatory_select').value = arguments[1];
        document.querySelectorAll('#positions-root select.telescope_box').forEach(s => { s.innerHTML = ''; });
        syncRestoredState();
        """,
        resolve_date(value), str(obs.id))


@then(u'the date display shows "{value}" and the telescope list is filled')
def date_display_and_telescopes(context, value):
    """Datumsanzeige passt zum Datum, die Teleskopliste ist gefüllt."""
    from datetime import date
    from features.steps.antrag_steps import resolve_date
    expected = date.fromisoformat(resolve_date(value)).strftime('%d.%m.%Y')
    d = context.driver
    assert d.find_element(By.ID, 'selected_date_display').text == expected
    WebDriverWait(d, 10).until(lambda _: len(d.find_elements(
        By.CSS_SELECTOR, '#positions-root select.telescope_box option')) > 0)
    assert d.find_element(By.ID, 'edit-pos-form').get_attribute('autocomplete') == 'off'



@when(u'I choose the observatory "{name}" and enter {count:d} images of {seconds:d} s in the browser')
def enter_images(context, name, count, seconds):
    """Observatorium wählen, auf die Filtersets warten und Anzahl/Belichtung eintragen."""
    d = context.driver
    obs = Observatory.query.filter_by(name=name).first()
    d.execute_script("""
        const select = document.getElementById('observatory_select');
        select.value = arguments[0];
        select.dispatchEvent(new Event('change', { bubbles: true }));""", str(obs.id))
    block = _first_block(context)
    WebDriverWait(d, 10).until(lambda _: len(block.find_elements(
        By.CSS_SELECTOR, 'select.filterset_box option[data-quantity]')) > 0)
    for selector, value in (('input[name$="-exposure_count"]', count), ('input[name$="-exposure_time"]', seconds)):
        field = block.find_element(By.CSS_SELECTOR, selector)
        field.clear()
        field.send_keys(str(value))


@then(u'the row time shows "{per_filter}" and "{total}"')
def row_time_shows(context, per_filter, total):
    """Die Zeitzelle der ersten Zeile zeigt beide Texte."""
    cell = _first_block(context).find_element(By.CSS_SELECTOR, '.row-time')
    WebDriverWait(context.driver, 5).until(lambda _: total in cell.text)
    assert per_filter in cell.text, f'Zeile zeigt {cell.text!r}'


@then(u'the block total shows "{text}"')
def block_total_shows(context, text):
    """Die Gesamtzeit des ersten Blocks zeigt den Text."""
    el = _first_block(context).find_element(By.CSS_SELECTOR, '.block-total')
    WebDriverWait(context.driver, 5).until(lambda _: el.is_displayed() and el.text == text)


# erwartete Farbe und Tooltip-Anfang der Gesamtzeit je Stufe (exposure-times.js)
TOTAL_LEVELS = {
    'ok': (None, None),
    'warn': ('text-warning-emphasis', 'Gesamtzeit > 90% der Nacht'),
    'danger': ('text-danger', 'Gesamtzeit >= Nacht'),
}
# erwartete Farbe und Tooltip-Anfang der Blöcke je Stufe
BLOCK_LEVELS = {
    'ok': (None, None),
    'warn': ('text-warning-emphasis', 'Block endet in den letzten 10 %'),
    'danger': ('text-danger', 'Block endet nach dem Beobachtungszeitraum'),
    'missed': ('text-danger', 'Der Beobachtungszeitraum ist vorbei'),
}


def _assert_level(el, levels, level):
    """Farbklasse und Tooltip-Anfang eines Elements passen zur Stufe."""
    css, title = levels[level]
    classes = el.get_attribute('class').split()
    tooltip = el.get_attribute('title') or ''
    for other, _ in levels.values():
        if other and other != css:
            assert other not in classes, f'{other} unerwartet: {classes}'
    if css:
        assert css in classes, f'{css} fehlt: {classes} ({el.text!r})'
        assert tooltip.startswith(title), f'Tooltip {tooltip!r}, erwartet {title!r}'
    else:
        assert 'Nacht' not in tooltip and 'Beobachtungszeitraum' not in tooltip, \
            f'Tooltip unerwartet: {tooltip!r} ({el.text!r})'


@when(u'I enter images for {percent:d} percent of the astronomical night in the browser')
def enter_images_for_night_share(context, percent):
    """Auf Nacht und Filtersets warten, dann Aufnahmen für den Anteil der Nacht eintragen.

    Bilder zu 60 s; die Anzahl wird aufgerundet, bei 4 Filtern also auf 4 Minuten genau.
    """
    d = context.driver
    WebDriverWait(d, 10).until(lambda _: d.find_element(By.ID, 'astro-night').get_attribute('data-night-seconds'))
    night_seconds = int(d.find_element(By.ID, 'astro-night').get_attribute('data-night-seconds'))
    block = _first_block(context)
    WebDriverWait(d, 10).until(lambda _: len(block.find_elements(
        By.CSS_SELECTOR, 'select.filterset_box option[data-quantity]')) > 0)
    quantity = int(block.find_element(
        By.CSS_SELECTOR, 'select.filterset_box option:checked').get_attribute('data-quantity'))
    count = -(-night_seconds * percent // (100 * 60 * quantity))  # aufrunden
    for selector, value in (('input[name$="-exposure_count"]', count), ('input[name$="-exposure_time"]', 60)):
        field = block.find_element(By.CSS_SELECTOR, selector)
        field.clear()
        field.send_keys(str(value))


def _block(context, number):
    """Positionsblock Nummer ``number`` (ab 1) im Formular."""
    blocks = context.driver.find_elements(By.CSS_SELECTOR, '#positions-root .position-block')
    assert len(blocks) >= number, f'nur {len(blocks)} Blöcke'
    return blocks[number - 1]


@then(u'the order total is marked as "{level}"')
def order_total_marked(context, level):
    """Farbe und Tooltip der Antragssumme und des (einzigen) Blocks passen zur Stufe."""
    line = WebDriverWait(context.driver, 10).until(EC.visibility_of_element_located(
        (By.CSS_SELECTOR, '#order-total .order-total-time')))
    _assert_level(line, TOTAL_LEVELS, level)
    block = _first_block(context)
    for selector in ('.block-total', '.block-schedule'):
        _assert_level(block.find_element(By.CSS_SELECTOR, selector), BLOCK_LEVELS, level)


@then(u'the schedule of block {number:d} is marked as "{level}"')
def block_schedule_marked(context, number, level):
    """Geplanter Zeitraum und Gesamtzeit eines Blocks haben Farbe und Tooltip der Stufe."""
    block = _block(context, number)
    schedule = block.find_element(By.CSS_SELECTOR, '.block-schedule')
    css = BLOCK_LEVELS[level][0]
    try:
        WebDriverWait(context.driver, 15).until(lambda _: schedule.is_displayed() and (
            css in schedule.get_attribute('class').split() if css
            else not any(c in schedule.get_attribute('class').split()
                         for c, _ in BLOCK_LEVELS.values() if c)))
    except Exception:
        raise AssertionError(f'Block {number}: {schedule.text!r}, Klassen {schedule.get_attribute("class")!r}')
    for selector in ('.block-total', '.block-schedule'):
        _assert_level(block.find_element(By.CSS_SELECTOR, selector), BLOCK_LEVELS, level)


@when(u'I enter the object "{name}" in block {number:d} in the browser')
def enter_object_in_block(context, name, number):
    """Objektnamen eintippen, Feld verlassen und auf den Beobachtungszeitraum warten."""
    block = _block(context, number)
    field = block.find_element(By.CSS_SELECTOR, '.target_input')
    field.clear()
    field.send_keys(name)
    field.send_keys(Keys.TAB)
    WebDriverWait(context.driver, 15).until(lambda _: block.get_attribute('data-window-start')
                                            and 'Beobachtungszeitraum' in block.text)


@when(u'I move block {number:d} up in the browser')
def move_block_up(context, number):
    """Block aktivieren und mit dem Pfeil nach oben schieben."""
    d = context.driver
    block = _block(context, number)
    d.execute_script('arguments[0].focus()', block)
    # per Skript klicken: die Werkzeugleiste liegt nach dem Scrollen außerhalb des Fensters
    d.execute_script('arguments[0].click()', d.find_element(By.ID, 'move-up'))
    WebDriverWait(d, 5).until(lambda _: _block(context, number - 1) == block)


@then(u'the order total shows "{text}"')
def order_total_shows(context, text):
    """Unter den Blöcken steht der Text (Gesamtzeit, Restzeit oder Überschreitung)."""
    totals = context.driver.find_element(By.ID, 'order-total')
    try:
        WebDriverWait(context.driver, 5).until(lambda _: text in totals.text)
    except Exception:
        raise AssertionError(f'{text!r} fehlt in {totals.text!r}')


@then(u'the planned end is the end of the observation window of block {number:d}')
def planned_end_is_window_end(context, number):
    """Ein roter Block belegt die Montierung nur bis zum Ende seines Beobachtungszeitraums."""
    d = context.driver
    block = _block(context, number)
    window_end = int(block.get_attribute('data-window-end'))
    tz = d.find_element(By.ID, 'astro-night').get_attribute('data-night-tz')
    expected = d.execute_script(
        "return new Intl.DateTimeFormat('de-DE', {hour: '2-digit', minute: '2-digit', timeZone: arguments[1] || undefined})"
        ".format(arguments[0])", window_end, tz)
    order_total_shows(context, f'Ende geplant {expected}')


@then(u'block {second:d} is planned to start when block {first:d} ends')
def block_starts_after(context, second, first):
    """Der geplante Beginn eines Blocks ist das geplante Ende des anderen."""
    def times(number):
        text = _block(context, number).find_element(By.CSS_SELECTOR, '.block-schedule').text
        match = re.search(r'geplant (\d{2}:\d{2}) – (\d{2}:\d{2})', text)
        assert match, f'Block {number}: {text!r}'
        return match.groups()
    assert times(second)[0] == times(first)[1], f'{times(first)} / {times(second)}'


@when(u'I copy the active block in the browser')
def copy_active_block(context):
    """Aktiven Block über die Werkzeugleiste kopieren."""
    d = context.driver
    count = len(d.find_elements(By.CSS_SELECTOR, '#positions-root .position-block'))
    d.find_element(By.ID, 'copy-active').click()
    WebDriverWait(d, 5).until(lambda _: len(d.find_elements(
        By.CSS_SELECTOR, '#positions-root .position-block')) == count + 1)


@when(u'I choose the telescope "{telescope}" in block {number:d} in the browser')
def choose_telescope_in_block(context, telescope, number):
    """Teleskop eines Blocks wählen und warten, bis dessen Filtersets geladen sind."""
    d = context.driver
    block = _block(context, number)
    tel = Telescope.query.filter_by(name=telescope).first()
    assert tel is not None, f'Telescope "{telescope}" not found'
    filterset = Filterset.query.filter_by(telescope_id=tel.id).first()
    d.execute_script("""
        const select = arguments[0].querySelector('select.telescope_box');
        select.value = arguments[1];
        select.dispatchEvent(new Event('change', { bubbles: true }));""", block, str(tel.id))
    WebDriverWait(d, 10).until(lambda _: block.find_elements(
        By.CSS_SELECTOR, f'select.filterset_box option[value="{filterset.id}"][data-quantity]'))


@when(u'I type "{text}" into the object field of block {number:d} in the browser')
def type_object_in_block(context, text, number):
    """Text in das Objektfeld eines Blocks tippen."""
    field = _block(context, number).find_element(By.CSS_SELECTOR, '.target_input')
    field.clear()
    field.send_keys(text)


@then(u'the block total of block {number:d} shows "{text}"')
def block_total_of_block_shows(context, number, text):
    """Die Gesamtzeit eines Blocks zeigt den Text."""
    el = _block(context, number).find_element(By.CSS_SELECTOR, '.block-total')
    try:
        WebDriverWait(context.driver, 5).until(lambda _: el.is_displayed() and el.text == text)
    except Exception:
        raise AssertionError(f'Block {number} zeigt {el.text!r}')


@when(u'I reload the Antrag in the browser')
def reload_antrag(context):
    """Bearbeitungsseite des gespeicherten Antrags neu laden."""
    context.driver.refresh()
    _first_block(context)


@then(u'the coordinate fields show RA "{hours}" h and Dec "{degrees}" degrees')
def coordinate_fields_show(context, hours, degrees):
    """Die Koordinatenfelder des ersten Blocks sind aus dem Katalog gefüllt."""
    block = _first_block(context)

    def filled(_):
        """Stunden, Vorzeichen und Grad stimmen mit der Erwartung überein."""
        value = lambda sel: block.find_element(By.CSS_SELECTOR, sel).get_attribute('value')
        # numerisch vergleichen: gespeicherte Koordinaten erscheinen als "05", Katalogwerte als "5"
        try:
            sign = -1 if value('.dec-sign') == '-' else 1
            return (float(value('.ra-h')) == float(hours)
                    and sign * float(value('.dec-d')) == float(degrees))
        except ValueError:
            return False

    WebDriverWait(context.driver, 10).until(filled)


@then(u'the saved positions have coordinates starting with "{ra}" and "{dec}"')
def saved_coordinates(context, ra, dec):
    """Alle gespeicherten Zeilen haben target_coordinates "RA Dec" mit diesen Anfängen."""
    db.session.expire_all()
    positions = ObservationRequestPosition.query.all()
    assert positions, 'No positions saved'
    for pos in positions:
        parts = (pos.target_coordinates or '').split()
        assert len(parts) == 2 and parts[0].startswith(ra) and parts[1].startswith(dec), \
            f'target_coordinates {pos.target_coordinates!r}'


@then(u'the saved positions have the coordinate parts {ra_h:d} {ra_m:d} {ra_s:g} "{dec_sign}" {dec_d:d} {dec_m:d} {dec_s:g}')
def saved_coordinate_parts(context, ra_h, ra_m, ra_s, dec_sign, dec_d, dec_m, dec_s):
    """Alle gespeicherten Zeilen haben die Koordinaten zerlegt in ra_h … dec_s."""
    db.session.expire_all()
    positions = ObservationRequestPosition.query.all()
    assert positions, 'No positions saved'
    expected = (ra_h, ra_m, ra_s, dec_sign, dec_d, dec_m, dec_s)
    for pos in positions:
        actual = (pos.ra_h, pos.ra_m, pos.ra_s, pos.dec_sign, pos.dec_d, pos.dec_m, pos.dec_s)
        assert actual == expected, f'coordinate parts {actual!r}, expected {expected!r}'


@when(u'only the coordinate parts {ra_h:d} {ra_m:d} {ra_s:g} "{dec_sign}" {dec_d:d} {dec_m:d} {dec_s:g} remain in the database')
def keep_only_coordinate_parts(context, ra_h, ra_m, ra_s, dec_sign, dec_d, dec_m, dec_s):
    """ra_h … dec_s aller Positionen setzen, target_coordinates und ra_deg/dec_deg leeren.

    So sieht die Position aus wie eine ältere, noch nicht migrierte, und das Formular
    kann die Koordinaten nur aus den zerlegten Spalten anzeigen.
    """
    db.session.expire_all()
    for pos in ObservationRequestPosition.query.all():
        pos.target_coordinates = ''
        pos.ra_deg = pos.dec_deg = None
        pos.ra_h, pos.ra_m, pos.ra_s = ra_h, ra_m, ra_s
        pos.dec_sign, pos.dec_d, pos.dec_m, pos.dec_s = dec_sign, dec_d, dec_m, dec_s
    db.session.commit()


def _toggle(context):
    """Checkbox "Eigene Koordinaten" des ersten Blocks."""
    return _first_block(context).find_element(By.CSS_SELECTOR, '.coord-toggle')


@then(u'"Eigene Koordinaten" is checked')
def toggle_checked(context):
    """"Eigene Koordinaten" ist (nach dem Katalogabgleich) angehakt."""
    WebDriverWait(context.driver, 10).until(lambda _: _toggle(context).is_selected())


@then(u'"Eigene Koordinaten" is not checked')
def toggle_not_checked(context):
    """"Eigene Koordinaten" ist nicht angehakt."""
    assert not _toggle(context).is_selected(), '"Eigene Koordinaten" ist angehakt'


@when(u'I use the own coordinates RA "{ra}" and Dec "{dec}"')
def use_own_coordinates(context, ra, dec):
    """Haken setzen und RA "h:m:s" sowie Dec "±d:m:s" in die Felder tippen."""
    block = _first_block(context)
    if not _toggle(context).is_selected():
        _toggle(context).click()
    sign, dec = dec[0], dec[1:]
    for selector, value in zip(('.ra-h', '.ra-m', '.ra-s'), ra.split(':')):
        field = block.find_element(By.CSS_SELECTOR, selector)
        field.clear()
        field.send_keys(value)
    from selenium.webdriver.support.ui import Select
    Select(block.find_element(By.CSS_SELECTOR, '.dec-sign')).select_by_value(sign)
    for selector, value in zip(('.dec-d', '.dec-m', '.dec-s'), dec.split(':')):
        field = block.find_element(By.CSS_SELECTOR, selector)
        field.clear()
        field.send_keys(value)


@then(u'the coordinate fields are empty')
def coordinate_fields_empty(context):
    """RA- und Dec-Felder des ersten Blocks sind leer."""
    block = _first_block(context)
    WebDriverWait(context.driver, 10).until(lambda _: all(
        block.find_element(By.CSS_SELECTOR, sel).get_attribute('value') == ''
        for sel in ('.ra-h', '.ra-m', '.ra-s', '.dec-d', '.dec-m', '.dec-s')))


def _saved_positions():
    """Alle gespeicherten Positionen frisch aus der Datenbank; mindestens eine."""
    db.session.expire_all()
    positions = ObservationRequestPosition.query.all()
    assert positions, 'No positions saved'
    return positions


@then(u'the saved positions have the coordinate source "{source}" and the catalogue coordinates of "{name}"')
def saved_catalogue_coordinates(context, source, name):
    """Alle Zeilen haben die Herkunft und exakt die Grad-Werte des Katalogeintrags."""
    entry = Catalogue.query.filter_by(name=name).one()
    for pos in _saved_positions():
        assert pos.coordinate_source == source, f'coordinate_source {pos.coordinate_source!r}'
        assert (pos.ra_deg, pos.dec_deg) == (entry.ra, entry.dec), \
            f'ra_deg/dec_deg {pos.ra_deg!r}/{pos.dec_deg!r}, Katalog {entry.ra!r}/{entry.dec!r}'


@then(u'the saved positions have the coordinate source "{source}" and the coordinates {ra:g} and {dec:g}')
def saved_degree_coordinates(context, source, ra, dec):
    """Alle Zeilen haben die Herkunft und diese Grad-Werte (auf 1e-9 genau)."""
    for pos in _saved_positions():
        assert pos.coordinate_source == source, f'coordinate_source {pos.coordinate_source!r}'
        assert abs(pos.ra_deg - ra) < 1e-9 and abs(pos.dec_deg - dec) < 1e-9, \
            f'ra_deg/dec_deg {pos.ra_deg!r}/{pos.dec_deg!r}'


@then(u'the saved positions have the coordinate source "{source}" and coordinates starting with "{ra}" and "{dec}"')
def saved_source_and_coordinates(context, source, ra, dec):
    """Alle Zeilen haben die Herkunft; target_coordinates beginnen mit RA und Dec."""
    for pos in _saved_positions():
        assert pos.coordinate_source == source, f'coordinate_source {pos.coordinate_source!r}'
    saved_coordinates(context, ra, dec)


@when(u'I check "Eigene Koordinaten" without changing the coordinates')
def check_own_coordinates(context):
    """Haken "Eigene Koordinaten" setzen, nachdem der Katalog die Felder gefüllt hat."""
    coordinate_fields_filled = lambda _: _first_block(context).find_element(  # noqa: E731
        By.CSS_SELECTOR, '.ra-h').get_attribute('value') != ''
    WebDriverWait(context.driver, 10).until(coordinate_fields_filled)
    if not _toggle(context).is_selected():
        _toggle(context).click()


@when(u'I open the saved Antrag in the order view')
def open_order_view(context):
    """Ansicht des Antrags öffnen, dessen Bearbeitungsseite gerade angezeigt wird."""
    match = re.search(r'/orders/(\d+)/edit', context.driver.current_url)
    assert match, f'Keine Bearbeitungsseite: {context.driver.current_url}'
    context.driver.get(f"http://localhost:{webserver_port}/orders/{match.group(1)}/positions")


@then(u'the order view shows the object "{label}"')
def order_view_shows_object(context, label):
    """Eine Zelle der Positionstabelle enthält genau diesen Objektnamen."""
    cells = [td.text.strip() for td in context.driver.find_elements(By.CSS_SELECTOR, 'table td')]
    assert label in cells, f'"{label}" nicht in {cells}'


@then(u'the order view shows "{text}"')
def order_view_shows(context, text):
    """Die Ansicht des Antrags enthält den Text."""
    assert text in context.driver.find_element(By.TAG_NAME, 'body').text, f'"{text}" nicht gefunden'


@then(u'the saved positions have the object name "{target}"')
def saved_object_name(context, target):
    """Alle Zeilen speichern genau diesen Objektnamen, also ohne angehängtes "(*)"."""
    for pos in _saved_positions():
        assert pos.target == target, f'target {pos.target!r}'



@then(u'the object field shows "{value}"')
def object_field_shows(context, value):
    """Das Objektfeld des ersten Blocks enthält genau diesen Text (z. B. "M 1 (*)")."""
    field = lambda: _first_block(context).find_element(By.CSS_SELECTOR, '.target_input')  # noqa: E731
    try:
        WebDriverWait(context.driver, 10).until(lambda _: field().get_attribute('value') == value)
    except Exception:
        raise AssertionError(f'Objektfeld {field().get_attribute("value")!r}, erwartet {value!r}')


def _blocks(context):
    """Alle Positionsblöcke des Formulars in Anzeigereihenfolge."""
    return context.driver.find_elements(By.CSS_SELECTOR, '#positions-root .position-block')


@when(u'I copy the first block')
def copy_first_block(context):
    """Ersten Block aktivieren (Fokus) und mit "Aktiven Block kopieren" verdoppeln."""
    count = len(_blocks(context))
    context.driver.execute_script('arguments[0].focus()', _first_block(context))
    context.driver.find_element(By.ID, 'copy-active').click()
    WebDriverWait(context.driver, 5).until(lambda _: len(_blocks(context)) == count + 1)


@then(u'every block shows the visibility "{text}"')
def every_block_shows_visibility(context, text):
    """Der Zeitraum über 30° jedes Blocks enthält den Text."""
    WebDriverWait(context.driver, 15).until(lambda _: all(
        text in block.find_element(By.CSS_SELECTOR, '.target-visibility').text
        for block in _blocks(context)))


@when(u'I move the first block down and up while watching the visibility')
def move_block_watching_visibility(context):
    """Ersten Block nach unten und wieder nach oben schieben; Änderungen der Anzeige zählen.

    Ein MutationObserver im Browser zählt jede Änderung an den Elementen
    .target-visibility, auch kurzzeitige ("wird berechnet …"). Gewartet wird länger
    als die Verzögerung in target-visibility.js (400 ms) plus Antwortzeit.
    """
    context.driver.execute_script("""
        window.visibilityChanges = 0;
        const observer = new MutationObserver(records => { window.visibilityChanges += records.length; });
        document.querySelectorAll('.target-visibility').forEach(el =>
            observer.observe(el, { childList: true, subtree: true, characterData: true }));
    """)
    context.driver.execute_script('arguments[0].focus()', _first_block(context))
    context.driver.find_element(By.ID, 'move-down').click()
    context.driver.find_element(By.ID, 'move-up').click()
    time.sleep(1.5)  # auf ein ausbleibendes Ereignis lässt sich nicht warten


@then(u'the visibility did not change')
def visibility_unchanged(context):
    """Seit dem Verschieben wurde keine Sichtbarkeitsanzeige neu geschrieben."""
    changes = context.driver.execute_script('return window.visibilityChanges')
    assert changes == 0, f'{changes} Änderungen an der Sichtbarkeitsanzeige'


# Beobachtet ab DOMContentLoaded Höhe und Ergebnisse der Elemente .target-visibility
_WATCH_VISIBILITY_ON_LOAD = """
window.visibilityHeights = []; window.visibilityResults = 0;
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.target-visibility').forEach(el => {
    // Eine schnelle Antwort kann schon vor DOMContentLoaded angezeigt sein
    if (el.dataset.shownQuery) window.visibilityResults += 1;
    new MutationObserver(records => {
      if (records.some(r => r.attributeName === 'data-shown-query')) window.visibilityResults += 1;
    }).observe(el, { attributes: true });
    (function measure() {
      const height = el.getBoundingClientRect().height;
      if (window.visibilityHeights.at(-1) !== height) window.visibilityHeights.push(height);
      requestAnimationFrame(measure);
    })();
  });
});
"""


@when(u'I reload the Antrag while watching the visibility')
def reload_watching_visibility(context):
    """Antrag neu laden; ab DOMContentLoaded Höhe und Ergebnisse der Anzeige festhalten."""
    script = context.driver.execute_cdp_cmd(
        'Page.addScriptToEvaluateOnNewDocument', {'source': _WATCH_VISIBILITY_ON_LOAD})
    try:
        context.driver.refresh()
        _first_block(context)
    finally:
        context.driver.execute_cdp_cmd(
            'Page.removeScriptToEvaluateOnNewDocument', {'identifier': script['identifier']})


@then(u'the visibility kept its height and was computed once')
def visibility_kept_height(context):
    """Die Anzeige hatte von Anfang an ihre endgültige Höhe und rechnete nur einmal."""
    time.sleep(1)  # länger als die Verzögerung in target-visibility.js (400 ms)
    heights = context.driver.execute_script('return window.visibilityHeights')
    results = context.driver.execute_script('return window.visibilityResults')
    assert len(heights) == 1 and heights[0] > 0, f'Höhen der Anzeige: {heights}'
    assert results == 1, f'{results} Ergebnisse statt einem'

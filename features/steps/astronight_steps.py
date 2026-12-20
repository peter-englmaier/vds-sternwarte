# astronight_steps.py
# Browser-Schritte (Selenium) für die Anzeige der astronomischen Nacht im Antragsformular.

from behave import when, then
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from features.environment import webserver_port
from features.steps.antrag_steps import resolve_date
from webapp.model.db import Observatory


@when(u'I login in the browser as "{email}" with password "{password}"')
def browser_login(context, email, password):
    """Im Browser über die Login-Seite anmelden."""
    d = context.driver
    d.delete_all_cookies()
    d.get(f"http://localhost:{webserver_port}/login")
    d.find_element(By.ID, 'email').send_keys(email)
    d.find_element(By.ID, 'password').send_keys(password)
    d.find_element(By.ID, 'submit').click()
    d.find_element(By.LINK_TEXT, 'Abmelden')


@when(u'I open a new Antrag in the browser')
def browser_open_new_antrag(context):
    """Formular für einen neuen Antrag über die Antragsliste öffnen."""
    d = context.driver
    d.get(f"http://localhost:{webserver_port}/orders")
    d.find_element(By.CSS_SELECTOR, 'button[name="action"][value="create_order"]').click()
    d.find_element(By.ID, 'astro-night')


@when(u'I choose the observatory "{name}" and the date "{value}" in the browser')
def browser_choose_observatory_and_date(context, name, value):
    """Datum und Observatorium so setzen, wie Kalender und Auswahlfeld es tun."""
    obs = Observatory.query.filter_by(name=name).first()
    assert obs is not None, f'Observatory "{name}" not found'
    context.driver.execute_script(
        """
        const date = document.getElementById('request_date') || document.querySelector('input[name="head-request_date"]');
        date.value = arguments[0];
        const select = document.getElementById('observatory_select');
        select.value = arguments[1];
        select.dispatchEvent(new Event('change', { bubbles: true }));
        """,
        resolve_date(value), str(obs.id),
    )


def _wait_for_text(context, element_id, expected):
    """Warten, bis das Element den Text enthält, und ihn zurückgeben."""
    WebDriverWait(context.driver, 10).until(
        EC.text_to_be_present_in_element((By.ID, element_id), expected))
    return context.driver.find_element(By.ID, element_id).text


@then(u'the astronomical night is shown with a duration')
def astro_night_shown(context):
    """Die Zeile der astronomischen Nacht zeigt Zeitraum und Dauer."""
    text = _wait_for_text(context, 'astro-night-text', 'Dauer')
    warning = context.driver.find_element(By.ID, 'astro-night-warning')
    assert not warning.is_displayed(), f'Unexpected warning: {warning.text}'
    assert ' bis ' in text, f'Unexpected text: {text}'


@then(u'the astronomical night shows a warning about the coordinates of "{site}"')
def astro_night_warning(context, site):
    """Statt der astronomischen Nacht erscheint die Warnung zum Standort."""
    warning = _wait_for_text(context, 'astro-night-warning', 'Koordinaten')
    assert site in warning, f'Site "{site}" not named in warning: {warning}'
    assert context.driver.find_element(By.ID, 'astro-night-warning').is_displayed()
    assert 'nicht berechenbar' in context.driver.find_element(By.ID, 'astro-night-text').text

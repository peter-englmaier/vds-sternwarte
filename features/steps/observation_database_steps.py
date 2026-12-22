# observation_database_steps.py
# Schritte für die Beobachtungsdatenbank (/observationlist_complete, Test-Client).
# Rückmeldung abschließen und Antragsliste kommen aus feedback_complete_steps.py und
# poweruser_cancel_feedback_steps.py.

from behave import given, when, then
from flask import url_for

from webapp import db
from webapp.model.db import ObservationRequest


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


@when(u'I open the observation database')
def open_database(context):
    """Beobachtungsdatenbank ohne Filter aufrufen (neuester Monat mit Einträgen)."""
    _open(context)


@when(u'I search the observation database for "{text}"')
def search_database(context, text):
    """Beobachtungsdatenbank mit Suchtext aufrufen."""
    _open(context, q=text)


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

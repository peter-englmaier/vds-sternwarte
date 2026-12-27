# antrag_remark_length_steps.py
# Schritte für die Längenprüfung der Anmerkungen (neuer und gespeicherter Antrag, Test-Client).

import re

from behave import when, then

from features.steps.antrag_steps import resolve_date
from webapp import db
from webapp.model.db import Observatory, ObservationRequest


def _post(context, url, length):
    """Antrag ohne Aufnahmezeilen mit einer Anmerkung aus ``length`` Zeichen speichern."""
    context.remark = 'x' * length
    context.response = context.client.post(url, data={
        'action': 'save_order',
        'head-request_date': resolve_date('today+30'),
        'head-requester_name': 'Joe Tester',
        'head-observatory_name': str(Observatory.query.first().id),
        'head-poweruser_name': '',
        'head-request_type': 'B',
        'head-remark': context.remark,
    })


@when(u'I save a new Antrag with a remark of {length:d} characters')
def save_new(context, length):
    """Neuen Antrag speichern; bei Erfolg die ID aus der Weiterleitung merken."""
    _post(context, '/actionhandler', length)
    match = re.search(r'/orders/(\d+)/edit', context.response.headers.get('Location', ''))
    if match:
        context.last_order_id = int(match.group(1))


@when(u'I change the remark of the last Antrag to {length:d} characters')
def change_remark(context, length):
    """Anmerkung des gespeicherten Antrags über die Bearbeiten-Seite ändern."""
    _post(context, f'/orders/{context.last_order_id}/edit', length)


@then(u'the Antrag form is shown again with the hint that {length:d} characters are too long')
def shown_again(context, length):
    """Formular mit Hinweis und dem eingegebenen Text, keine Weiterleitung."""
    assert context.response.status_code == 200, context.response.status_code
    page = context.response.get_data(as_text=True)
    assert f'mit {length} Zeichen zu lang' in page, 'Hinweis auf die Länge fehlt'
    assert context.remark in page, 'Eingegebene Anmerkung ging verloren'


@then(u'the last Antrag has a remark of {length:d} characters')
def remark_length(context, length):
    """Länge der gespeicherten Anmerkung."""
    db.session.expire_all()
    remark = db.session.get(ObservationRequest, context.last_order_id).remark
    assert len(remark) == length, len(remark)

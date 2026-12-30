# orders_list_steps.py
# Schritte für die Abschnitte von Antragsliste und Archiv und die Leseansicht einer Rückmeldung (Test-Client).
# Antragsliste, Zuweisung und Abschließen kommen aus poweruser_cancel_feedback_steps.py und
# feedback_complete_steps.py.

import re

from behave import given, then

from webapp import db
from webapp.model.db import ObservationRequest
from webapp.orders.constants import ORDER_STATUS_CHOICES


def _feedback_id(context):
    """ID der Rückmeldung zum zuletzt angelegten Antrag."""
    db.session.expire_all()
    return ObservationRequest.query.filter_by(source_request_id=context.last_order_id).one().id


def _sections(context):
    """Überschriften der Abschnitte, in denen der letzte Antrag steht."""
    page = context.response.get_data(as_text=True)
    sections = re.findall(r'<section class="order-group.*?</section>', page, re.S)
    link = f'/orders/{context.last_order_id}/positions"'
    return [re.search(r'<h4>(.*?) <span', section)[1] for section in sections if link in section]


@given(u'the last Antrag has the status "{label}"')
def set_status(context, label):
    """Status des zuletzt angelegten Antrags setzen (Beschriftung wie in der Oberfläche)."""
    order = db.session.get(ObservationRequest, context.last_order_id)
    order.status = {text: value for value, text in ORDER_STATUS_CHOICES}[label]
    db.session.commit()


@then(u'the orders list shows the last Antrag only in the section "{title}"')
def in_section(context, title):
    """Der Antrag steht genau in diesem Abschnitt."""
    assert _sections(context) == [title], _sections(context)


@then(u'the orders list shows the last Antrag in no section')
def in_no_section(context):
    """Der Antrag steht in keinem Abschnitt der Anträge."""
    assert _sections(context) == [], _sections(context)


@then(u'the orders list links the feedback of the last Antrag')
def links_feedback(context):
    """Die Rückmeldung und in der Spalte „Antrag“ der Antrag selbst sind verlinkt."""
    page = context.response.get_data(as_text=True)
    assert f'/feedback/{_feedback_id(context)}"' in page
    assert f'title="Antrag #{context.last_order_id} anzeigen"' in page, 'Spalte „Antrag“ ohne Link'


@then(u'the orders list offers to copy the last Antrag')
def list_offers_copy(context):
    """Die Antragsliste verlinkt die Kopierseite des Antrags, und sie lässt sich öffnen."""
    url = f'/orders/{context.last_order_id}/copy'
    assert f'href="{url}"' in context.response.get_data(as_text=True), f'{url} fehlt'
    assert context.client.get(url).status_code == 200


def _read_view(context):
    """HTML der Leseansicht der Rückmeldung."""
    response = context.client.get(f'/orders/{_feedback_id(context)}/positions')
    assert response.status_code == 200, response.status_code
    return response.get_data(as_text=True)


@then(u'the read view of the feedback shows "{text}" and links the last Antrag')
def read_view_shows(context, text):
    """Text und Link zum Originalantrag stehen in der Leseansicht; kopieren lässt sich nur der Antrag."""
    page = _read_view(context)
    assert text in page, f'{text!r} fehlt'
    assert f'>Antrag #{context.last_order_id}</a>' in page, 'Link zum Antrag fehlt'
    assert 'Als neuen Antrag kopieren' not in page


@then(u'the read view of the feedback links the form "{form}"')
def read_view_links_form(context, form):
    """„Bearbeiten“ führt zum Ausfüllen (``fill``) oder Korrigieren (``edit``)."""
    url = f'/feedback/{_feedback_id(context)}' + {'fill': '', 'edit': '/edit'}[form]
    assert f'href="{url}">Bearbeiten' in _read_view(context), f'{url} fehlt'


@then(u'the observation database links the read view of the feedback')
def database_links_read_view(context):
    """Die Beobachtungsdatenbank verlinkt die Leseansicht der Rückmeldung."""
    assert f'/orders/{_feedback_id(context)}/positions"' in context.page


def _archive_entries(context):
    """Stehen Antrag und Beobachtung im Archiv? Je Abschnitt an der ID in „anzeigen“ erkannt."""
    page = context.response.get_data(as_text=True)
    feedback = ObservationRequest.query.filter_by(source_request_id=context.last_order_id).first()

    def listed(section, entry_id, label):
        """Enthält der Abschnitt den Knopf „… anzeigen“ für diese ID?"""
        html = re.search(rf'<section class="{section}.*?</section>', page, re.S)[0]
        return re.search(rf'/orders/{entry_id}/positions"[^>]*title="{label}"', html) is not None

    return (
        listed('archive-orders', context.last_order_id, 'Antrag anzeigen'),
        feedback is not None and listed('archive-observations', feedback.id, 'Beobachtung anzeigen'),
    )


@then(u'the archive lists the last Antrag and its observation')
def archive_lists_both(context):
    """Beide stehen in ihrem Abschnitt."""
    assert _archive_entries(context) == (True, True), _archive_entries(context)


@then(u'the archive lists the last Antrag and not its observation')
def archive_lists_order(context):
    """Nur der Antrag steht im Archiv."""
    assert _archive_entries(context) == (True, False), _archive_entries(context)


@then(u'the archive lists neither the last Antrag nor its observation')
def archive_lists_none(context):
    """Beide fehlen im Archiv."""
    assert _archive_entries(context) == (False, False), _archive_entries(context)


@then(u'the archive offers to correct the observation')
def archive_offers_correction(context):
    """Das Archiv verlinkt das Korrekturformular, und es lässt sich öffnen."""
    url = f'/feedback/{_feedback_id(context)}/edit'
    assert f'href="{url}"' in context.response.get_data(as_text=True), f'{url} fehlt im Archiv'
    assert context.client.get(url).status_code == 200


@then(u'the last Antrag can neither be edited nor deleted')
def not_editable(context):
    """Bearbeiten und Löschen sind gesperrt, auch bei direktem Aufruf; der Antrag bleibt."""
    order_id = context.last_order_id
    assert context.client.get(f'/orders/{order_id}/edit').status_code == 403
    assert context.client.post(f'/orders/{order_id}/delete_order').status_code == 403
    db.session.expire_all()
    assert db.session.get(ObservationRequest, order_id) is not None

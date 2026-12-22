# poweruser_cancel_feedback_steps.py
# Schritte für „Ausgefallen melden“ durch den PowerUser (Antragsliste /orders, Test-Client).
# Szenarien brauchen @db (siehe features/environment.py).

from behave import given, when, then

from webapp import db
from webapp.model.db import Group, ObservationRequest, User
from webapp.orders.constants import ORDER_STATUS_DOCUMENTED, ORDER_STATUS_PU_ASSIGNED


def _feedback_of_last_order(context):
    """Rückmeldung (Kopie) des zuletzt angelegten Antrags, None wenn es noch keine gibt."""
    db.session.expire_all()
    return ObservationRequest.query.filter_by(source_request_id=context.last_order_id).first()


@given(u'"{email}" is also in the group "{group}"')
def add_group(context, email, group):
    """Benutzer zusätzlich einer Gruppe zuordnen (z. B. PowerUser auch in user_group)."""
    user = User.query.filter_by(email=email).one()
    user.groups.append(Group.query.filter_by(name=group).one())
    db.session.commit()


@given(u'the last Antrag is assigned to the poweruser "{email}"')
def assign_poweruser(context, email):
    """PowerUser direkt eintragen und den Antrag auf „PU zugewiesen“ setzen."""
    order = db.session.get(ObservationRequest, context.last_order_id)
    order.request_poweruser_id = User.query.filter_by(email=email).one().id
    order.status = ORDER_STATUS_PU_ASSIGNED
    db.session.commit()


@when(u'I open the orders list')
def open_orders_list(context):
    """Antragsliste aufrufen; dabei entstehen fällige Rückmeldungen."""
    context.response = context.client.get('/orders')
    assert context.response.status_code == 200, context.response.status_code


def _offers_cancel(context):
    """Enthält die Antragsliste den Knopf „Ausgefallen melden“ für die Rückmeldung des letzten Antrags?"""
    feedback = _feedback_of_last_order(context)
    if feedback is None:
        return False
    return f'/feedback/{feedback.id}/cancel' in context.response.get_data(as_text=True)


@then(u'the orders list offers to report the last Antrag as failed')
def offers_cancel(context):
    """Der Knopf ist vorhanden."""
    assert _offers_cancel(context), 'Knopf „Ausgefallen melden“ fehlt'


@then(u'the orders list does not offer to report the last Antrag as failed')
def does_not_offer_cancel(context):
    """Der Knopf fehlt."""
    assert not _offers_cancel(context), 'Knopf „Ausgefallen melden“ ist vorhanden'


@when(u'I report the last Antrag as failed because of "{reason}"')
def report_failed(context, reason):
    """Ausfall mit Grund (weather, technical) und Bestätigung absenden."""
    feedback = _feedback_of_last_order(context)
    context.response = context.client.post(
        f'/feedback/{feedback.id}/cancel',
        data={'reason': reason, 'confirm_cancellation': 'yes'},
    )
    assert context.response.status_code == 302, context.response.status_code


@then(u'the feedback of the last Antrag is documented as "{note}"')
def feedback_documented(context, note):
    """Rückmeldung abgeschlossen, Ausfallgrund in den Abweichungen."""
    feedback = _feedback_of_last_order(context)
    assert feedback.status == ORDER_STATUS_DOCUMENTED, feedback.status
    assert note in (feedback.deviations or ''), feedback.deviations

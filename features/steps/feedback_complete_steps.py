# feedback_complete_steps.py
# Schritte für das Abschließen einer Beobachtungsrückmeldung durch den Antragsteller (Test-Client).
# Antragsliste und PowerUser-Zuweisung kommen aus poweruser_cancel_feedback_steps.py.

from behave import when, then

from webapp import db
from webapp.model.db import ObservationRequest
from webapp.orders.constants import ORDER_STATUS_DOCUMENTED


def _feedback(context):
    """Rückmeldung (Kopie) des zuletzt angelegten Antrags, frisch aus der Datenbank."""
    db.session.expire_all()
    feedback = ObservationRequest.query.filter_by(source_request_id=context.last_order_id).first()
    assert feedback is not None, 'Zum letzten Antrag gibt es keine Rückmeldung'
    return feedback


@when(u'I complete the feedback of the last Antrag with:')
def complete_feedback(context):
    """Rückmeldung unverändert übernehmen, Felder der ersten Zeile aus der Tabelle setzen und abschließen.

    Die Zeilenfelder werden so gesendet, wie edit-pos.js sie beim Absenden zusammenstellt
    (positions-<n>-<feld>, mit block_no und row_in_block).
    """
    feedback = _feedback(context)
    data = {'action': 'complete', 'confirm': 'y'}
    for index, position in enumerate(feedback.positions):
        prefix = f'positions-{index}-'
        data.update({
            prefix + 'telescope_id': position.telescope_id,
            prefix + 'target': position.target,
            prefix + 'exposure_count': position.exposure_count,
            prefix + 'exposure_time': position.exposure_time,
            prefix + 'block_no': position.block_no or 1,
            prefix + 'row_in_block': position.row_in_block or index + 1,
        })
        if position.filterset_id:
            data[prefix + 'filterset_id'] = position.filterset_id
    for name, value in context.table[0].as_dict().items():
        data[f'positions-0-{name}'] = value

    context.response = context.client.post(f'/feedback/{feedback.id}', data=data)
    assert context.response.status_code == 302, (
        f'Abschließen ergab {context.response.status_code} statt Weiterleitung')


@then(u'the feedback of the last Antrag is completed')
def feedback_completed(context):
    """Rückmeldung ist dokumentiert und hat einen Abschlusszeitpunkt."""
    feedback = _feedback(context)
    assert feedback.status == ORDER_STATUS_DOCUMENTED, feedback.status
    assert feedback.completed_at is not None


@then(u'the first row of the feedback has "{name}" "{value}"')
def first_row_has(context, name, value):
    """Gespeicherter Wert einer Spalte der ersten Aufnahmezeile (als Text verglichen)."""
    position = _feedback(context).positions[0]
    actual = getattr(position, name)
    assert str(actual) == value, f'{name} ist {actual!r}, erwartet {value!r}'

# calendar_popup_steps.py
# Steps for the calendar day popup (/orders/calendar_day).
# Scenarios must be tagged @db (see features/environment.py).

import re
from datetime import date

from behave import when, then

from antrag_steps import resolve_date
from webapp import db


@when(u'the last Antrag has the poweruser "{email}" and the objects "{objects}"')
def last_antrag_has_poweruser_and_objects(context, email, objects):
    from webapp.model.db import ObservationRequest, ObservationRequestPosition, Telescope, User
    order = db.session.get(ObservationRequest, context.last_order_id)
    order.request_poweruser_id = User.query.filter_by(email=email).one().id
    for position in list(order.positions):
        db.session.delete(position)
    telescope = Telescope.query.first()
    telescope_id = telescope.id if telescope else 1
    for row_no, target in enumerate(objects.split(','), start=1):
        order.positions.append(ObservationRequestPosition(
            row_no=row_no, telescope_id=telescope_id, target=target.strip()))
    db.session.commit()


def _open_details(context, day, **params):
    context.response = context.client.get(
        '/orders/calendar_day', query_string={'day': resolve_date(day), **params},
        headers={'HX-Request': 'true'})
    context.details_html = context.response.data.decode()


@when(u'I open the calendar details of "{day}"')
def open_details(context, day):
    _open_details(context, day)


@when(u'I open the calendar details of "{day}" for all observatories')
def open_details_all(context, day):
    _open_details(context, day, observatory_id=0)


@then(u'the calendar details show "{text}"')
def details_show(context, text):
    assert context.response.status_code == 200, \
        f'calendar_day returned {context.response.status_code}'
    # Label and value are in separate tags; compare the visible text
    visible = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', context.details_html))
    visible = re.sub(r'\s+([:,])', r'\1', visible)
    assert text in visible, f'"{text}" not found in the details: {visible}'


@then(u'the calendar details request is rejected')
def details_rejected(context):
    assert context.response.status_code == 400, \
        f'Expected 400, got {context.response.status_code}'


@when(u'I open the calendar for the month of "{value}"')
def open_calendar(context, value):
    day = date.fromisoformat(resolve_date(value))
    context.response = context.client.get(
        '/orders/show_calendar', query_string={'year': day.year, 'month': day.month},
        headers={'HX-Request': 'true'})
    assert context.response.status_code == 200
    context.calendar_html = context.response.data.decode()


@then(u'the calendar offers details for "{value}"')
def calendar_offers_details(context, value):
    expected = f'day={resolve_date(value)}'
    assert expected in context.calendar_html, f'No popup request for {expected}'


@then(u'the calendar offers details for exactly {count:d} day')
def calendar_offers_details_count(context, count):
    found = context.calendar_html.count('data-has-popup')
    assert found == count, f'{found} days offer details, expected {count}'

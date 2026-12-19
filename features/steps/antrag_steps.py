# antrag_steps.py
# Steps for testing Antrag (ObservationRequest) creation with in-memory database.
# Scenarios must be tagged @db (see features/environment.py).

from behave import given, when, then
from webapp import db
from webapp.model.db import Site, Observatory


def resolve_date(value):
    """Return an ISO date string; accepts 'today', 'today+N', 'today-N' or an ISO date.

    Fixed dates age out of the 3-day window of the orders list, so features
    should use relative dates.
    """
    import re
    from datetime import date, timedelta
    m = re.fullmatch(r'today(?:([+-])(\d+))?', value.strip())
    if not m:
        return value
    days = int(m.group(2) or 0) * (-1 if m.group(1) == '-' else 1)
    return (date.today() + timedelta(days=days)).isoformat()


def observatory_for(row):
    """Return the observatory named in the optional column 'observatory', else the first one."""
    name = row.get('observatory', '') if 'observatory' in row.headings else ''
    obs = Observatory.query.filter_by(name=name).first() if name else Observatory.query.first()
    assert obs is not None, f'Observatory "{name}" not found — add a "Given the following observatories exist:" step first'
    return obs


@given(u'the following observatories exist:')
def create_observatories_from_table(context):
    for row in context.table:
        site = Site.query.filter_by(name=row['site']).first()
        if site is None:
            # optionale Spalten longitude/latitude; sonst 0/0
            longitude = float(row['longitude']) if 'longitude' in row.headings else 0.0
            latitude = float(row['latitude']) if 'latitude' in row.headings else 0.0
            site = Site(name=row['site'], longitude=longitude, lattitude=latitude)
            db.session.add(site)
            db.session.flush()  # assign site.id before referencing it
        observatory = Observatory(name=row['name'], site_id=site.id)
        db.session.add(observatory)
    db.session.commit()


@when(u'I login as "{email}" with password "{password}"')
def login_as(context, email, password):
    response = context.client.post('/login', data={
        'email': email,
        'password': password,
        'submit': True,
    }, follow_redirects=True)
    assert b'Abmelden' in response.data, \
        f'Login failed for {email} — "Abmelden" not found in response'


@when(u'I create the following Antraege:')
def create_antraege_from_table(context):
    import re
    for row in context.table:
        obs = observatory_for(row)
        response = context.client.post('/actionhandler', data={
            'action': 'save_order',
            'head-request_date': resolve_date(row['date']),
            'head-observatory_name': str(obs.id),
            'head-poweruser_name': '',
            'head-request_type': row['type'],
            'head-remark': row.get('remark', ''),
        }, follow_redirects=False)
        # save_order redirects to the edit page (302) on success
        assert response.status_code == 302, \
            f'Expected redirect after save_order, got {response.status_code}:\n' \
            + response.data.decode(errors='replace')[:500]
        # Capture the order ID from the redirect Location header
        location = response.headers.get('Location', '')
        m = re.search(r'/orders/(\d+)/edit', location)
        if m:
            context.last_order_id = int(m.group(1))


@when(u'I create an Antrag without a date')
def create_antrag_without_date(context):
    obs = Observatory.query.first()
    assert obs is not None, 'No observatory found — add a "Given the following observatories exist:" step first'
    context.response = context.client.post('/actionhandler', data={
        'action': 'save_order',
        'head-request_date': '',
        'head-observatory_name': str(obs.id),
        'head-poweruser_name': '',
        'head-request_type': 'B',
        'head-remark': 'Antrag ohne Datum',
    }, follow_redirects=False)


@then(u'the Antrag form is shown again with a date hint')
def antrag_form_shown_with_hint(context):
    assert context.response.status_code == 200, \
        f'Expected the form again, got {context.response.status_code}'
    page = context.response.data.decode()
    assert 'Antrag für Teleskopzeit bearbeiten' in page, 'Antrag form not shown'
    assert 'alert alert-warning">' in page, 'No flashed date hint on the page'
    assert 'Antrag ohne Datum' in page, 'Entered remark was not kept'


@then(u'no Antrag was created')
def no_antrag_created(context):
    from webapp.model.db import ObservationRequest
    count = ObservationRequest.query.count()
    assert count == 0, f'Expected no Antrag, found {count}'


@then(u'the orders list contains:')
def orders_list_contains(context):
    response = context.client.get('/orders', follow_redirects=True)
    assert response.status_code == 200
    for row in context.table:
        name = row['name']
        assert name.encode() in response.data, \
            f'"{name}" not found in orders list'


@then(u'the observatory_reservation table contains:')
def observatory_reservation_contains(context):
    from webapp.model.db import ObservatoryReservation
    from datetime import date, datetime
    for row in context.table:
        expected_date = date.fromisoformat(resolve_date(row['date']))
        # The date column stores a date object (via date_sanitize).
        # Cast both sides to string in ISO format for a reliable SQLite comparison.
        reservation = ObservatoryReservation.query.filter(
            db.cast(ObservatoryReservation.date, db.String).like(f'{expected_date}%')
        ).first()
        assert reservation is not None, \
            f'No reservation found for date {expected_date} in observatory_reservation table'


@then(u'the observatory_reservation table has these reservations per observatory:')
def observatory_reservation_count(context):
    """Compare the number of reservations of each observatory on a date."""
    from webapp.model.db import ObservatoryReservation
    from datetime import date
    for row in context.table:
        obs = observatory_for(row)
        expected_date = date.fromisoformat(resolve_date(row['date']))
        count = ObservatoryReservation.query.filter(
            ObservatoryReservation.observatory_id == obs.id,
            db.cast(ObservatoryReservation.date, db.String).like(f'{expected_date}%'),
        ).count()
        assert count == int(row['count']), \
            f'{obs.name}, {expected_date}: expected {row["count"]} reservation(s), found {count}'


@when(u'I open the form for a new Antrag')
def open_new_antrag_form(context):
    context.response = context.client.post('/actionhandler', data={
        'action': 'create_order',
    }, follow_redirects=False)


@then(u'the new Antrag form shows head and positions')
def new_antrag_form_shows_head_and_positions(context):
    assert context.response.status_code == 200, \
        f'Expected the form, got {context.response.status_code}'
    page = context.response.data.decode()
    assert 'Antrag für Teleskopzeit bearbeiten' in page, 'New Antrag form not shown'
    assert 'name="head-request_date"' in page, 'Head fields missing'
    assert 'positions-0-exposure_count' in page, 'Position fields missing'
    assert 'value="submit_new_order"' in page, 'Submit button for new orders missing'


@when(u'I reopen the last created Antrag, set the date to "{value}" and submit it')
def reopen_and_submit_with_date(context, value):
    obs = Observatory.query.first()
    order_id = context.last_order_id
    # open the saved draft like the browser does
    page = context.client.get(f'/orders/{order_id}/edit')
    assert page.status_code == 200, f'Edit page returned {page.status_code}'
    context.response = context.client.post(f'/orders/{order_id}/edit', data={
        'action': 'submit_order',
        'head-request_date': resolve_date(value),
        'head-requester_name': 'Joe Tester',
        'head-observatory_name': str(obs.id),
        'head-poweruser_name': '',
        'head-request_type': 'B',
        'head-remark': 'Nur gespeichert',
    }, follow_redirects=True)


@then(u'the last Antrag was not submitted')
def last_antrag_not_submitted(context):
    from webapp.model.db import ObservationRequest
    from webapp.orders.constants import ORDER_STATUS_CREATED
    db.session.expire_all()
    order = ObservationRequest.query.get(context.last_order_id)
    assert order.status == ORDER_STATUS_CREATED, \
        f'Antrag was submitted (status {order.status}) although its date is in the past'


@then(u'the last Antrag still has the date "{value}"')
def last_antrag_has_date(context, value):
    from datetime import date
    from webapp.model.db import ObservationRequest
    db.session.expire_all()
    order = ObservationRequest.query.get(context.last_order_id)
    expected = date.fromisoformat(resolve_date(value))
    assert order.request_date.date() == expected, \
        f'Antrag date is {order.request_date.date()}, expected {expected}'

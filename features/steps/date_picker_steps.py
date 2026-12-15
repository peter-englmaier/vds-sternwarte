# date_picker_steps.py
# Steps for the date picker (/orders/show_calendar?picker=1).
# Scenarios must be tagged @db (see features/environment.py).

import re
from datetime import date

from behave import when, then

from antrag_steps import resolve_date

MONTH_NAMES = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
               "August", "September", "Oktober", "November", "Dezember"]

# Marker the picker puts on the cell of the selected date
HIGHLIGHT = 'data-selected="true"'


def _open_picker(context, **params):
    query = {'picker': 'True', 'target_id': 'head-request_date',
             'display_id': 'selected_date_display', **params}
    # HX-Request: the browser asks for the fragment shown in the modal
    context.response = context.client.get('/orders/show_calendar', query_string=query,
                                          headers={'HX-Request': 'true'})
    assert context.response.status_code == 200, \
        f'show_calendar returned {context.response.status_code}'
    context.picker_html = context.response.data.decode()


@when(u'I open the date picker with the selected date "{value}"')
def open_picker_with_selected(context, value):
    _open_picker(context, selected=resolve_date(value))


@when(u'I open the date picker without a selected date')
def open_picker_without_selected(context):
    _open_picker(context)


@when(u'I open the date picker for the month of "{month_of}" with the selected date "{value}"')
def open_picker_for_month(context, month_of, value):
    target = date.fromisoformat(resolve_date(month_of))
    _open_picker(context, selected=resolve_date(value), year=target.year, month=target.month)


@then(u'the date picker shows the month of "{value}"')
def picker_shows_month(context, value):
    day = date.fromisoformat(resolve_date(value))
    expected = f'{MONTH_NAMES[day.month - 1]} {day.year}'
    m = re.search(r'<h2>(.*?)</h2>', context.picker_html)
    assert m, 'No month heading in the date picker'
    assert m.group(1) == expected, f'Date picker shows "{m.group(1)}", expected "{expected}"'


@then(u'the date "{value}" is highlighted in the date picker')
def picker_highlights_date(context, value):
    day = date.fromisoformat(resolve_date(value))
    cells = re.findall(r'<td[^>]*%s[^>]*>' % re.escape(HIGHLIGHT), context.picker_html)
    assert cells, f'No highlighted day in the date picker (looked for {HIGHLIGHT})'
    assert any(f'data-day="{day.day}"' in c and f'data-month="{day.month}"' in c
               and f'data-year="{day.year}"' in c for c in cells), \
        f'{day} is not the highlighted day; highlighted cells: {cells}'


@then(u'the date "{value}" is not highlighted in the date picker')
def picker_does_not_highlight_date(context, value):
    assert HIGHLIGHT not in context.picker_html, \
        f'A day is highlighted in the date picker although {value} is not in the shown month'


@then(u'exactly one day is highlighted in the date picker')
def picker_highlights_one_day(context):
    count = context.picker_html.count(HIGHLIGHT)
    assert count == 1, f'{count} days are highlighted in the date picker, expected 1'


@then(u'no day is highlighted in the date picker')
def picker_highlights_no_day(context):
    count = context.picker_html.count(HIGHLIGHT)
    assert count == 0, f'{count} days are highlighted in the date picker, expected none'

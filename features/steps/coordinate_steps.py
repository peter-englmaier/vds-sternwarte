# coordinate_steps.py
# Schritte für die Herkunft der Koordinaten (webapp/orders/coordinates.py).
# Ohne Browser und ohne Datenbank: der Katalogeintrag ist ein einfaches Objekt.

from types import SimpleNamespace

from behave import given, when, then

from webapp.orders.coordinates import format_coordinates, format_dec, format_ra, resolve_coordinates

# Katalogeinträge der Szenarien, ra/dec in Grad wie in der Tabelle catalogue
CATALOGUE = {
    'M 1': SimpleNamespace(ra=83.63321, dec=22.01447),
    'none': None,
}


@given(u'the catalogue entry is "{name}"')
def catalogue_entry_is(context, name):
    """Katalogeintrag des Objektnamens festlegen; "none" für kein Treffer."""
    context.catalogue_entry = CATALOGUE[name]


@when(u'the position is saved with the coordinates "{entered}"')
def saved_with_coordinates(context, entered):
    """Koordinaten und Herkunft wie beim Speichern bestimmen."""
    context.result = resolve_coordinates(entered, context.catalogue_entry)


@when(u'the position is saved with the coordinates ""')
def saved_without_coordinates(context):
    """Ohne eingegebene Koordinaten speichern (leere Tabellenzelle)."""
    context.result = resolve_coordinates('', context.catalogue_entry)


@when(u'the position is saved with the coordinates the catalogue endpoint delivers')
def saved_with_endpoint_coordinates(context):
    """Die Texte verwenden, die /orders/catalogue_search für den Eintrag liefert."""
    entry = context.catalogue_entry
    context.result = resolve_coordinates(f"{format_ra(entry.ra)} {format_dec(entry.dec)}", entry)


def _check_result(context, stored, source):
    """Gespeicherte Koordinaten (als Text) und Herkunft prüfen; "none" heißt NULL."""
    ra_deg, dec_deg, actual_source = context.result
    assert format_coordinates(ra_deg, dec_deg) == stored, \
        f'gespeichert {format_coordinates(ra_deg, dec_deg)!r}, erwartet {stored!r}'
    assert actual_source == (None if source == 'none' else source), \
        f'Herkunft {actual_source!r}, erwartet {source!r}'


@then(u'the stored coordinates are "{stored}" with the source "{source}"')
def stored_coordinates_are(context, stored, source):
    """Koordinaten und Herkunft des Ergebnisses prüfen."""
    _check_result(context, stored, source)


@then(u'the stored coordinates are "" with the source "{source}"')
def stored_no_coordinates(context, source):
    """Ohne gespeicherte Koordinaten (leere Tabellenzelle)."""
    _check_result(context, '', source)


@then(u'the stored source is "{source}"')
def stored_source_is(context, source):
    """Nur die Herkunft prüfen."""
    assert context.result[2] == source, f'Herkunft {context.result[2]!r}, erwartet {source!r}'


@then(u'{ra_deg:g} and {dec_deg:g} degrees are shown as "{text}"')
def degrees_shown_as(context, ra_deg, dec_deg, text):
    """Formatierung von Grad-Werten prüfen."""
    assert format_coordinates(ra_deg, dec_deg) == text, \
        f'{format_coordinates(ra_deg, dec_deg)!r}, erwartet {text!r}'

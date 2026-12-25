# Koordinaten der Aufnahmezeilen in die Spalten ra_deg, dec_deg und coordinate_source übernehmen
#
#   python -m datamigrations coordinates_to_deg                          # Probelauf
#   python -m datamigrations coordinates_to_deg --write                  # übernehmen
#   python -m datamigrations coordinates_to_deg --fill-from-catalogue    # auch Zeilen ohne
#                                                                        # Koordinaten aus dem Katalog
#
# Bearbeitet werden nur Zeilen (Anträge und Rückmeldungen), bei denen ra_deg oder dec_deg
# fehlt. Quelle sind die alten Spalten:
#   1. target_coordinates ("HH:MM:SS.ss ±DD:MM:SS.ss"), sonst
#   2. ra_h … dec_s (fehlende Sekunden zählen als 0, fehlendes Vorzeichen als +).
# Stehen beide da und weichen voneinander ab, gilt target_coordinates; die Zeile wird gemeldet.
#
# Die Herkunft bestimmt dieselbe Regel wie beim Speichern eines Antrags
# (webapp.orders.coordinates.resolve_coordinates): stimmen die Koordinaten in der
# angezeigten Genauigkeit mit dem Katalogeintrag des Objekts überein, werden die
# Katalogwerte mit Herkunft "openngc" gespeichert, sonst die eigenen mit "user".
# Ohne alte Koordinaten bleibt die Zeile leer, außer mit --fill-from-catalogue: dann
# bekommt sie die Katalogkoordinaten ihres Objekts (wie beim Speichern eines Antrags).
#
# Die alten Spalten bleiben unverändert. Ohne --write wird am Ende zurückgerollt.
import argparse
import sys
import time

from sqlalchemy import or_

from webapp import create_app, db
from webapp.model.db import ObservationRequestPosition
from webapp.orders.coordinates import (
    COORDINATE_PARTS, format_coordinates, parse_coordinates, parts_to_deg,
    resolve_coordinates, strip_marker,
)
from webapp.orders.orderservices import catalogue_query

app = create_app()

# so viele Zeilen-IDs je Meldung einzeln aufführen
MAX_LISTED = 30


def parse_options(argv):
    """Kommandozeilenoptionen lesen.

    Parameters
    ----------
    argv : list of str
        Argumente nach dem Namen der Migration.

    Returns
    -------
    argparse.Namespace
        ``write`` und ``fill_from_catalogue``.
    """
    parser = argparse.ArgumentParser(
        prog='python -m datamigrations coordinates_to_deg',
        description='Koordinaten der Aufnahmezeilen nach ra_deg/dec_deg übernehmen.')
    parser.add_argument('--write', action='store_true',
                        help='Änderungen speichern (ohne: Probelauf)')
    parser.add_argument('--fill-from-catalogue', action='store_true',
                        help='Zeilen ohne alte Koordinaten aus dem Katalog füllen')
    return parser.parse_args(argv)


def position_parts_to_deg(position):
    """Koordinaten aus den Spalten ra_h … dec_s einer Zeile in Grad umrechnen.

    Parameters
    ----------
    position : ObservationRequestPosition
        Aufnahmezeile.

    Returns
    -------
    tuple of (float, float) or None
        ``(ra_deg, dec_deg)``; siehe ``coordinates.parts_to_deg``.
    """
    return parts_to_deg(*(getattr(position, name) for name in COORDINATE_PARTS))


def has_parts(position):
    """Steht in den Spalten ra_h … dec_s überhaupt ein Wert?"""
    return any(value is not None for value in (
        position.ra_h, position.ra_m, position.ra_s,
        position.dec_d, position.dec_m, position.dec_s))


def new_stats():
    """Leere Statistik des Laufs."""
    return {
        'rows': 0, 'already': 0, 'from_text': 0, 'from_parts': 0, 'from_catalogue': 0,
        'user': 0, 'openngc': 0, 'empty': 0,
        'mismatch': [], 'invalid': [],
    }


def convert(position, catalogue, stats, fill_from_catalogue):
    """Eine Aufnahmezeile umrechnen und ra_deg, dec_deg, coordinate_source setzen.

    Parameters
    ----------
    position : ObservationRequestPosition
        Zeile ohne ra_deg oder dec_deg.
    catalogue : dict
        Zwischenspeicher Objektname -> Katalogeintrag (oder None).
    stats : dict
        Statistik, wird fortgeschrieben.
    fill_from_catalogue : bool
        Zeilen ohne alte Koordinaten aus dem Katalog füllen.
    """
    text = (position.target_coordinates or '').strip()
    from_text = parse_coordinates(text)
    from_parts = position_parts_to_deg(position)

    if from_text and from_parts and format_coordinates(*from_text) != format_coordinates(*from_parts):
        stats['mismatch'].append(
            f'{position.id}: "{text}" / {format_coordinates(*from_parts)}')
    old = from_text or from_parts
    if old is None and (text or has_parts(position)):
        stats['invalid'].append(f'{position.id}: "{text}"' if text else str(position.id))

    if old is None and not fill_from_catalogue:
        stats['empty'] += 1
        return

    target = strip_marker(position.target) or ''
    if target not in catalogue:
        catalogue[target] = catalogue_query(target)
    ra_deg, dec_deg, source = resolve_coordinates(
        format_coordinates(*old) if old else None, catalogue[target])
    if ra_deg is None:
        stats['empty'] += 1
        return

    position.ra_deg, position.dec_deg, position.coordinate_source = ra_deg, dec_deg, source
    if old is None:
        stats['from_catalogue'] += 1
    elif from_text:
        stats['from_text'] += 1
    else:
        stats['from_parts'] += 1
    stats[source] += 1


def print_list(title, entries):
    """Meldungen mit Anzahl ausgeben, höchstens MAX_LISTED einzeln."""
    print(f'  {title}: {len(entries)}')
    for entry in entries[:MAX_LISTED]:
        print(f'      {entry}')
    if len(entries) > MAX_LISTED:
        print(f'      … und {len(entries) - MAX_LISTED} weitere')


def print_statistics(stats, dry_run, seconds):
    """Statistik des Laufs ausgeben."""
    print()
    print(('Probelauf (nichts gespeichert)' if dry_run else 'Übernommen') + f', {seconds:.1f} s')
    print(f"  Aufnahmezeilen gesamt:           {stats['rows']}")
    print(f"  schon mit ra_deg/dec_deg:        {stats['already']}")
    print(f"  aus target_coordinates:          {stats['from_text']}")
    print(f"  aus ra_h … dec_s:                {stats['from_parts']}")
    print(f"  aus dem Katalog gefüllt:         {stats['from_catalogue']}")
    print(f"    davon Herkunft openngc:        {stats['openngc']}")
    print(f"    davon Herkunft user:           {stats['user']}")
    print(f"  ohne Koordinaten (unverändert):  {stats['empty']}")
    print_list('target_coordinates und ra_h … dec_s weichen ab (target_coordinates gilt)',
               stats['mismatch'])
    print_list('alte Koordinaten nicht lesbar (Zeile bleibt leer)', stats['invalid'])


def upgrade():
    """Koordinaten übernehmen; ohne ``--write`` am Ende zurückrollen (Probelauf).

    Alles läuft in einer Transaktion; bei einem Fehler wird nichts geändert.
    """
    started = time.monotonic()
    options = parse_options(sys.argv[2:])
    stats = new_stats()
    with app.app_context():
        try:
            stats['rows'] = ObservationRequestPosition.query.count()
            positions = (ObservationRequestPosition.query
                         .filter(or_(ObservationRequestPosition.ra_deg.is_(None),
                                     ObservationRequestPosition.dec_deg.is_(None)))
                         .order_by(ObservationRequestPosition.id)
                         .all())
            stats['already'] = stats['rows'] - len(positions)
            catalogue = {}
            for position in positions:
                convert(position, catalogue, stats, options.fill_from_catalogue)
            if options.write:
                db.session.commit()
            else:
                db.session.rollback()
        except Exception:
            db.session.rollback()
            raise
    print_statistics(stats, not options.write, time.monotonic() - started)

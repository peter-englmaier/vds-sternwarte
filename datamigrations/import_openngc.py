# Import des OpenNGC-Katalogs in die Tabellen catalogue und catalogue_meta
#
#   python -m datamigrations import_openngc
#
# Quelle: OpenNGC von Mattia Verga, https://github.com/mattiaverga/OpenNGC,
# Lizenz CC-BY-SA-4.0. Die Dateien liegen unverändert (gzip) in
# datamigrations/openngc/, siehe OPENNGC.txt.
#
# Was importiert wird:
#   * jedes NGC-, IC- und Zusatzobjekt unter seinem Namen ohne führende Nullen
#     ("NGC0224" -> "NGC 224"), damit die Suche "NGC224" oder "NGC 224" findet
#   * Messier-Nummern als eigene Zeilen mit den Koordinaten des Objekts
#     ("M 31" -> Koordinaten von NGC 224)
#   * Doppeleinträge (Typ "Dup") mit den Koordinaten des Hauptobjekts
#   * nützliche Querverweise (Caldwell, Collinder, LBN, UGC) als weitere Zeilen
#
# Der Objekttyp (catalogue.type) verweist auf object_types.id. Fehlende
# Rubriken aus OBJECT_TYPES werden in object_types angelegt, auch die eigenen
# Typen, die OpenNGC nicht kennt (Komet, Kleinplanet, Kalibrierung …).
#
# Das Skript kann erneut ausgeführt werden: die Zeilen des Katalogs "OpenNGC"
# werden dann gelöscht und neu angelegt. Namen, die schon ein anderer Katalog
# belegt, werden übersprungen.
#
# Optionen:
# Ohne --write ist jeder Aufruf ein Probelauf: alles wird geprüft und die
# Statistik ausgegeben, aber nichts gespeichert.
#
#   --write    Änderungen wirklich speichern
#   --remove-ngc     den Katalog "OpenNGC" entfernen (Einträge und Metadaten)
#   --remove-types   die Rubriken löschen, die das Skript anlegt (OBJECT_TYPES
#                    und "Sonstiges", auch in anderer Schreibweise), auch wenn
#                    Anträge sie verwenden; von Hand angelegte bleiben. Kein
#                    Eintrag eines verbleibenden Katalogs darf auf sie verweisen.
#   --wipe-catalogue       Tabelle catalogue vollständig leeren (alle Kataloge)
#   --wipe-catalogue-meta  Tabelle catalogue_meta leeren (nur mit leerer bzw.
#                          gleichzeitig geleerter catalogue, Fremdschlüssel)
#   --wipe-object-types    Tabelle object_types leeren (nur mit leerer bzw.
#                          gleichzeitig geleerter catalogue)
#   --yes      Sicherheitsabfrage überspringen (nicht interaktiv); gefragt wird
#              bei --remove-types und den --wipe-Optionen
#   Die --remove- und --wipe-Optionen lassen sich kombinieren (Reihenfolge:
#   Katalog, Tabellen, Rubriken). Sie entfernen nur und importieren nicht.
#
# Absicherungen (siehe datamigrations/README.md):
#   * Abbruch mit Hinweis, wenn Tabellen fehlen (Schema nicht aktuell)
#   * PostgreSQL: ID-Sequenzen, die hinter MAX(id) stehen, werden nachgezogen
#   * vorhandene Rubriken werden auch bei abweichender Schreibweise erkannt
#     (Groß-/Kleinschreibung, Leer- und Bindestriche) und nicht doppelt angelegt
#   * die Rubrik "Sonstiges" wird immer angelegt
#   * Warnung, wenn viele Namen schon von anderen Katalogen belegt sind
#   * alles in einer Transaktion; bei einem Fehler wird nichts geändert

import csv
import gzip
import io
import re
import sys
import time
from collections import Counter
from types import SimpleNamespace
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, inspect, text

from webapp import create_app, db
from webapp.model.db import Catalogue, CatalogueMeta, ObjectTypes, ObservationRequestPosition

DATA = Path(__file__).resolve().parent / "openngc"
FILES = [DATA / "openngc-ngc.csv.gz", DATA / "openngc-addendum.csv.gz"]

META = {
    "name": "OpenNGC",
    "author": "Mattia Verga",
    "source": "https://github.com/mattiaverga/OpenNGC",
    "description": "NGC, IC und Ergänzungen mit Messier-Nummern und Querverweisen",
    "version": 20260501,
    "license": "CC-BY-SA-4.0",
    "maintainer": "Mattia Verga",
    "equinoxes": "J2000",
}

# Rubriken für object_types: (Kürzel, englisch, deutsch, Quelle). Quelle "OpenNGC"
# sind die Typen des Katalogs (Spalte "Type"), "eigene" sind Typen, die OpenNGC nicht
# kennt. Die OpenNGC-Typen "NonEx" und "Dup" haben keine Rubrik. Neue Rubriken hier
# ergänzen, siehe datamigrations/README.md.
OBJECT_TYPES = [
    ("*", "Star", "Stern", "OpenNGC"),
    ("**", "Double star", "Doppelstern", "OpenNGC"),
    ("*Ass", "Association of stars", "Sternassoziation", "OpenNGC"),
    ("OCl", "Open Cluster", "Offener Sternhaufen", "OpenNGC"),
    ("GCl", "Globular Cluster", "Kugelsternhaufen", "OpenNGC"),
    ("Cl+N", "Star cluster + Nebula", "Sternhaufen mit Nebel", "OpenNGC"),
    ("G", "Galaxy", "Galaxie", "OpenNGC"),
    ("GPair", "Galaxy Pair", "Galaxienpaar", "OpenNGC"),
    ("GTrpl", "Galaxy Triplet", "Galaxientripel", "OpenNGC"),
    ("GGroup", "Group of galaxies", "Galaxiengruppe", "OpenNGC"),
    ("PN", "Planetary Nebula", "Planetarischer Nebel", "OpenNGC"),
    ("HII", "HII Ionized region", "H-II-Region", "OpenNGC"),
    ("DrkN", "Dark Nebula", "Dunkelnebel", "OpenNGC"),
    ("EmN", "Emission Nebula", "Emissionsnebel", "OpenNGC"),
    ("Neb", "Nebula", "Nebel", "OpenNGC"),
    ("RfN", "Reflection Nebula", "Reflexionsnebel", "OpenNGC"),
    ("SNR", "Supernova remnant", "Supernovaüberrest", "OpenNGC"),
    ("Nova", "Nova star", "Nova", "OpenNGC"),
    ("Other", "Other classification", "Sonstiges", "OpenNGC"),
    ("MinPl", "Minor planet", "Kleinplanet", "eigene"),
    ("Com", "Comet", "Komet", "eigene"),
    ("Art", "Artificial object", "Raumflugkörper", "eigene"),
    ("Occ", "Stellar occultation", "Sternbedeckung", "eigene"),
    ("ExoPl", "Exoplanet", "Exoplanet", "eigene"),
    ("Var*", "Variable star", "Veränderlicher Stern", "eigene"),
    ("Calib", "Calibration frames", "Kalibrierung", "eigene"),
    ("Astrm", "Asterism", "Asterismus", "eigene"),
]

# OpenNGC-Typ -> deutscher Name in object_types
TYPES_DE = {code: name_de for code, _, name_de, source in OBJECT_TYPES if source == "OpenNGC"}
# Rubrik für OpenNGC-Typen ohne Eintrag in TYPES_DE; wird immer angelegt
FALLBACK_TYPE = "Sonstiges"
SKIP_TYPES = {"NonEx"}  # Objekte, die es nicht gibt

# Schreibweise der Katalogkürzel in den gespeicherten Namen
PREFIX_DISPLAY = {
    "NGC": "NGC", "IC": "IC", "M": "M", "B": "B", "C": "C", "CL": "Cl", "ESO": "ESO",
    "MEL": "Mel", "LBN": "LBN", "UGC": "UGC", "UGCA": "UGCA",
}
# Querverweise aus der Spalte "Identifiers", die als eigene Zeile angelegt werden
ALIAS_PREFIXES = {"C", "CL", "LBN", "UGC", "UGCA"}

NAME_LENGTH = 30        # catalogue.name
LONG_NAME_LENGTH = 100  # catalogue.long_name

# Tabellen, die das Skript braucht (und deren ID-Sequenzen es unter PostgreSQL prüft)
REQUIRED_TABLES = ("catalogue_meta", "catalogue", "object_types")
# Ab diesem Anteil von Namen, die andere Kataloge belegen, wird gewarnt
SKIP_WARN_SHARE = 0.10
# Bezeichnung für --wipe-listed-types: nur die Rubriken aus OBJECT_TYPES (und FALLBACK_TYPE)
LISTED_TYPES = "object_types (aus OBJECT_TYPES)"
# Option -> Tabelle, die sie leert; in dieser Reihenfolge (catalogue vor catalogue_meta,
# die Rubriken des Skripts zuletzt)
WIPE_OPTIONS = {
    "--wipe-catalogue": "catalogue",
    "--wipe-catalogue-meta": "catalogue_meta",
    "--wipe-object-types": "object_types",
    "--remove-types": LISTED_TYPES,
}
OPTIONS = {"--write", "--remove-ngc", "--yes", *WIPE_OPTIONS}


class ImportAborted(Exception):
    """Abbruch mit einer Meldung für den Benutzer, ohne Traceback."""

app = create_app()


def search_key(name):
    """Normalise a name like ``catalogue_query`` does: upper case, no separators."""
    return re.sub(r"[\W_]", "", name, flags=re.UNICODE).upper()


def display_name(cid):
    """'NGC0224' / 'M 031' / 'ESO056-115' -> 'NGC 224', 'M 31', 'ESO 56-115'.

    Leading zeros are removed so that the search for 'NGC224' finds the entry.

    :param cid: name as written in OpenNGC.
    :return: name for ``catalogue.name``; unknown formats are returned trimmed.
    """
    s = re.sub(r"\s+", " ", cid.strip())
    m = re.match(r"^([A-Za-z]+)\s*0*(\d+)([A-Za-z]?)((?:-\d+)?)$", s)
    if not m:
        return s
    prefix = m.group(1).upper()
    rest = m.group(4)
    if rest:
        rest = "-" + rest[1:].lstrip("0") if rest[1:].lstrip("0") else "-0"
    return f"{PREFIX_DISPLAY.get(prefix, m.group(1))} {int(m.group(2))}{m.group(3)}{rest}"


def prefix_of(cid):
    """Return the upper-case catalogue prefix of a name, e.g. 'UGC' for 'UGC 454'."""
    m = re.match(r"^\s*([A-Za-z]+)", cid)
    return m.group(1).upper() if m else ""


def hms_to_deg(value):
    """'05:34:31.97' -> 83.633 (degrees); ``None`` if empty."""
    if not value:
        return None
    h, m, s = (float(x) for x in value.split(":"))
    return (h + m / 60 + s / 3600) * 15


def dms_to_deg(value):
    """'+22:00:52.1' -> 22.014 (degrees); ``None`` if empty."""
    if not value:
        return None
    sign = -1 if value.strip().startswith("-") else 1
    d, m, s = (float(x) for x in value.strip().lstrip("+-").split(":"))
    return sign * (d + m / 60 + s / 3600)


def read_rows():
    """Read all rows of the OpenNGC files as dicts."""
    rows = []
    for path in FILES:
        text = gzip.decompress(path.read_bytes()).decode("utf-8")
        rows.extend(csv.DictReader(io.StringIO(text), delimiter=";"))
    return rows


def first_ref(prefix, column):
    """'0651, 0652' -> 'NGC 651' for the NGC/IC/M reference columns."""
    value = (column or "").split(",")[0].strip()
    return display_name(f"{prefix}{value}") if value else None


def type_key(name):
    """Loose comparison key for type names: case, spaces and hyphens are ignored.

    'Supernova-Überrest', 'supernovaüberrest' and 'Supernovaüberrest ' give the
    same key.
    """
    return re.sub(r"[\W_]", "", name or "", flags=re.UNICODE).casefold()


def object_type_ids(stats):
    """Return ``{german type name: object_types.id}``, creating missing types.

    Every type of ``OBJECT_TYPES`` and ``FALLBACK_TYPE`` is looked up first by its
    exact name, then by ``type_key``. A type that exists in another spelling is
    used as it is (with a warning) instead of being created a second time.

    :param stats: ``Counter`` for the statistics; warnings go to ``stats.warnings``.
    """
    rows = ObjectTypes.query.order_by(ObjectTypes.id).all()
    exact = {t.Objecttype: t.id for t in rows}
    loose = {}
    for t in rows:
        loose.setdefault(type_key(t.Objecttype), []).append(t)

    for group in loose.values():
        if len(group) > 1:
            names = ", ".join(f"„{t.Objecttype}“ (id {t.id})" for t in group)
            stats.warnings.append(f"Rubriken unterscheiden sich nur in der Schreibweise: {names}")

    wanted = [name_de for _, _, name_de, _ in OBJECT_TYPES]
    if FALLBACK_TYPE not in wanted:
        wanted.append(FALLBACK_TYPE)

    ids = {}
    for name in wanted:
        if name in exact:
            ids[name] = exact[name]
            stats["types_existing"] += 1
            continue
        similar = loose.get(type_key(name))
        if similar:
            ids[name] = similar[0].id
            stats["types_spelling"] += 1
            stats.warnings.append(f"Rubrik „{name}“ ist als „{similar[0].Objecttype}“ "
                                  f"(id {similar[0].id}) vorhanden und wird so verwendet")
            continue
        object_type = ObjectTypes(Objecttype=name)
        db.session.add(object_type)
        db.session.flush()
        ids[name] = object_type.id
        stats["types_created"] += 1
        stats.created_types.append(name)
    return ids


def build_entries(rows):
    """Turn OpenNGC rows into catalogue entries.

    :return: list of dicts with ``name``, ``long_name``, ``type`` (German
        name), ``ra`` and ``dec``; primary names come first, then Messier
        numbers, duplicates and cross identifiers.
    """
    primaries = {}  # search key -> entry
    for r in rows:
        if r["Type"] in SKIP_TYPES or r["Type"] == "Dup":
            continue
        ra, dec = hms_to_deg(r["RA"]), dms_to_deg(r["Dec"])
        if ra is None or dec is None:
            continue
        name = display_name(r["Name"])
        primaries[search_key(name)] = {
            "name": name,
            "long_name": r["Common names"] or None,
            "type": TYPES_DE.get(r["Type"], FALLBACK_TYPE),
            "ra": ra,
            "dec": dec,
        }

    def alias(alias_name, target):
        """Return a copy of ``target`` under ``alias_name``; long_name lists the main names."""
        names = ", ".join(x for x in (target["name"], target["long_name"]) if x)
        return {**target, "name": alias_name, "long_name": names or None}

    messier, duplicates, cross = [], [], []
    for r in rows:
        if r["Type"] in SKIP_TYPES:
            continue
        name = display_name(r["Name"])
        if r["Type"] == "Dup":
            # Doppeleintrag: Koordinaten vom Hauptobjekt (NGC, IC oder Messier)
            target_name = first_ref("NGC ", r["NGC"]) or first_ref("IC ", r["IC"]) or first_ref("M ", r["M"])
            target = primaries.get(search_key(target_name)) if target_name else None
            if target is None and target_name and target_name.startswith("M "):
                target = next((e for e in messier if e["name"] == target_name), None)
            if target is not None:
                duplicates.append(alias(name, target))
            continue
        entry = primaries.get(search_key(name))
        if entry is None:
            continue
        if r["M"]:
            messier.append(alias(first_ref("M ", r["M"]), entry))
        for identifier in (r["Identifiers"] or "").split(","):
            identifier = identifier.strip()
            if prefix_of(identifier) in ALIAS_PREFIXES:
                cross.append(alias(display_name(identifier), entry))

    return list(primaries.values()) + messier + duplicates + cross


def wipe_tables(tables, stats, delete=True):
    """Delete all rows of the given tables (in the current transaction).

    With ``delete=False`` only the checks run and ``stats.wiped`` gets the row
    counts, e.g. for the confirmation before deleting.

    ``catalogue_meta`` and ``object_types`` may only be emptied if ``catalogue``
    is empty or emptied as well: ``catalogue.catalogue_meta_id`` is a foreign
    key, and ``catalogue.type`` would point to deleted types.

    :param tables: table names in ``WIPE_OPTIONS`` order.
    :param stats: statistics; fills ``stats.wiped`` and warnings.
    :param delete: ``False`` to count only.
    Call after ``remove_ngc``, so that its entries no longer count.
    :raises ImportAborted: if ``catalogue`` would keep rows that need the other tables.
    """
    if "object_types" in tables and LISTED_TYPES in tables:
        tables = [t for t in tables if t != LISTED_TYPES]  # object_types leert ohnehin alle
    catalogue_rows = Catalogue.query.count()
    listed = listed_types() if LISTED_TYPES in tables else []
    if listed and "catalogue" not in tables and catalogue_rows:
        rows = (db.session.query(CatalogueMeta.name, func.count())
                .join(Catalogue, Catalogue.catalogue_meta_id == CatalogueMeta.id)
                .filter(Catalogue.type.in_([t.id for t in listed]))
                .group_by(CatalogueMeta.name).all())
        if rows:
            users = ", ".join(f"„{name}“ ({count})" for name, count in rows)
            raise ImportAborted(f"Katalogeinträge verweisen auf diese Rubriken: {users}; den Katalog "
                                "mit entfernen (--remove-ngc bzw. --wipe-catalogue ergänzen)")
    if listed and delete:
        keys = {type_key(t.Objecttype) for t in listed}
        rows = (db.session.query(ObservationRequestPosition.target_objecttype,
                                 ObservationRequestPosition.observation_request_id)
                .filter(ObservationRequestPosition.target_objecttype.isnot(None)))
        requests = {request_id for name, request_id in rows if type_key(name) in keys}
        if requests:
            stats.warnings.append(
                f"{len(requests)} {'Antrag nennt' if len(requests) == 1 else 'Anträge nennen'} eine "
                "der gelöschten Rubriken; der Text bleibt erhalten, die Rubrik fehlt aber in der "
                "Auswahl „Objekttyp“, bis ein Import mit --write sie wieder anlegt")
    if catalogue_rows and "catalogue" not in tables:
        for table in ("catalogue_meta", "object_types"):
            if table in tables:
                raise ImportAborted(f"{table} kann nicht geleert werden, solange catalogue "
                                    f"{catalogue_rows} Einträge hat; --wipe-catalogue ergänzen")
    if "object_types" in tables and delete:
        requests = (db.session.query(func.count(func.distinct(ObservationRequestPosition.observation_request_id)))
                    .filter(ObservationRequestPosition.target_objecttype.isnot(None)).scalar())
        if requests:
            stats.warnings.append(
                f"{requests} {'Antrag nennt' if requests == 1 else 'Anträge nennen'} einen Objekttyp; "
                "der Text bleibt erhalten, aber die Auswahl "
                "„Objekttyp“ ist leer, bis ein Import mit --write die Rubriken wieder anlegt")
    models = {"catalogue": Catalogue, "catalogue_meta": CatalogueMeta, "object_types": ObjectTypes}
    for table in tables:
        if table == LISTED_TYPES:
            stats.wiped[table] = len(listed)
            stats.types_removed = [t.Objecttype for t in listed]
            if delete:
                for object_type in listed:
                    db.session.delete(object_type)
        else:
            stats.wiped[table] = models[table].query.delete() if delete else models[table].query.count()
    db.session.flush()


def listed_types():
    """Return the existing types that the script creates (``OBJECT_TYPES`` and ``FALLBACK_TYPE``).

    Compared with ``type_key``, so a type in another spelling counts as well.
    """
    keys = {type_key(name_de) for _, _, name_de, _ in OBJECT_TYPES} | {type_key(FALLBACK_TYPE)}
    return [t for t in ObjectTypes.query.order_by(ObjectTypes.id).all() if type_key(t.Objecttype) in keys]


def confirm_wipe(options, stats):
    """Ask before deleting with ``--remove-types`` or ``--wipe-…``, unless ``--yes`` is given.

    :raises ImportAborted: if the user does not confirm or no terminal is attached.
    """
    if options.yes:
        return
    parts = [f"{table} ({count} Zeilen)" for table, count in stats.wiped.items()]
    if stats["deleted"]:
        parts.insert(0, f"Katalog {META['name']} ({stats['deleted']} Einträge)")
    summary = ", ".join(parts)
    if not sys.stdin.isatty():
        raise ImportAborted(f"Löschen von {summary} braucht eine Bestätigung: interaktiv "
                            "ausführen (docker exec -it …) oder --yes angeben")
    answer = input(f"Löschen: {summary}. Fortfahren? [j/N] ")
    if answer.strip().lower() not in ("j", "ja", "y", "yes"):
        raise ImportAborted("nicht bestätigt")


def parse_options(args):
    """Return the options given after the script name.

    :return: namespace with ``dry_run``, ``remove_ngc``, ``yes`` and ``wipe``
        (list of table names in ``WIPE_OPTIONS`` order, incl. ``LISTED_TYPES``
        for ``--remove-types``).
    :raises ImportAborted: for an unknown option.
    """
    unknown = sorted(set(args) - OPTIONS)
    if unknown:
        raise ImportAborted(f"Unbekannte Option {', '.join(unknown)}; erlaubt: {', '.join(sorted(OPTIONS))}")
    return SimpleNamespace(
        dry_run="--write" not in args,  # Probelauf, solange --write fehlt
        remove_ngc="--remove-ngc" in args,
        yes="--yes" in args,
        wipe=[table for option, table in WIPE_OPTIONS.items() if option in args],
    )


def remove_ngc(stats):
    """Delete the entries and the metadata of the OpenNGC catalogue (in the current transaction)."""
    meta = CatalogueMeta.query.filter_by(name=META["name"]).first()
    if meta is None:
        stats.warnings.append(f"Kein Katalog „{META['name']}“ vorhanden, nichts zu entfernen")
        return
    type_names = {t.id: t.Objecttype for t in ObjectTypes.query.all()}
    rows = (db.session.query(Catalogue.type, func.count())
            .filter(Catalogue.catalogue_meta_id == meta.id)
            .group_by(Catalogue.type))
    for type_id, count in rows:
        stats.removed_per_type[type_names.get(type_id, f"id {type_id}")] += count
    stats["deleted"] = Catalogue.query.filter_by(catalogue_meta_id=meta.id).delete()
    db.session.delete(meta)
    stats["meta_deleted"] = 1
    db.session.flush()


def run_removals(options, stats):
    """Run ``--remove-ngc`` and then the ``--wipe-…``/``--remove-types`` options."""
    if options.remove_ngc:
        remove_ngc(stats)
    if options.wipe:
        wipe_tables(options.wipe, stats)


def check_tables():
    """Abort with a hint if a table is missing, i.e. the schema is not up to date.

    :raises ImportAborted: if one of ``REQUIRED_TABLES`` does not exist.
    """
    inspector = inspect(db.engine)
    missing = [t for t in REQUIRED_TABLES if not inspector.has_table(t)]
    if missing:
        raise ImportAborted(f"Tabelle(n) fehlen: {', '.join(missing)}. Zuerst das Schema "
                            "aktualisieren: flask --app app.py db upgrade")


def sync_sequences():
    """PostgreSQL: move ID sequences that are behind ``MAX(id)`` forward.

    Rows inserted with explicit IDs (dump, admin import under /inout) do not
    advance the sequence; the next insert would then fail with "duplicate key".
    Sequences are not part of the transaction, so this also stays in effect
    after a dry run (without ``--write``); moving a sequence forward is harmless.

    :return: list of texts like ``"object_types: 5 -> 28"`` for the statistics.
    """
    if db.engine.dialect.name != "postgresql":
        return []
    changed = []
    for table in REQUIRED_TABLES:
        sequence = db.session.execute(text("SELECT pg_get_serial_sequence(:t, 'id')"),
                                      {"t": table}).scalar()
        if not sequence:
            continue
        max_id = db.session.execute(text(f"SELECT COALESCE(MAX(id), 0) FROM {table}")).scalar()
        last_value, is_called = db.session.execute(
            text(f"SELECT last_value, is_called FROM {sequence}")).one()
        next_id = last_value + 1 if is_called else last_value
        if next_id <= max_id:
            db.session.execute(text("SELECT setval(:s, :v)"), {"s": sequence, "v": max_id})
            changed.append(f"{table}: nächste ID {next_id} -> {max_id + 1}")
    return changed


def other_catalogue_names():
    """Return ``{search key: catalogue name}`` of the entries of all other catalogues."""
    rows = (db.session.query(Catalogue.name, CatalogueMeta.name)
            .join(CatalogueMeta, Catalogue.catalogue_meta_id == CatalogueMeta.id)
            .filter(CatalogueMeta.name != META["name"]))
    return {search_key(name): meta_name for name, meta_name in rows}


def import_entries(meta, type_ids, stats):
    """Add the OpenNGC entries to the session and count them in ``stats``."""
    occupied = other_catalogue_names()
    used = set()
    for entry in build_entries(read_rows()):
        stats["entries"] += 1
        key = search_key(entry["name"])
        if len(entry["name"]) > NAME_LENGTH:
            stats["skipped_too_long"] += 1
            continue
        if key in occupied:
            stats.skipped_other[occupied[key]] += 1
            continue
        if key in used:
            stats["skipped_duplicate"] += 1
            continue
        used.add(key)
        long_name = entry["long_name"]
        if long_name and len(long_name) > LONG_NAME_LENGTH:
            long_name = long_name[:LONG_NAME_LENGTH - 1] + "…"
            stats["long_name_shortened"] += 1
        db.session.add(Catalogue(
            catalogue_meta_id=meta.id,
            name=entry["name"],
            long_name=long_name,
            type=type_ids[entry["type"]],
            ra=entry["ra"],
            dec=entry["dec"],
        ))
        stats["imported"] += 1
        stats.per_type[entry["type"]] += 1

    skipped_other = sum(stats.skipped_other.values())
    if stats["entries"] and skipped_other > SKIP_WARN_SHARE * stats["entries"]:
        catalogues = ", ".join(f"„{name}“ ({count})" for name, count in stats.skipped_other.most_common())
        stats.warnings.append(
            f"{skipped_other} von {stats['entries']} Namen sind schon von anderen Katalogen belegt: "
            f"{catalogues}. Stammen diese Einträge aus einem früheren OpenNGC-Import unter anderem "
            "Namen, den Katalog zuerst entfernen.")


def table_counts():
    """Return the row counts of the tables, as seen in the current transaction.

    :return: ``{label: count}`` for ``catalogue`` (all and only OpenNGC),
        ``catalogue_meta`` and ``object_types``.
    """
    openngc = (db.session.query(func.count(Catalogue.id))
               .join(CatalogueMeta, Catalogue.catalogue_meta_id == CatalogueMeta.id)
               .filter(CatalogueMeta.name == META["name"]).scalar())
    return {
        "catalogue": Catalogue.query.count(),
        f"  davon {META['name']}": openngc,
        "catalogue_meta": CatalogueMeta.query.count(),
        "object_types": ObjectTypes.query.count(),
    }


def finish(stats, dry_run):
    """Record the row counts after the changes, then commit or (``dry_run``) roll back."""
    db.session.flush()
    stats.counts_after = table_counts()
    if dry_run:
        db.session.rollback()
    else:
        db.session.commit()


def new_stats():
    """Return an empty statistics object (``Counter`` with extra lists)."""
    stats = Counter()
    stats.warnings = []
    stats.created_types = []
    stats.sequences = []
    stats.skipped_other = Counter()
    stats.per_type = Counter()
    stats.removed_per_type = Counter()
    stats.types_removed = []
    stats.wiped = {}
    stats.counts_before = {}
    stats.counts_after = {}
    return stats


def print_statistics(stats, mode, seconds):
    """Print the statistics of a run.

    :param mode: "Import" or "Entfernen", optionally with the prefix "Probelauf ".
    """
    def line(label, value, indent=2):
        """Print ``label`` and ``value`` in aligned columns."""
        print(f"{' ' * indent}{label + ':':<58}{value}")

    print()
    print(f"===== OpenNGC {META['version']}: {mode} =====")
    if stats.sequences:
        print("ID-Sequenzen nachgezogen:")
        for text_ in stats.sequences:
            print(f"  {text_}")
    if mode.endswith("Entfernen"):
        removed = "würden entfernt" if mode.startswith("Probelauf") else "entfernt"
        if stats["deleted"] or stats["meta_deleted"] or stats.removed_per_type:
            line(f"Katalog {META['name']}: Einträge {removed}", stats["deleted"], 0)
            line(f"Katalog {META['name']}: Metadaten {removed}", stats["meta_deleted"], 0)
            if stats.removed_per_type:
                print(f"Einträge je Objekttyp ({removed}):")
                for name, count in stats.removed_per_type.most_common():
                    print(f"  {count:6d}  {name}")
        for table, count in stats.wiped.items():
            line(f"{table}: Zeilen {removed}", count, 0)
            if table == LISTED_TYPES and stats.types_removed:
                print(f"    {', '.join(stats.types_removed)}")
        if not any(t in stats.wiped for t in ("object_types", LISTED_TYPES)):
            print("Objekttypen bleiben unverändert.")
    else:
        print("Objekttypen:")
        line("vorhanden", stats["types_existing"])
        line("vorhanden in anderer Schreibweise", stats["types_spelling"])
        line("neu angelegt", stats["types_created"])
        if stats.created_types:
            print(f"    {', '.join(stats.created_types)}")
        print("Katalog:")
        line("alte OpenNGC-Einträge gelöscht", stats["deleted"])
        line("Einträge aus OpenNGC", stats["entries"])
        line("importiert", stats["imported"])
        line("übersprungen, doppelt", stats["skipped_duplicate"])
        line("übersprungen, Name zu lang", stats["skipped_too_long"])
        for name, count in stats.skipped_other.most_common():
            line(f"übersprungen, belegt von „{name}“", count)
        line("Eigenname gekürzt", stats["long_name_shortened"])
        if stats.per_type:
            print("Importierte Einträge je Objekttyp:")
            for name, count in stats.per_type.most_common():
                print(f"  {count:6d}  {name}")
    if stats.counts_before and stats.counts_after:
        after = "nachher (Probelauf)" if mode.startswith("Probelauf") else "nachher"
        print("Zeilen gesamt:")
        print(f"  {'':<22}{'vorher':>10}{after:>22}{'Delta':>10}")
        for label, before in stats.counts_before.items():
            now = stats.counts_after.get(label, 0)
            print(f"  {label:<22}{before:>10}{now:>22}{now - before:>+10}")
    for warning in stats.warnings:
        print(f"WARNUNG: {warning}")
    print(f"Dauer: {seconds:.1f} s")
    if mode.startswith("Probelauf"):
        print("Probelauf: nichts gespeichert. Zum Speichern denselben Aufruf mit --write ausführen.")


def upgrade():
    """Import the OpenNGC catalogue, or remove (``--remove-…``, ``--wipe-…``).

    Without ``--write`` the transaction is rolled back at the end (dry run), so
    the run only shows its statistics. Everything runs in one transaction; on an error
    nothing is changed.
    """
    started = time.monotonic()
    stats = new_stats()
    with app.app_context():
        try:
            options = parse_options(sys.argv[2:])
            dry_run = options.dry_run
            check_tables()
            stats.sequences = sync_sequences()
            stats.counts_before = table_counts()

            if options.remove_ngc or options.wipe:
                if not dry_run and options.wipe and not options.yes:
                    # erst im Probelauf zählen, dann fragen, dann löschen
                    # (keine offenen Sperren während der Eingabe)
                    preview = new_stats()
                    run_removals(options, preview)
                    db.session.rollback()
                    confirm_wipe(options, preview)
                run_removals(options, stats)
                finish(stats, dry_run)
                print_statistics(stats, "Probelauf Entfernen" if dry_run else "Entfernen",
                                 time.monotonic() - started)
                return

            meta = CatalogueMeta.query.filter_by(name=META["name"]).first()
            if meta is None:
                meta = CatalogueMeta(**META)
                db.session.add(meta)
                db.session.flush()
            else:
                for key, value in META.items():
                    setattr(meta, key, value)
                stats["deleted"] = Catalogue.query.filter_by(catalogue_meta_id=meta.id).delete()
            meta.timestamp = datetime.now()

            type_ids = object_type_ids(stats)
            import_entries(meta, type_ids, stats)

            finish(stats, dry_run)
            print_statistics(stats, "Probelauf Import" if dry_run else "Import", time.monotonic() - started)
        except ImportAborted as e:
            db.session.rollback()
            print(f"Abgebrochen, nichts geändert: {e}")
            raise SystemExit(1)
        except Exception as e:
            db.session.rollback()
            print(f"Import abgebrochen, nichts geändert: {e}")
            raise

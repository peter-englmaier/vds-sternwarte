"""Eigennamen aus dem Objektkatalog für Suche und Anzeige: "NGC 7293" -> "Helix Nebula".

Quelle ist die Tabelle catalogue (Katalog "OpenNGC"), die das manuelle Skript
datamigrations/import_openngc.py füllt. Die App liest keine Dateien aus
datamigrations. Ist der Katalog nicht importiert, bleiben die Objektnamen ohne
Eigennamen.

Querverweise ("M 31", "C 14", Doppeleinträge) speichert der Import mit dem
Hauptobjekt vorne in long_name ("NGC 224, Andromeda Galaxy"); dieser erste Teil
ist kein Eigenname und wird übersprungen.
"""
import re

from webapp.model.db import Catalogue, CatalogueMeta

CATALOGUE = 'OpenNGC'

_cache = {}


def _load():
    """Eigennamen je Objektname aus der DB: {"NGC 7293": ["Helix Nebula"], ...}.

    Je Prozess einmal gelesen; ein erneuter Import (neuer Zeitstempel im
    Katalog) wird beim nächsten Aufruf bemerkt.
    """
    meta = CatalogueMeta.query.filter_by(name=CATALOGUE).first()
    if meta is None:
        return {}
    stamp = (meta.id, meta.timestamp)
    if _cache.get('stamp') != stamp:
        rows = Catalogue.query.with_entities(Catalogue.name, Catalogue.long_name) \
            .filter(Catalogue.catalogue_meta_id == meta.id).all()
        known = {name for name, _ in rows}  # alle Objektnamen, auch ohne Eigennamen
        names = {}
        for name, long_name in rows:
            if not long_name:
                continue
            parts = [part.strip() for part in long_name.split(',') if part.strip()]
            if parts and parts[0] in known:  # Querverweis: Hauptobjekt vorne
                parts = parts[1:]
            # "the Running Man Nebula" -> "Running Man Nebula"
            common = [re.sub(r'^the\s+', '', part, flags=re.I) for part in parts]
            if common:
                names[name] = common
        _cache.update(stamp=stamp, names=names)
    return _cache['names']


def object_names(target):
    """Alle Eigennamen der Objekte ("M 65 / M 66" -> Namen beider), z. B. für die Suche."""
    names = _load()
    return [name for part in (target or '').split(' / ') for name in names.get(part.strip(), [])]

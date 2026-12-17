# Data Migrations vs Schema Migrations

The `flask db migrate` command only handles schema migrations. It is not
possible to migrate the actual data with `flask db migrate`. Instead the
scripts in this folder are used to perform certain data migration steps,
usually needed only once.

## Reservations

When upgrading to revision `Add observatory_reservation table` or higher
observatory_reservations need to be created with the following script:

```
python -m datamigrations add_observatory_reservations
```

## Objektkatalog OpenNGC

Füllt die Tabellen `catalogue` und `catalogue_meta` mit dem OpenNGC-Katalog
(NGC, IC und Ergänzungen, rund 18.700 Einträge inklusive Messier-Nummern,
Doppeleinträgen und Querverweisen wie Caldwell, Collinder und UGC). Fehlende
Objekttypen werden in `object_types` angelegt: die OpenNGC-Typen und eigene Typen,
die OpenNGC nicht kennt (Kleinplanet, Komet, Raumflugkörper, Sternbedeckung,
Exoplanet, Veränderlicher Stern, Kalibrierung, Asterismus).

```
python -m datamigrations import_openngc                    # Probelauf: prüfen, nichts speichern
python -m datamigrations import_openngc --write            # importieren
python -m datamigrations import_openngc --remove-ngc --write    # Katalog OpenNGC entfernen
python -m datamigrations import_openngc --remove-ngc --remove-types --write  # dazu die Rubriken des Skripts löschen
python -m datamigrations import_openngc --wipe-catalogue --write  # Tabellen leeren, siehe unten
```

**Ohne `--write` ist jeder Aufruf ein Probelauf:** Das Skript prüft alles und
gibt die Statistik aus, speichert aber nichts. Erst derselbe Aufruf mit `--write`
ändert die Datenbank. So zeigt z. B. `--remove-ngc` ohne `--write`, was entfernt
würde.

Das Skript kann erneut ausgeführt werden; die OpenNGC-Einträge werden dann
ersetzt. Die Daten liegen in `datamigrations/openngc/`.

Katalogdaten: OpenNGC von Mattia Verga, <https://github.com/mattiaverga/OpenNGC>,
Lizenz CC-BY-SA-4.0.

Am Ende gibt das Skript eine Statistik aus:

* vorhandene und neu angelegte Rubriken,
* gelöschte, importierte und übersprungene Einträge,
* Warnungen.

Vorab prüft das Skript, ob die drei Tabellen existieren (sonst Abbruch: Schema
nicht aktuell), 

### Einspielen in Produktion (Postgres, Docker)

1. **Code ausrollen.** Der Container führt beim Start `flask db upgrade` aus; das
   Skript bricht ab, wenn das Schema nicht aktuell ist.
2. **Sicherung der betroffenen Tabellen** (zusätzlich zur üblichen Sicherung):
   ```
   pg_dump -h <host> -U <user> -d <datenbank> -Fc \
       -t catalogue_meta -t catalogue -t object_types \
       -f openngc-vorher-$(date +%Y%m%d).dump
   ```
3. **Probelauf** im laufenden Container und die Statistik prüfen:
   ```
   docker exec -it <container> python -m datamigrations import_openngc
   ```
   Zu prüfen: Warnungen (Schreibweisen, belegte Namen), neu angelegte Rubriken,
   rund 18.700 importierte Einträge und das Delta in „Zeilen gesamt“.
4. **Warnungen klären**, bevor importiert wird: doppelte Rubriken im Admin-Bereich
   zusammenführen; einen Katalog, der Namen belegt (z. B. ein älterer Import unter
   anderem Namen), entfernen (SQL unten).
5. **Import:**
   ```
   docker exec -it <container> python -m datamigrations import_openngc --write
   ```
   Die Statistik aufbewahren.
6. **Kontrolle:** denselben Probelauf noch einmal ausführen. In „Zeilen gesamt“
   steht dann bei „davon OpenNGC“ schon vorher rund 18.700, das Delta ist 0, und
   bei den Objekttypen ist nichts neu angelegt.

Die App kann während des Imports weiterlaufen.

### Rückabwicklung

**Katalog entfernen** (der übliche Weg). Zuerst im Probelauf ansehen, was
entfernt würde (Anzahl der Einträge je Objekttyp), dann entfernen:

```
docker exec -it <container> python -m datamigrations import_openngc --remove-ngc
docker exec -it <container> python -m datamigrations import_openngc --remove-ngc --write
```

Entfernt alle Einträge des Katalogs „OpenNGC“ und seine Metadaten. Anträge sind
nicht betroffen. Die Objekttypen bleiben: Die Auswahl „Objekttyp“ im Antrag
braucht sie auch ohne Katalog, und die eigenen Typen (Komet, Exoplanet …) haben
mit OpenNGC nichts zu tun.

**Katalog und die Rubriken des Skripts entfernen** (nur falls nötig):

```
docker exec -it <container> python -m datamigrations import_openngc --remove-ngc --remove-types
docker exec -it <container> python -m datamigrations import_openngc --remove-ngc --remove-types --write
```

`--remove-types` löscht die Rubriken, die das Skript anlegt: alle aus
`OBJECT_TYPES` und „Sonstiges“, auch in anderer Schreibweise, und auch wenn
Anträge sie nennen. Von Hand angelegte Rubriken (nicht in der Liste) bleiben.
Vorher fragt das Skript nach (siehe [Tabellen leeren](#tabellen-leeren)).

- Verweist noch ein Eintrag eines Katalogs auf eine dieser Rubriken, bricht das
  Skript ab und nennt den Katalog. Deshalb `--remove-ngc` im selben Aufruf
  angeben; ein anderer Katalog muss vorher entfernt werden (SQL unten) oder mit
  `--wipe-catalogue` mitgeleert werden.
- Anträge behalten ihren Objekttyp als Text; das Skript warnt, wie viele Anträge
  eine der gelöschten Rubriken nennen. Die Rubriken fehlen aber in der Auswahl
  „Objekttyp“, bis ein Import mit `--write` sie wieder anlegt (mit neuen IDs).
- Das Skript weiß nicht, ob eine Rubrik vom Import stammt oder schon vorher da
  war; gelöscht werden alle Rubriken der Liste. Die Statistik nennt sie.

**Tabellen leeren** (Neuaufbau, z. B. bei verkorksten Daten): siehe
[Tabellen leeren](#tabellen-leeren).

**Einen anderen Katalog entfernen** (z. B. einen älteren Import unter anderem
Namen, auf den die Warnung „belegt von …“ hinweist):

```sql
DELETE FROM catalogue
WHERE catalogue_meta_id = (SELECT id FROM catalogue_meta WHERE name = 'Name des Katalogs');
DELETE FROM catalogue_meta WHERE name = 'Name des Katalogs';
```

**Vollständig zurück auf den Stand vorher** (letzter Ausweg): die drei Tabellen
leeren und aus der Sicherung aus Schritt 2 einspielen:

```
psql -h <host> -U <user> -d <datenbank> \
    -c 'TRUNCATE catalogue, catalogue_meta, object_types RESTART IDENTITY'
pg_restore -h <host> -U <user> -d <datenbank> --data-only \
    -t catalogue_meta -t catalogue -t object_types openngc-vorher-JJJJMMTT.dump
```

Danach stehen die ID-Sequenzen hinter den eingespielten IDs; der nächste Lauf
des Skripts zieht sie nach. Rubriken, die zwischen Import und Rückabwicklung in
Anträgen gewählt wurden, stehen dort weiter als Text, auch wenn es die Rubrik
nicht mehr gibt.

### Tabellen leeren

Die `--wipe-…`-Optionen leeren ganze Tabellen, nicht nur den Katalog
„OpenNGC“. Sie importieren nichts; für einen Neuaufbau danach das Skript nur mit
`--write` ausführen.

| Option | leert | Bedingung |
|---|---|---|
| `--wipe-catalogue` | `catalogue`: Einträge **aller** Kataloge | – |
| `--wipe-catalogue-meta` | `catalogue_meta`: alle Kataloge | `catalogue` ist leer oder wird mitgeleert (Fremdschlüssel) |
| `--wipe-object-types` | `object_types`: alle Rubriken, auch von Hand angelegte | `catalogue` ist leer oder wird mitgeleert (`catalogue.type` verweist auf die Rubriken) |

Alle `--remove-…`- und `--wipe-…`-Optionen lassen sich kombinieren. Das Skript
arbeitet sie in dieser Reihenfolge ab: `--remove-ngc`, `--wipe-catalogue`,
`--wipe-catalogue-meta`, `--wipe-object-types`, `--remove-types`. Ist eine
Bedingung verletzt, bricht es ab, ohne etwas zu ändern.

Vor dem Löschen mit `--remove-types` oder einer `--wipe-…`-Option fragt das
Skript nach („Fortfahren? [j/N]“) und nennt die Zahl der Zeilen je Tabelle. Ohne
Terminal (z. B. `docker exec` ohne `-it`, Cronjob) bricht es ab; dann mit `--yes`
bestätigen. Ohne `--write` (Probelauf) zeigt es nur die Zahlen und fragt nicht.
`--remove-ngc` allein fragt nicht.

```
# alles leeren und neu importieren
docker exec -it <container> python -m datamigrations import_openngc \
    --wipe-catalogue --wipe-catalogue-meta --wipe-object-types
docker exec -it <container> python -m datamigrations import_openngc \
    --wipe-catalogue --wipe-catalogue-meta --wipe-object-types --write
docker exec -it <container> python -m datamigrations import_openngc --write
```

Folgen:

- **`object_types` leeren:** Die Auswahl „Objekttyp“ im Antrag ist leer, bis
  der nächste Import die Rubriken aus `OBJECT_TYPES` anlegt. Von Hand angelegte
  Rubriken (nicht in der Liste) kommen nicht zurück. Anträge behalten ihren
  Objekttyp als Text; das Skript warnt, wie viele Anträge einen nennen. Die IDs
  der Rubriken ändern sich beim Neuanlegen.
- **`catalogue`/`catalogue_meta` leeren:** Auch andere Kataloge als OpenNGC sind
  weg und müssen neu eingespielt werden. Anträge sind nicht betroffen.
- Vorher eine Sicherung anlegen (siehe [Einspielen in Produktion](#einspielen-in-produktion-postgres-docker),
  Schritt 2); zurück geht es nur über die Sicherung
  (siehe [Rückabwicklung](#rückabwicklung), „Vollständig zurück“).

### Objekttypen erweitern

Die Rubriken stehen in der Liste `OBJECT_TYPES` in
[`import_openngc.py`](import_openngc.py). Jede Zeile ist ein Tupel
`(Kürzel, englisch, deutsch, Quelle)`:

```python
OBJECT_TYPES = [
    ("G", "Galaxy", "Galaxie", "OpenNGC"),
    ...
    ("Com", "Comet", "Komet", "eigene"),
]
```

- **Kürzel:** bei OpenNGC-Typen der Wert der Spalte `Type` im Katalog (z. B. `G`,
  `PN`, `HII`); bei eigenen Typen ein frei gewähltes, eindeutiges Kürzel.
- **englisch:** englische Bezeichnung, nur zur Dokumentation.
- **deutsch:** Name der Rubrik in `object_types.Objecttype`; so erscheint sie in der
  Auswahl „Objekttyp“ im Antrag.
- **Quelle:** `OpenNGC` für Typen des Katalogs, `eigene` für Typen, die OpenNGC
  nicht kennt (z. B. Komet).

Eine neue Rubrik als Zeile ergänzen, das Skript als Probelauf ausführen und dann
mit `--write`. Fehlende Rubriken werden angelegt, vorhandene bleiben unverändert;
als vorhanden gilt eine Rubrik auch in anderer Groß-/Kleinschreibung oder mit
anderen Leer- und Bindestrichen.
Katalogobjekte bekommen die Rubrik ihres OpenNGC-Typs; Objekte mit einem Typ, der
nicht in der Liste steht, landen unter „Sonstiges“.

Zu beachten:

- Den deutschen Namen einer vorhandenen Rubrik nicht umbenennen (mehr als nur
  die Schreibweise): das Skript legt dann eine zweite Rubrik an, und Anträge mit
  dem alten Namen behalten ihn. Umbenennen geht nur über eine Datenmigration, die
  auch `object_types` und die Anträge anpasst.
- Die OpenNGC-Typen `NonEx` (existiert nicht) und `Dup` (Doppeleintrag) bekommen
  keine Rubrik; `NonEx`-Objekte werden nicht importiert, `Dup`-Einträge erhalten
  den Typ ihres Hauptobjekts.
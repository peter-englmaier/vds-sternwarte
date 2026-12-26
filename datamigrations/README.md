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

## Koordinaten in Grad (ra_deg, dec_deg)

Anträge speichern Koordinaten inzwischen als `ra_deg`/`dec_deg` (Grad) mit ihrer
Herkunft `coordinate_source` (`openngc` oder `user`). Ältere Aufnahmezeilen
(Anträge und Rückmeldungen) haben nur die alten Spalten `target_coordinates`
und `ra_h` … `dec_s`. Das Skript
[`coordinates_to_deg.py`](coordinates_to_deg.py) übernimmt sie. Es ist einmalig nach
dem Upgrade auf Revision `384054490f1a` oder höher auszuführen; der
[Objektkatalog](#objektkatalog-objektlisten) muss vorher importiert sein:

```
python -m datamigrations coordinates_to_deg                                 # Probelauf
python -m datamigrations coordinates_to_deg --write                         # übernehmen
python -m datamigrations coordinates_to_deg --fill-from-catalogue           # Probelauf mit Katalog
python -m datamigrations coordinates_to_deg --fill-from-catalogue --write   # übernehmen mit Katalog
```

- Bearbeitet werden nur Zeilen ohne `ra_deg` oder `dec_deg`; ein zweiter Lauf
  ändert nichts mehr. Die alten Spalten bleiben unverändert.
- Quelle ist `target_coordinates`, sonst `ra_h` … `dec_s`. Weichen beide
  voneinander ab, gilt `target_coordinates`, und die Statistik nennt die Zeile.
- Die Herkunft bestimmt dieselbe Regel wie beim Speichern eines Antrags: Stimmen
  die Koordinaten in der angezeigten Genauigkeit mit dem Katalogeintrag des
  Objekts überein, werden die Katalogwerte mit `openngc` gespeichert, sonst die
  eigenen mit `user`. Der Objektkatalog sollte deshalb vorher importiert sein.
- Vorhandene alte Koordinaten werden immer übernommen. Für Zeilen ohne lesbare alte
  Koordinaten gibt es zwei Möglichkeiten:
  - **Ohne `--fill-from-catalogue` (empfohlen):** Sie bleiben leer. Ob damals die
    Katalogposition gemeint war oder beobachtet wurde, ist nicht bekannt.
  - **Mit `--fill-from-catalogue`:** Sie bekommen die Katalogkoordinaten ihres
    Objekts mit Herkunft `openngc`, wie beim Speichern eines Antrags. Sie sind danach
    nicht mehr von echten Katalogangaben zu unterscheiden. Objekte, die nicht im
    Katalog stehen, bleiben leer.
- Ohne `--write` ist jeder Aufruf ein Probelauf. Alles läuft in einer
  Transaktion; bei einem Fehler wird nichts geändert.

In Produktion vorher die Tabelle sichern, dann Probelauf und Lauf im Container:

```
pg_dump -h <host> -U <user> -d <datenbank> -Fc -t observation_request_position \
    -f positionen-vorher-$(date +%Y%m%d).dump

# empfohlen: Zeilen ohne alte Koordinaten bleiben leer
docker exec -it <container> python -m datamigrations coordinates_to_deg
docker exec -it <container> python -m datamigrations coordinates_to_deg --write

# oder: Zeilen ohne alte Koordinaten aus dem Katalog füllen
docker exec -it <container> python -m datamigrations coordinates_to_deg --fill-from-catalogue
docker exec -it <container> python -m datamigrations coordinates_to_deg --fill-from-catalogue --write
```

Das Füllen aus dem Katalog lässt sich mit `--fill-from-catalogue --write` auch später
nachholen; schon übernommene Zeilen bleiben dabei unverändert.

Zurück geht es, indem man die drei Spalten wieder leert. Das trifft aber auch
Zeilen, die nach der Migration über das Formular gespeichert wurden; sicherer ist
die Sicherung.

## Objektkatalog (Objektlisten)

Füllt die Tabellen `catalogue` und `catalogue_meta` aus den Objektlisten in
[`objectlist/`](objectlist/). Jede Liste wird ein eigener Katalog; alle haben das
Format von OpenNGC (gleiche Spalten, Trennzeichen `;`) und werden mit demselben
Skript [`objectlist/import_objectlist.py`](objectlist/import_objectlist.py)
importiert:

| Objektliste | Katalog | Daten |
|---|---|---|
| `openngc` | „OpenNGC“: NGC, IC und Ergänzungen, rund 18.700 Einträge inklusive Messier-Nummern, Doppeleinträgen und Querverweisen wie Caldwell, Collinder und UGC | `objectlist/openngc/`, unverändert von OpenNGC |
| `customobjects` | „Eigene Objekte“: Objekte, die OpenNGC nicht kennt, z. B. LMC, SMC und Henize-Nebel | `objectlist/customobjects/customobjects.csv`, von Hand gepflegt |

Fehlende Objekttypen werden in `object_types` angelegt: die OpenNGC-Typen und
eigene Typen, die OpenNGC nicht kennt (Kleinplanet, Komet, Raumflugkörper,
Sternbedeckung, Exoplanet, Veränderlicher Stern, Kalibrierung, Asterismus).

```
python -m datamigrations objectlist.import_objectlist                    # Probelauf: prüfen, nichts speichern
python -m datamigrations objectlist.import_objectlist --write            # alle Objektlisten importieren
python -m datamigrations objectlist.import_objectlist --only=customobjects --write   # nur die eigenen Objekte
python -m datamigrations objectlist.import_objectlist --only=openngc --remove --write    # Katalog OpenNGC entfernen
python -m datamigrations objectlist.import_objectlist --remove --remove-types --write  # alle Kataloge und die Rubriken des Skripts löschen
python -m datamigrations objectlist.import_objectlist --wipe-catalogue --write  # Tabellen leeren, siehe unten
```

**Ohne `--write` ist jeder Aufruf ein Probelauf:** Das Skript prüft alles und
gibt die Statistik aus, speichert aber nichts. Erst derselbe Aufruf mit `--write`
ändert die Datenbank. So zeigt z. B. `--remove` ohne `--write`, was entfernt
würde.

`--only=<liste>` wählt die Objektlisten (`openngc`, `customobjects`, auch
mehrfach oder durch Komma getrennt); ohne die Option bearbeitet das Skript alle.
Das gilt für den Import und für `--remove`, nicht für die `--wipe-…`-Optionen.

Das Skript kann erneut ausgeführt werden; die Einträge der gewählten Kataloge
werden dann ersetzt. Es leert zuerst alle gewählten Kataloge und importiert sie
dann in der Reihenfolge `openngc`, `customobjects`. Namen, die schon ein anderer
Katalog belegt, werden übersprungen; OpenNGC hat also Vorrang.

Katalogdaten: OpenNGC von Mattia Verga, <https://github.com/mattiaverga/OpenNGC>,
Lizenz CC-BY-SA-4.0. Quellen der eigenen Objekte siehe
`objectlist/customobjects/CUSTOMOBJECTS.txt`.

Am Ende gibt das Skript eine Statistik aus:

* vorhandene und neu angelegte Rubriken,
* je Katalog gelöschte, importierte und übersprungene Einträge (bis 30 Namen
  einzeln aufgeführt),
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
   docker exec -it <container> python -m datamigrations objectlist.import_objectlist
   ```
   Zu prüfen: Warnungen (Schreibweisen, belegte Namen), neu angelegte Rubriken,
   rund 18.700 importierte Einträge bei OpenNGC, die eigenen Objekte (mit ihren
   Namen aufgeführt) und die Zeilen vorher und nachher in „Zeilen gesamt“.
4. **Warnungen klären**, bevor importiert wird: doppelte Rubriken im Admin-Bereich
   zusammenführen; einen Katalog, der Namen belegt (z. B. ein älterer Import unter
   anderem Namen), entfernen (SQL unten).
5. **Import:**
   ```
   docker exec -it <container> python -m datamigrations objectlist.import_objectlist --write
   ```
   Die Statistik aufbewahren.
6. **Kontrolle:** denselben Probelauf noch einmal ausführen. In „Zeilen gesamt“
   steht dann bei „davon OpenNGC“ und „davon Eigene Objekte“ schon vorher die
   Zahl aus dem Import, „nachher“ ist gleich „vorher“, und bei den Objekttypen ist
   nichts neu angelegt.

Die App kann während des Imports weiterlaufen.

### Rückabwicklung

**Katalog entfernen** (der übliche Weg). Zuerst im Probelauf ansehen, was
entfernt würde (Anzahl der Einträge je Objekttyp), dann entfernen:

```
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --only=openngc --remove
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --only=openngc --remove --write
```

Entfernt alle Einträge des Katalogs „OpenNGC“ und seine Metadaten; ohne
`--only` beide Kataloge, mit `--only=customobjects` nur die eigenen Objekte.
Anträge sind nicht betroffen. Die Objekttypen bleiben: Die Auswahl „Objekttyp“ im Antrag
braucht sie auch ohne Katalog, und die eigenen Typen (Komet, Exoplanet …) haben
mit OpenNGC nichts zu tun.

**Kataloge und Objekttypen entfernen** (nur falls nötig): siehe
[Objekttypen löschen](#objekttypen-löschen).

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

Die `--wipe-…`-Optionen leeren ganze Tabellen, nicht nur die Kataloge der
Objektlisten; `--only` gilt für sie nicht. Sie importieren nichts; für einen Neuaufbau danach das Skript nur mit
`--write` ausführen.

| Option | leert | Bedingung |
|---|---|---|
| `--wipe-catalogue` | `catalogue`: Einträge **aller** Kataloge | – |
| `--wipe-catalogue-meta` | `catalogue_meta`: alle Kataloge | `catalogue` ist leer oder wird mitgeleert (Fremdschlüssel) |
| `--wipe-object-types` | `object_types`: alle Rubriken, auch von Hand angelegte | `catalogue` ist leer oder wird mitgeleert (`catalogue.type` verweist auf die Rubriken) |

Alle `--remove-…`- und `--wipe-…`-Optionen lassen sich kombinieren. Das Skript
arbeitet sie in dieser Reihenfolge ab: `--remove`, `--wipe-catalogue`,
`--wipe-catalogue-meta`, `--wipe-object-types`, `--remove-types`. Ist eine
Bedingung verletzt, bricht es ab, ohne etwas zu ändern.

Vor dem Löschen mit `--remove-types` oder einer `--wipe-…`-Option fragt das
Skript nach („Fortfahren? [j/N]“) und nennt die Zahl der Zeilen je Tabelle. Ohne
Terminal (z. B. `docker exec` ohne `-it`, Cronjob) bricht es ab; dann mit `--yes`
bestätigen. Ohne `--write` (Probelauf) zeigt es nur die Zahlen und fragt nicht.
`--remove` allein fragt nicht.

```
# alles leeren und neu importieren
docker exec -it <container> python -m datamigrations objectlist.import_objectlist \
    --wipe-catalogue --wipe-catalogue-meta --wipe-object-types
docker exec -it <container> python -m datamigrations objectlist.import_objectlist \
    --wipe-catalogue --wipe-catalogue-meta --wipe-object-types --write
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --write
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
[`objectlist/import_objectlist.py`](objectlist/import_objectlist.py). Jede Zeile ist ein Tupel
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

### Objekttypen löschen

Objekttypen (Rubriken in `object_types`) werden nur auf ausdrücklichen Wunsch
gelöscht; `--remove` allein lässt sie stehen. Es gibt zwei Wege, beide zuerst als
Probelauf:

**1. Nur die Rubriken des Skripts** (`--remove-types`): alle aus `OBJECT_TYPES`
und „Sonstiges“, auch in anderer Schreibweise. Von Hand angelegte Rubriken (nicht
in der Liste) bleiben.

```
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --remove --remove-types
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --remove --remove-types --write
```

Verweist noch ein Katalogeintrag auf eine dieser Rubriken, bricht das Skript ab
und nennt den Katalog. Deshalb `--remove` im selben Aufruf angeben, und zwar ohne
`--only`: Beide Kataloge verwenden die Rubriken. Ein fremder Katalog muss vorher
entfernt werden (SQL unter [Rückabwicklung](#rückabwicklung)) oder mit
`--wipe-catalogue` mitgeleert werden.

**2. Die ganze Tabelle** (`--wipe-object-types`): alle Rubriken, auch von Hand
angelegte. Nur wenn `catalogue` leer ist oder im selben Aufruf geleert wird:

```
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --wipe-catalogue --wipe-object-types
docker exec -it <container> python -m datamigrations objectlist.import_objectlist --wipe-catalogue --wipe-object-types --write
```

Für beide Wege gilt:

- Mit `--write` fragt das Skript vorher nach („Fortfahren? [j/N]“) und nennt die
  Zahl der Zeilen. Ohne Terminal (z. B. `docker exec` ohne `-it`) bricht es ab;
  dann mit `--yes` bestätigen.
- Anträge behalten ihren Objekttyp als Text; das Skript warnt, wie viele Anträge
  eine gelöschte Rubrik nennen. In der Auswahl „Objekttyp“ fehlen die Rubriken,
  bis ein Import mit `--write` sie wieder anlegt, mit neuen IDs. Von Hand
  angelegte Rubriken kommen nicht zurück.
- Das Skript weiß nicht, ob eine Rubrik vom Import stammt oder schon vorher da
  war; gelöscht werden alle Rubriken der Liste. Die Statistik nennt sie.
- Vorher eine Sicherung anlegen (siehe
  [Einspielen in Produktion](#einspielen-in-produktion-postgres-docker), Schritt 2).

**Eine einzelne Rubrik** löscht das Skript nicht. Eine Zeile aus `OBJECT_TYPES`
zu streichen entfernt die Rubrik nicht aus der Datenbank; sie gilt danach als von
Hand angelegt. Einzelne Rubriken lassen sich im Admin-Bereich löschen, solange
kein Katalogeintrag sie verwendet.

### Eigene Objekte pflegen

Die Liste `objectlist/customobjects/customobjects.csv` ergänzt den Katalog um
Objekte, die OpenNGC nicht kennt, zum Beispiel die Magellanschen Wolken („LMC“,
„SMC“) und Henize-Nebel darin („LMC N 11“). Sie hat dieselben Spalten wie
OpenNGC; Quellen und Hinweise stehen in `objectlist/customobjects/CUSTOMOBJECTS.txt`.
Nach einer Änderung nur diese Liste neu einspielen:

```
python -m datamigrations objectlist.import_objectlist --only=customobjects          # Probelauf
python -m datamigrations objectlist.import_objectlist --only=customobjects --write  # importieren
```

- Anders als bei OpenNGC wird **jeder** Name aus der Spalte `Identifiers` (durch
  Komma getrennt) eine weitere Zeile mit denselben Koordinaten, damit die Suche
  auch „LHA 120-N 11“ oder „Small Magellanic Cloud“ findet. Bei OpenNGC sind es
  nur Caldwell, Collinder, LBN und UGC.
- Namen, die schon ein anderer Katalog belegt (z. B. „NGC 292“ aus OpenNGC),
  werden übersprungen und in der Statistik genannt.
- Objekttyp in der Spalte `Type` mit den OpenNGC-Kürzeln aus `OBJECT_TYPES`
  (z. B. `G`, `HII`, `OCl`).
- In Namen kein „ß“ verwenden: die Datenbank wandelt es nicht in Großbuchstaben
  um, die Suche fände den Namen dann nicht.
- Eine weitere Objektliste im selben Format bekommt einen eigenen Ordner unter
  `objectlist/` und einen Eintrag in `SOURCES` in `import_objectlist.py`.

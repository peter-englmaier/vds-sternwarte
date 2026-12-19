/* ===================== Objektkatalog: Vervollständigung ===================== */
// Beim Tippen ins Objektfeld eines Blocks schlägt eine Liste Katalogobjekte vor
// (Endpunkt im Attribut data-catalogue-url des Feldes). Die Auswahl übernimmt
// den Katalognamen, zeigt den Eigennamen unter dem Feld an und
// füllt die Koordinatenfelder und den Objekttyp des Blocks. Wird nichts gewählt, sucht das Feld
// beim Verlassen exakt nach dem eingegebenen Namen.
// Katalogkoordinaten werden immer gespeichert. Der Haken "Eigene Koordinaten"
// steht für eigene Koordinaten: Beim Öffnen ist er genau dann gesetzt, wenn der Server
// die gespeicherten Koordinaten als eigene erkannt hat (data-coordinate-source="user"
// am Block); ohne Haken gelten die Katalogkoordinaten.
// Mit Haken und Koordinaten, die von den Katalogkoordinaten abweichen (bzw. ohne Katalogtreffer),
// steht hinter dem Objektnamen " (*)" (z. B. "NGC 2467 (*)") – dieselbe Regel, nach der der
// Server die Herkunft "user" vergibt.
// Gesucht wird immer ohne diese Markierung; der Server entfernt sie vor dem Speichern.
// Benötigt aus edit-pos.js: updateTargetCoordinates(block), clearTargetCoordinates(block).
(function () {
  const MIN_LENGTH = 2;
  const DELAY_MS = 200;
  const FIELD = 'input.target_input[data-catalogue-url]';
  const MARKER = '(*)';  // wie OWN_COORDINATES_MARKER in orders/coordinates.py

  // eine Vorschlagsliste für alle Blöcke; wird unter das aktive Feld gelegt
  const list = document.createElement('div');
  list.className = 'list-group shadow position-absolute d-none';
  list.style.zIndex = '1080';
  list.style.maxHeight = '50vh';
  list.style.overflowY = 'auto';
  list.setAttribute('role', 'listbox');
  document.body.appendChild(list);

  let input = null;      // Objektfeld, zu dem die Liste gehört
  let entries = [];
  let selected = -1;
  let timer = null;
  let requestNo = 0;     // verwirft Antworten auf ältere Eingaben

  // Objektname ohne angehängtes "(*)" und ohne Leerzeichen am Rand
  function baseName(text) {
    return (text || '').replace(/\s*\(\*\)\s*$/, '').trim();
  }

  // Katalogeintrag des Objektfelds merken (Name und Koordinaten); null vergisst ihn
  function rememberCatalogue(field, name, entry) {
    if (entry) {
      field.dataset.catalogueName = name;
      field.dataset.catalogueRa = entry.ra;
      field.dataset.catalogueDec = entry.dec;
    } else {
      delete field.dataset.catalogueName;
      delete field.dataset.catalogueRa;
      delete field.dataset.catalogueDec;
    }
  }

  // Sind die Koordinaten des Blocks eigene? Haken gesetzt, Felder gefüllt und ohne
  // Katalogtreffer oder abweichend vom Katalog (wie coordinates.resolve_coordinates)
  function hasOwnCoordinates(block, field) {
    if (!ownCoordinates(block) || !coordinateFieldsFilled(block)) return false;
    if (!field.dataset.catalogueRa) return true;
    return !matchesCatalogue(block, { ra: field.dataset.catalogueRa, dec: field.dataset.catalogueDec });
  }

  // "(*)" hinter dem Objektnamen setzen bzw. entfernen, je nachdem, ob die Koordinaten eigene sind
  function syncMarker(block) {
    const field = block?.querySelector(FIELD);
    if (!field) return;
    const name = baseName(field.value);
    const value = name && hasOwnCoordinates(block, field) ? `${name} ${MARKER}` : name;
    if (field.value !== value) field.value = value;
  }

  // Text eines Vorschlags: "M 31 – NGC 224, Andromeda Galaxy · Galaxie"
  function describe(entry) {
    const details = [entry.long_name, entry.type].filter(Boolean).join(' · ');
    return details ? `${entry.name} – ${details}` : entry.name;
  }

  // Katalog abfragen; exact liefert nur einen genau passenden Eintrag
  function search(field, query, exact) {
    const params = new URLSearchParams({ q: query });
    if (exact) params.set('exact', '1');
    return fetch(`${field.dataset.catalogueUrl}?${params}`).then(r => (r.ok ? r.json() : []));
  }

  // Vorschlagsliste schließen
  function hideList() {
    list.classList.add('d-none');
    list.innerHTML = '';
    entries = [];
    selected = -1;
  }

  // Vorschlagsliste unter dem aktiven Feld anzeigen
  function showList() {
    list.innerHTML = '';
    if (!input || entries.length === 0) {
      hideList();
      return;
    }
    entries.forEach((entry, i) => {
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'list-group-item list-group-item-action py-1 text-start' + (i === selected ? ' active' : '');
      item.setAttribute('role', 'option');
      item.textContent = describe(entry);
      // mousedown statt click: kommt vor dem blur des Eingabefelds
      item.addEventListener('mousedown', (e) => {
        e.preventDefault();
        choose(entry);
      });
      list.appendChild(item);
    });
    const rect = input.getBoundingClientRect();
    list.style.left = `${rect.left + window.scrollX}px`;
    list.style.top = `${rect.bottom + window.scrollY}px`;
    list.style.minWidth = `${rect.width}px`;
    list.classList.remove('d-none');
  }

  // Hinweis unter dem Objektfeld setzen; warning hebt ihn hervor
  function setInfo(block, text, warning) {
    const info = block?.querySelector('.catalogue-info');
    if (!info) return;
    info.textContent = text;
    info.classList.toggle('text-warning-emphasis', !!warning);
    info.classList.toggle('text-muted', !warning);
  }

  // Sind die Koordinaten des Blocks gesperrt (Expertenfeld "Sperre")?
  function coordinatesLocked(block) {
    const firstRow = block.querySelector('tbody.rows-body tr.pos-row');
    return !!firstRow?.querySelector('[name$="-target_coordinates_lock"]')?.checked;
  }

  // Koordinaten "HH:MM:SS.sss" / "+DD:MM:SS.ss" in die Felder des Blocks schreiben
  function applyCoordinates(block, entry) {
    if (!block || coordinatesLocked(block)) return;
    const [rh, rm, rs] = entry.ra.split(':');
    const sign = entry.dec.startsWith('-') ? '-' : '+';
    const [dd, dm, ds] = entry.dec.replace(/^[+-]/, '').split(':');
    // Wert in ein Feld des Blocks schreiben, falls es existiert
    const set = (selector, value) => {
      const el = block.querySelector(selector);
      if (el) el.value = value;
    };
    set('.ra-h', Number(rh));
    set('.ra-m', Number(rm));
    set('.ra-s', Number(rs).toFixed(2));
    set('.dec-sign', sign);
    set('.dec-d', Number(dd));
    set('.dec-m', Number(dm));
    set('.dec-s', Number(ds).toFixed(2));
    if (typeof updateTargetCoordinates === 'function') updateTargetCoordinates(block);
    // z. B. target-visibility.js rechnet daraufhin den Zeitraum über 30° neu
    block.dispatchEvent(new Event('coordinates-changed', { bubbles: true }));
  }

  // Objekttyp des Katalogeintrags im Block vorschlagen, wenn es ihn in der Auswahl gibt
  function applyObjecttype(block, entry) {
    const select = block?.querySelector('.objecttype_box');
    if (!select || !entry.type) return;
    if ([...select.options].some(o => o.value === entry.type)) select.value = entry.type;
  }

  // Sind die Koordinatenfelder des Blocks (Stunden, Minuten, Grad, Bogenminuten) gefüllt?
  function coordinateFieldsFilled(block) {
    return ['.ra-h', '.ra-m', '.dec-d', '.dec-m']
      .every(sel => (block.querySelector(sel)?.value ?? '').trim() !== '');
  }

  // Hat der Block schon Koordinaten (Felder oder gespeichertes target_coordinates)?
  function hasCoordinates(block) {
    const filled = coordinateFieldsFilled(block);
    const firstRow = block.querySelector('tbody.rows-body tr.pos-row');
    const saved = firstRow?.querySelector('[name$="-target_coordinates"]')?.value.trim();
    return filled || !!saved;
  }

  // Ist der Haken "Eigene Koordinaten" gesetzt?
  function ownCoordinates(block) {
    return !!block.querySelector('.coord-toggle')?.checked;
  }

  // Haken "Eigene Koordinaten" setzen und die Koordinatenfelder zeigen
  function showOwnCoordinates(block) {
    const toggle = block.querySelector('.coord-toggle');
    if (toggle) toggle.checked = true;
    block.querySelector('.coord-fields')?.classList.remove('d-none');
    syncMarker(block);
  }

  // Koordinaten leeren, außer bei eigenen oder gesperrten Koordinaten
  function clearCatalogueCoordinates(block) {
    if (!block || ownCoordinates(block) || coordinatesLocked(block)) return;
    if (typeof clearTargetCoordinates === 'function') clearTargetCoordinates(block);
    block.dispatchEvent(new Event('coordinates-changed', { bubbles: true }));
  }

  // "HH:MM:SS.ss" bzw. "+DD:MM:SS.ss" in Sekunden (mit Vorzeichen)
  function sexagesimalSeconds(text) {
    const sign = text.trim().startsWith('-') ? -1 : 1;
    const [a, b, c] = text.trim().replace(/^[+-]/, '').split(':').map(Number);
    return sign * (a * 3600 + b * 60 + c);
  }

  // Stimmen die Koordinatenfelder des Blocks mit dem Katalogeintrag überein? Verglichen wird
  // auf 0,01 s bzw. 0,01″ gerundet, wie der Server beim Speichern (coordinates.py)
  function matchesCatalogue(block, entry) {
    const value = sel => block.querySelector(sel)?.value || '0';
    const ra = `${value('.ra-h')}:${value('.ra-m')}:${value('.ra-s')}`;
    const dec = `${value('.dec-sign')}${value('.dec-d')}:${value('.dec-m')}:${value('.dec-s')}`;
    const centi = text => Math.round(sexagesimalSeconds(text) * 100);
    return centi(ra) === centi(entry.ra) && centi(dec) === centi(entry.dec);
  }

  // Vorschlag übernehmen
  function choose(entry) {
    if (!input) return;
    const block = input.closest('.position-block');
    input.value = entry.name;
    rememberCatalogue(input, entry.name, entry);
    applyCoordinates(block, entry);
    syncMarker(block);
    applyObjecttype(block, entry);
    // nur Eigenname bzw. Querverweise (z. B. "NGC 224, Andromeda Galaxy" bei M 31);
    // Typ und Koordinaten stehen schon in der Rubrik Objekttyp und den Koordinatenfeldern
    setInfo(block, entry.long_name || '', false);
    input.dispatchEvent(new Event('change', { bubbles: true }));  // markiert das Formular als geändert
    hideList();
  }

  // Beim Verlassen ohne Auswahl: exakt suchen, bei Treffer wie eine Auswahl behandeln
  function lookupExact(field) {
    const block = field.closest('.position-block');
    syncMarker(block);  // auch wenn "(*)" von Hand gelöscht oder angehängt wurde
    const query = baseName(field.value);
    if (!query) {
      setInfo(block, '', false);
      rememberCatalogue(field, null, null);
      clearCatalogueCoordinates(block);
      return;
    }
    if (field.dataset.catalogueName === query) return;  // schon übernommen
    search(field, query, true).then(found => {
      if (baseName(field.value) !== query) return;  // inzwischen weitergetippt
      if (found.length) {
        input = field;
        choose(found[0]);
      } else {
        rememberCatalogue(field, null, null);
        clearCatalogueCoordinates(block);  // keine Koordinaten eines früheren Objekts speichern
        // kein Fehler: Antrag geht auch ohne Katalogtreffer und ohne Koordinaten
        setInfo(block, 'Nicht im Katalog. Koordinaten sind optional (über „Eigene Koordinaten“).', false);
      }
    }).catch(() => {});
  }

  document.addEventListener('input', (e) => {
    if (!e.target.matches?.(FIELD)) return;
    input = e.target;
    rememberCatalogue(input, null, null);
    setInfo(input.closest('.position-block'), '', false);
    clearTimeout(timer);
    const query = baseName(input.value);
    if (query.length < MIN_LENGTH) {
      hideList();
      return;
    }
    const no = ++requestNo;
    timer = setTimeout(() => {
      search(input, query, false).then(found => {
        if (no !== requestNo || document.activeElement !== input) return;
        entries = found;
        selected = -1;
        showList();
      }).catch(() => {});
    }, DELAY_MS);
  });

  document.addEventListener('keydown', (e) => {
    if (!e.target.matches?.(FIELD)) return;
    const open = !list.classList.contains('d-none') && entries.length > 0;
    if (e.key === 'ArrowDown' && open) {
      e.preventDefault();
      selected = (selected + 1) % entries.length;
      showList();
    } else if (e.key === 'ArrowUp' && open) {
      e.preventDefault();
      selected = (selected - 1 + entries.length) % entries.length;
      showList();
    } else if (e.key === 'Enter') {
      // Enter im Objektfeld schickt das Formular nicht ab
      e.preventDefault();
      if (open) choose(entries[Math.max(selected, 0)]);
      else lookupExact(e.target);
    } else if (e.key === 'Escape' && open) {
      hideList();
    }
  });

  document.addEventListener('focusout', (e) => {
    if (!e.target.matches?.(FIELD)) return;
    clearTimeout(timer);
    requestNo++;
    hideList();
    lookupExact(e.target);
  });

  // Gespeicherter Antrag: Objekte im Katalog nachschlagen. Den Haken "Eigene Koordinaten"
  // bestimmt die vom Server gespeicherte Herkunft (data-coordinate-source). Fehlt sie
  // (neuer Block, Formularfehler), wird wie bisher verglichen: weichen die Koordinaten vom
  // Katalog ab oder steht das Objekt nicht im Katalog, wird angehakt. Fehlende Koordinaten
  // werden aus dem Katalog ergänzt; ein gespeicherter Objekttyp bleibt unverändert.
  function lookupSavedTargets() {
    document.querySelectorAll(FIELD).forEach(field => {
      const block = field.closest('.position-block');
      const query = baseName(field.value);
      if (!block) return;
      const source = block.dataset.coordinateSource || '';
      if (source === 'user') showOwnCoordinates(block);
      if (!query) {
        if (!source && hasCoordinates(block)) showOwnCoordinates(block);
        return;
      }
      search(field, query, true).then(found => {
        if (baseName(field.value) !== query) return;
        if (!found.length) {
          if (!source && hasCoordinates(block)) showOwnCoordinates(block);
          return;
        }
        const entry = found[0];
        rememberCatalogue(field, query, entry);
        if (!hasCoordinates(block)) applyCoordinates(block, entry);
        else if (!source && !matchesCatalogue(block, entry)) showOwnCoordinates(block);
        syncMarker(block);
        const select = block.querySelector('.objecttype_box');
        if (select && !select.value) applyObjecttype(block, entry);
        setInfo(block, entry.long_name || '', false);
      }).catch(() => {
        // Katalog nicht erreichbar
        if (!source && hasCoordinates(block)) showOwnCoordinates(block);
      });
    });
  }

  // Haken "Eigene Koordinaten" geändert: "(*)" am Objektnamen anpassen. Entfernt: wieder die
  // Katalogkoordinaten verwenden bzw. ohne Katalogtreffer die Koordinaten leeren
  document.addEventListener('change', (e) => {
    if (!e.target.matches?.('.coord-toggle')) return;
    const block = e.target.closest('.position-block');
    syncMarker(block);
    if (e.target.checked) return;
    const field = block?.querySelector(FIELD);
    if (!field || coordinatesLocked(block)) return;
    const query = baseName(field.value);
    if (!query) {
      clearCatalogueCoordinates(block);
      return;
    }
    search(field, query, true).then(found => {
      if (e.target.checked || baseName(field.value) !== query) return;
      if (found.length) applyCoordinates(block, found[0]);
      else clearCatalogueCoordinates(block);
    }).catch(() => {});
  });

  // Koordinaten geändert (von Hand oder aus dem Katalog): "(*)" neu bestimmen
  const syncMarkerOfCoordinates = (e) => {
    if (e.target.closest?.('.coord-fields')) syncMarker(e.target.closest('.position-block'));
  };
  document.addEventListener('input', syncMarkerOfCoordinates);
  document.addEventListener('change', syncMarkerOfCoordinates);
  document.addEventListener('coordinates-changed', (e) => syncMarker(e.target.closest?.('.position-block')));

  window.addEventListener('resize', hideList);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', lookupSavedTargets);
  } else {
    lookupSavedTargets();
  }
})();

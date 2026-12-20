/* =====================================================================
 * edit-pos.js
 * Gemeinsame Logik für den Positions-Block-Editor.
 *
 * Wird von beiden Seiten verwendet:
 *   - webapp/orders/templates/edit_order_pos.html      (Antrag)
 *   - webapp/main/templates/observation_feedback.html  (Rückmeldung)
 *
 * Die Seite liefert das Formular <form id="edit-pos-form"> mit dem
 * Attribut data-filtersets-url sowie das Element #positions-root.
 * Alle Funktionen sind DOM-getrieben und brauchen keine Konfiguration.
 * ===================================================================== */

/* ===================== Expert Fields (safe + disables hidden required) ===================== */
function setExpertFieldsEnabled(enabled) {
  document.querySelectorAll('.expert-field').forEach(cell => {
    cell.classList.toggle('visible', enabled);
    cell.querySelectorAll('input, select, textarea').forEach(ctrl => {
      if (!enabled) {
        ctrl.disabled = true;
        ctrl.removeAttribute('required');
      } else {
        ctrl.disabled = false;
      }
    });
  });
}

function toggleExpertFields() {
  const expertSwitch = document.getElementById('expert_switch');
  if (!expertSwitch) {
    setExpertFieldsEnabled(false);
    return;
  }
  setExpertFieldsEnabled(expertSwitch.checked);
  const coordBtn = document.getElementById('coord-btn');
  if (coordBtn) coordBtn.classList.toggle('visible', expertSwitch.checked);
}

/* ===================== Block-Reihenfolge ===================== */
function updateBlockMoveButtons() {
  const blocks = document.querySelectorAll('#positions-root .position-block');
  const show = blocks.length >= 2;

  const moveUp = document.getElementById('move-up');
  const moveDown = document.getElementById('move-down');
  const deleteActive = document.getElementById('delete-active');

  if (moveUp) moveUp.style.display = show ? '' : 'none';
  if (moveDown) moveDown.style.display = show ? '' : 'none';
  if (deleteActive) deleteActive.style.display = show ? '' : 'none';
}

function renumberAllBlocks() {
  const blocks = document.querySelectorAll('#positions-root .position-block');
  blocks.forEach((block, idx) => {
    block.dataset.index = String(idx); // 0..n (für block_no im Flatten)
  });
}

/* ===================== Block active selection ===================== */
function getActiveBlock() {
  return document.querySelector('#positions-root .position-block.active')
      || document.querySelector('#positions-root .position-block');
}

function setActive(block) {
  document.querySelectorAll('#positions-root .position-block').forEach(b => {
    b.classList.remove('active','border-primary');
    b.classList.add('border-transparent');
    b.setAttribute('aria-selected','false');
    const badge = b.querySelector('.active-badge');
    if (badge) badge.classList.add('d-none');
  });
  if (block) {
    block.classList.add('active','border-primary');
    block.classList.remove('border-transparent');
    block.setAttribute('aria-selected','true');
    const badge = block.querySelector('.active-badge');
    if (badge) badge.classList.remove('d-none');
  }
}

/* ===================== Activate block on click / focus ===================== */
function registerActiveBlockHandlers() {
  const root = document.getElementById('positions-root');
  if (!root) return;

  // Klick irgendwo im Block -> aktiv
  root.addEventListener('click', (e) => {
    const block = e.target.closest('.position-block');
    if (!block) return;
    setActive(block);
  });

  // Tastatur-Fokus (tabindex ist schon gesetzt) -> aktiv
  root.addEventListener('focusin', (e) => {
    const block = e.target.closest('.position-block');
    if (!block) return;
    setActive(block);
  });
}

/* ===================== Clone / Clear block ===================== */
function deepCloneBlock(block) {
  const clone = block.cloneNode(true);
  const src = block.querySelectorAll('input, textarea, select');
  const dst = clone.querySelectorAll('input, textarea, select');
  src.forEach((s, i) => {
    const d = dst[i]; if (!d) return;
    if (s.type === 'checkbox' || s.type === 'radio') d.checked = s.checked;
    else if (s.tagName.toLowerCase() === 'select') d.selectedIndex = s.selectedIndex;
    else d.value = s.value;
  });
  return clone;
}

/* Klone eine einzelne Zeile (<tr> aus rows-body) inkl. aller Feldwerte. */
function deepCloneRow(row) {
  const clone = row.cloneNode(true);
  const src = row.querySelectorAll('input, textarea, select');
  const dst = clone.querySelectorAll('input, textarea, select');
  src.forEach((s, i) => {
    const d = dst[i]; if (!d) return;
    if (s.type === 'checkbox' || s.type === 'radio') d.checked = s.checked;
    else if (s.tagName.toLowerCase() === 'select') d.selectedIndex = s.selectedIndex;
    else d.value = s.value;
  });
  return clone;
}

function clearBlockInputs(block) {
  block.querySelectorAll('input, textarea').forEach(i => {
    if (i.type === 'checkbox' || i.type === 'radio') i.checked = false;
    else i.value = '';
  });
  block.querySelectorAll('select').forEach(s => s.selectedIndex = 0);
  // Beobachtungszeitraum des kopierten Blocks vergessen (target-visibility.js)
  for (const key of ['windowStart', 'windowEnd', 'windowNone']) delete block.dataset[key];
}

/* ===================== Move / Copy / Delete ===================== */
function moveBlockUp(block) {
  const prev = block.previousElementSibling;
  if (prev && prev.classList.contains('position-block')) {
    block.parentNode.insertBefore(block, prev);
  }
}

function moveBlockDown(block) {
  const next = block.nextElementSibling;
  if (next && next.classList.contains('position-block')) {
    block.parentNode.insertBefore(next, block);
  }
}

function deleteBlock(block) {
  const root = document.getElementById('positions-root');
  const blocks = root.querySelectorAll('.position-block');
  if (blocks.length <= 1) return;
  const next = block.nextElementSibling || block.previousElementSibling;
  block.remove();
  if (next && next.classList.contains('position-block')) setActive(next);
}

/* ===================== Telescope -> Filtersets ===================== */
function registerTelescopeBoxListeners(context = document) {
  const selects = context.querySelectorAll('.telescope_box');
  selects.forEach(select => {
    if (select._telescopeChangeListener) {
      select.removeEventListener('change', select._telescopeChangeListener);
    }
    const listener = function() {
      const block = this.closest('.position-block');
      if (!block) return;

      // Block-weit: wir nehmen alle filterset_box im Block
      const filtersetSelects = block.querySelectorAll('.filterset_box');
      if (filtersetSelects.length === 0) return;

      fetch(document.getElementById('edit-pos-form').dataset.filtersetsUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content
        },
        body: JSON.stringify({ telescope_id: this.value })
      })
      .then(r => r.json())
      .then(options => {
        // Wichtig: alle Selects in diesem Block updaten
        filtersetSelects.forEach(filtersetSelect => {
          filtersetSelect.innerHTML = '';
          options.forEach(opt => {
            const o = document.createElement('option');
            o.value = opt.id;
            o.textContent = opt.name;
            // Anzahl Filter im Filterset, z. B. für exposure-times.js
            if (opt.quantity) o.dataset.quantity = opt.quantity;
            filtersetSelect.appendChild(o);
          });
          // neue Auswahl melden (z. B. für die Zeitberechnung)
          filtersetSelect.dispatchEvent(new Event('change', { bubbles: true }));
        });
      });
    };
    select._telescopeChangeListener = listener;
    select.addEventListener('change', listener);
  });
}

/* ===================== Coord toggle + write target_coordinates ===================== */
function clampCoordinateValue(input, min, max) {
  if (!input || input.value === '') return;

  const value = Number(input.value);
  if (Number.isNaN(value)) {
    input.value = '';
    return;
  }

  if (value < min) input.value = min;
  if (value > max) input.value = max;
}

function pad2(v){ v=String(v??'').trim(); if(v==='') return '00'; return v.padStart(2,'0'); }

function padSec(v){
  if(v===''||v==null) return '00.00';
  const n=Number(v); if(Number.isNaN(n)) return '00.00';
  return n.toFixed(2).padStart(5,'0');
}

/* Schreibe die Koordinaten aus den Feldern in alle Zeilen des Blocks, unabhängig vom
   Haken "Eigene Koordinaten" (die Felder füllt auch der Objektkatalog):
   - geformatete Zeichenkette nach target_coordinates
   - rohe Werte in die versteckten Felder (ra_h, ra_m, ra_s, dec_sign, dec_d, dec_m, dec_s),
     falls sie existieren (nur auf der Rückmeldeseite vorhanden) */
function updateTargetCoordinates(block) {
  if (!block) return;

  const values = {
    ra_h: block.querySelector('.ra-h')?.value ?? '',
    ra_m: block.querySelector('.ra-m')?.value ?? '',
    ra_s: block.querySelector('.ra-s')?.value ?? '',
    dec_sign: block.querySelector('.dec-sign')?.value || '+',
    dec_d: block.querySelector('.dec-d')?.value ?? '',
    dec_m: block.querySelector('.dec-m')?.value ?? '',
    dec_s: block.querySelector('.dec-s')?.value ?? ''
  };

  const hasCoordinates = [
    values.ra_h,
    values.ra_m,
    values.ra_s,
    values.dec_d,
    values.dec_m,
    values.dec_s
  ].some(value => value !== '');

  if (!hasCoordinates) return;

  const ra = (
    `${pad2(values.ra_h)}:` +
    `${pad2(values.ra_m)}:` +
    `${padSec(values.ra_s)}`
  );

  const dec = (
    `${values.dec_sign}${pad2(values.dec_d)}:` +
    `${pad2(values.dec_m)}:` +
    `${padSec(values.dec_s)}`
  );

  block.querySelectorAll('tbody.rows-body tr.pos-row')
    .forEach(row => {
      const coordinates = row.querySelector(
        '[name$="-target_coordinates"]'
      );

      if (coordinates) {
        coordinates.value = `${ra} ${dec}`;
      }

      Object.entries(values).forEach(([name, value]) => {
        const field = row.querySelector(
          `[name$="-${name}"]`
        );

        if (field) {
          field.value = value;
        }
      });
    });
}

/* Koordinatenfelder und target_coordinates aller Zeilen des Blocks leeren,
   z. B. wenn das Objekt nicht (mehr) im Katalog steht */
function clearTargetCoordinates(block) {
  if (!block) return;
  block.querySelectorAll('.coord-fields input').forEach(el => { el.value = ''; });
  const sign = block.querySelector('.dec-sign');
  if (sign) sign.value = '+';
  block.querySelectorAll('tbody.rows-body tr.pos-row [name$="-target_coordinates"]')
    .forEach(el => { el.value = ''; });
}

function parseTargetCoordinates(val) {
  // erwartet: "HH:MM:SS.ss +DD:MM:SS.ss" (oder -DD...)
  if (!val) return null;
  const s = String(val).trim().replace(/\s+/g, ' ');
  // erlaubt Sekunden mit/ohne Dezimalteil
  const m = s.match(/^(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*([+\-])\s*(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/);
  if (!m) return null;

  return {
    ra_h: m[1], ra_m: m[2], ra_s: m[3],
    dec_sign: m[4],
    dec_d: m[5], dec_m: m[6], dec_s: m[7],
  };
}

function initCoordUIFromSaved(block) {
  if (!block) return;

  // 1) Hat der Server die Felder schon aus ra_h … dec_s gefüllt (position_block.html)?
  const filledByServer = ['.ra-h', '.ra-m', '.dec-d', '.dec-m']
    .some(sel => (block.querySelector(sel)?.value ?? '') !== '');

  if (!filledByServer) {
    // 2) sonst den gespeicherten Text aus dem WTForms-Feld holen (erste Zeile im Block),
    //    z. B. nach einem Formularfehler, bei dem nur target_coordinates mitkommt
    const firstRow = block.querySelector('tbody.rows-body tr.pos-row');
    const targetField = firstRow?.querySelector('input[name$="-target_coordinates"]');
    const saved = targetField?.value?.trim();
    if (!saved) return; // nichts gespeichert -> nichts initialisieren

    const p = parseTargetCoordinates(saved);
    if (!p) return;

    // 3) UI-Felder setzen
    const setVal = (sel, v) => {
      const el = block.querySelector(sel);
      if (el) el.value = v;
    };

    setVal('.ra-h', p.ra_h);
    setVal('.ra-m', p.ra_m);
    setVal('.ra-s', p.ra_s);
    setVal('.dec-sign', p.dec_sign);
    setVal('.dec-d', p.dec_d);
    setVal('.dec-m', p.dec_m);
    setVal('.dec-s', p.dec_s);
  }

  // 4) Toggle + Sichtbarkeit aktivieren. Mit Objektkatalog (target-autocomplete.js)
  //    entscheidet dieser: Haken nur, wenn die Koordinaten nicht aus dem Katalog stammen.
  if (block.querySelector('.target_input[data-catalogue-url]')) return;
  const toggle = block.querySelector('.coord-toggle');
  const coords = block.querySelector('.coord-fields');
  if (toggle) toggle.checked = true;
  if (coords) coords.classList.remove('d-none');
}

function initAllBlocksCoordUI() {
  document.querySelectorAll('#positions-root .position-block').forEach(block => {
    initCoordUIFromSaved(block);
  });
}

document.addEventListener('change', (e) => {
  if (e.target.classList.contains('coord-toggle')) {
    const block = e.target.closest('.position-block');
    const coords = block?.querySelector('.coord-fields');
    if (coords) coords.classList.toggle('d-none', !e.target.checked);
  }
});

document.addEventListener('input', (e) => {
  const block = e.target.closest('.position-block');
  if (!block) return;
  if (e.target.classList.contains('ra-h')) {
    clampCoordinateValue(e.target, 0, 23);
  }

  if (e.target.classList.contains('ra-m')) {
    clampCoordinateValue(e.target, 0, 59);
  }

  if (e.target.classList.contains('ra-s')) {
    clampCoordinateValue(e.target, 0, 59.999);
  }

  if (e.target.classList.contains('dec-d')) {
    clampCoordinateValue(e.target, 0, 90);
  }

  if (e.target.classList.contains('dec-m')) {
    clampCoordinateValue(e.target, 0, 59);
  }

  if (e.target.classList.contains('dec-s')) {
    clampCoordinateValue(e.target, 0, 59.999);
  }
  if (
    e.target.classList.contains('ra-h') ||
    e.target.classList.contains('ra-m') ||
    e.target.classList.contains('ra-s') ||
    e.target.classList.contains('dec-sign') ||
    e.target.classList.contains('dec-d') ||
    e.target.classList.contains('dec-m') ||
    e.target.classList.contains('dec-s')
  ) {
    updateTargetCoordinates(block);
  }
});

/* ===================== Toolbar buttons ===================== */
document.getElementById('move-up')?.addEventListener('click', () => {
  const b = getActiveBlock(); if (!b) return;
  moveBlockUp(b); setActive(b); renumberAllBlocks();
});

document.getElementById('move-down')?.addEventListener('click', () => {
  const b = getActiveBlock(); if (!b) return;
  moveBlockDown(b); setActive(b); renumberAllBlocks();
});

document.getElementById('copy-active')?.addEventListener('click', () => {
  const b = getActiveBlock(); if (!b) return;
  const clone = deepCloneBlock(b);
  b.after(clone);
  registerTelescopeBoxListeners(clone);
  setActive(clone);
  updateBlockMoveButtons();
  renumberAllBlocks();
  renumberRowsInAllBlocks();
});

document.getElementById('add-new')?.addEventListener('click', () => {
  const tmpl = document.querySelector('#positions-root .position-block');
  if (!tmpl) return;
  const blank = tmpl.cloneNode(true);
  const rows = blank.querySelectorAll('tbody.rows-body tr.pos-row');

  rows.forEach((row, index) => {
    if (index > 0) {
      row.remove();
    }
  });
  clearBlockInputs(blank);
  document.getElementById('positions-root').appendChild(blank);
  registerTelescopeBoxListeners(blank);
  const telescopeSelect = blank.querySelector('.telescope_box');
  if (telescopeSelect) telescopeSelect.dispatchEvent(new Event('change'));
  setActive(blank);
  renumberAllBlocks();
  updateBlockMoveButtons();
  renumberRowsInAllBlocks();
});

document.getElementById('delete-active')?.addEventListener('click', () => {
  const b = getActiveBlock(); if (!b) return;
  if (!confirm('Wirklich löschen?')) return;
  deleteBlock(b);
  renumberAllBlocks();
  updateBlockMoveButtons();
  renumberRowsInAllBlocks();
});

/* ===================== Reorder rows within blocks ===================== */
function renumberRowsInAllBlocks() {
  document.querySelectorAll('#positions-root .position-block').forEach(block => {
    const rows = block.querySelectorAll('tbody.rows-body tr.pos-row');
    const show = rows.length >= 2;
    rows.forEach((row, i) => {
      row.dataset.rowInBlock = String(i + 1); // 1..n
      const moveUp = row.querySelector('[data-row-move="up"]');
      const moveDown = row.querySelector('[data-row-move="down"]');
      const deleteRow = row.querySelector('[data-row-delete]');

      if (moveUp) moveUp.style.display = show ? '' : 'none';
      if (moveDown) moveDown.style.display = show ? '' : 'none';
      if (deleteRow) deleteRow.style.display = show ? '' : 'none';
    });
  });
}

/* ===================== Row ops (add/copy/move/delete) ===================== */
(function () {
  function clearRow(row) {
    row.querySelectorAll('input, select, textarea').forEach(el => {
      if (el.type === 'checkbox' || el.type === 'radio') el.checked = false;
      else if (el.tagName === 'SELECT') el.selectedIndex = 0;
      else el.value = '';
    });
  }

  document.addEventListener('click', function (e) {
    const btn = e.target.closest('button');
    if (!btn) return;

    const isRowBtn =
      btn.hasAttribute('data-row-add') ||
      btn.hasAttribute('data-row-copy') ||
      btn.hasAttribute('data-row-delete') ||
      btn.hasAttribute('data-row-move');

    if (!isRowBtn) return;

    const row = btn.closest('tr');
    const tbody = btn.closest('tbody');
    if (!row || !tbody) return;

    // COPY
    if (btn.hasAttribute('data-row-copy')) {
      const clone = deepCloneRow(row);
      row.after(clone);
      renumberRowsInAllBlocks();
      return;
    }

    // DELETE
    if (btn.hasAttribute('data-row-delete')) {
      const rows = tbody.querySelectorAll('tr');
      if (rows.length <= 1) return;
      row.remove();
      renumberRowsInAllBlocks();
      return;
    }

    // MOVE
    const mv = btn.getAttribute('data-row-move');
    if (mv === 'up') {
      const prev = row.previousElementSibling;
      if (prev) tbody.insertBefore(row, prev);
      renumberRowsInAllBlocks();
      return;
    }
    if (mv === 'down') {
      const next = row.nextElementSibling;
      if (next) tbody.insertBefore(next, row);
      renumberRowsInAllBlocks();
      return;
    }

    // ADD
    if (btn.hasAttribute('data-row-add')) {
      const last = tbody.querySelector('tr:last-child');
      if (!last) return;
      const clone = last.cloneNode(true);
      clearRow(clone);
      tbody.appendChild(clone);
      renumberRowsInAllBlocks();
      return;
    }
  });
})();

/* ===================== Flatten blocks to hidden inputs ===================== */
(function () {
  function fieldKeyFromName(name) {
    const m = String(name || '').match(/^positions-\d+-(.+)$/);
    return m ? m[1] : null;
  }

  function addHidden(container, name, value) {
    const inp = document.createElement('input');
    inp.type = 'hidden';
    inp.name = name;
    inp.value = value ?? '';
    container.appendChild(inp);
  }

  function readValue(el) {
    if (!el) return '';
    if (el.type === 'checkbox') return el.checked ? 'y' : '';
    return el.value ?? '';
  }

  function flattenAllBlocksToHidden() {
    const form = document.getElementById('edit-pos-form');
    if (!form) return;

    const hidden = document.getElementById('flatten-hidden');
    if (!hidden) return;

    hidden.innerHTML = '';

    const blocks = document.querySelectorAll('#positions-root .position-block');
    let globalIdx = 0;

    blocks.forEach((block, blockIdx) => {
      const telSel = block.querySelector('select.telescope_box');
      const targetInp = block.querySelector('.target_input') || block.querySelector('input[name$="-target"]');

      const telescopeVal = readValue(telSel);
      const targetVal = readValue(targetInp);
      // Lights-Ordner (nur auf der Rückmeldeseite vorhanden)
      const lightsInp = block.querySelector('.lights_path_input');
      // Objekttyp und Mosaik-Panel je Block (nur im Antrag vorhanden)
      const objecttypeSel = block.querySelector('.objecttype_box');
      const panelInp = block.querySelector('.mosaic_panel_input');

      // block_no in DB ist INTEGER NOT NULL (Default 1) -> wir schicken 1..n
      const idx0 = Number(block.dataset.index ?? blockIdx) || 0;
      const blockNo = idx0 + 1;

      const rows = block.querySelectorAll('tbody.rows-body tr.pos-row');

      rows.forEach((row, rowIdx) => {
        // row_in_block in DB ist INTEGER NOT NULL (Default 1) -> wir schicken 1..n
        const rowInBlock = Number(row.dataset.rowInBlock ?? row.dataset.rowInblock ?? (rowIdx + 1)) || (rowIdx + 1);

        const controls = row.querySelectorAll('input[name], select[name], textarea[name]');

        // telescope/target pro Zeile mitschicken
        addHidden(hidden, `positions-${globalIdx}-telescope_id`, telescopeVal);
        addHidden(hidden, `positions-${globalIdx}-target`, targetVal);

        if (lightsInp) {
          // Lights-Ordner gilt für alle Zeilen des Blocks
          addHidden(hidden, `positions-${globalIdx}-lights_path`, readValue(lightsInp));
        }
        if (objecttypeSel) {
          addHidden(hidden, `positions-${globalIdx}-target_objecttype`, readValue(objecttypeSel));
        }
        if (panelInp) {
          // Panelnummer des Blocks in jede Zeile; Mosaik genau dann, wenn sie > 0 ist
          const panel = readValue(panelInp).trim();
          addHidden(hidden, `positions-${globalIdx}-mosaic_panel`, panel);
          addHidden(hidden, `positions-${globalIdx}-mosaic`, Number(panel) > 0 ? 'y' : '');
        }

        // <<< WICHTIG: Block/Row für UI-Rekonstruktion >>>
        addHidden(hidden, `positions-${globalIdx}-block_no`, String(blockNo));
        addHidden(hidden, `positions-${globalIdx}-row_in_block`, String(rowInBlock));

        controls.forEach((el) => {
          const key = fieldKeyFromName(el.name);
          if (!key) return;
          if (key === 'telescope_id' || key === 'target' || key === 'lights_path') return;
          if (objecttypeSel && key === 'target_objecttype') return;
          if (panelInp && (key === 'mosaic_panel' || key === 'mosaic')) return;
          if (key === 'block_no' || key === 'row_in_block') return; // doppelt vermeiden (falls irgendwann gerendert)
          addHidden(hidden, `positions-${globalIdx}-${key}`, readValue(el));
        });

        globalIdx += 1;
      });
    });

    // Original positions-* deaktivieren
    document.querySelectorAll('#positions-root input[name^="positions-"], #positions-root select[name^="positions-"], #positions-root textarea[name^="positions-"]')
      .forEach(el => { el.disabled = true; });

    // Header telescope/target wieder aktivieren
    document.querySelectorAll('#positions-root select.telescope_box, #positions-root .target_input, #positions-root input[name$="-target"]')
      .forEach(el => { el.disabled = false; });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('edit-pos-form');
    if (!form) return;

    form.addEventListener('submit', () => {
      renumberAllBlocks();
      renumberRowsInAllBlocks();

      // Koordinaten aller Blöcke synchronisieren, bevor flatten läuft
      document.querySelectorAll('#positions-root .position-block')
        .forEach(block => {
          updateTargetCoordinates(block);
        });

      flattenAllBlocksToHidden();
    }, true);
  });

  window.addEventListener('DOMContentLoaded', () => {
    toggleExpertFields();
    registerTelescopeBoxListeners();

    // >>> KORREKTUR: Active-Block-Handler registrieren <<<
    registerActiveBlockHandlers();

    setActive(getActiveBlock());
    renumberAllBlocks();
    updateBlockMoveButtons();
    renumberRowsInAllBlocks();

      // >>> gespeicherte Koordinaten in Felder zurückschreiben <<<
    initAllBlocksCoordUI();

    const expertSwitch = document.getElementById('expert_switch');
    if (expertSwitch) expertSwitch.addEventListener('change', toggleExpertFields);
  });
})();

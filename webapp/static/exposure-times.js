/* ===================== Zeit je Zeile, Gesamtzeit und Ablauf der Nacht im Antragsformular ===================== */
// Liest das Antragsformular ein, berechnet den Ablauf mit Schedule.plan (schedule.js) und
// zeigt ihn mit ScheduleView (schedule-view.js) an. Die Regeln des Ablaufs stehen in
// schedule.js.
//
// Pro Zeile: Anzahl Bilder × Belichtungszeit (= Zeit je Filter) und bei mehreren Filtern im
// Filterset zusätzlich die Gesamtzeit der Zeile (Zelle .row-time). Unter jedem Block die
// Gesamtzeit (.block-total) und der geplante Zeitraum (.block-schedule), unter allen Blöcken
// die Gesamtzeit des Antrags (#order-total). Die Blöcke laufen in der angezeigten Reihenfolge
// (Blöcke und Filter sind verschiebbar). Abschicken bleibt in jedem Fall möglich.
//
// Quellen im Formular:
//   * Nacht: data-night-start/-end (ms) und data-night-tz von #astro-night (edit_order_pos.html)
//   * Beobachtungszeitraum je Block: data-window-start/-end bzw. data-window-none
//     (target-visibility.js)
//   * Anzahl Filter je Filterset: beim Laden data-filterset-quantities von #positions-root,
//     nach einem Teleskopwechsel data-quantity der Optionen (edit-pos.js)
// Braucht schedule.js und schedule-view.js.
(function () {
  const root = document.getElementById('positions-root');
  if (!root || !root.dataset.filtersetQuantities) return;
  let quantities = {};
  try { quantities = JSON.parse(root.dataset.filtersetQuantities); } catch (e) { /* leer lassen */ }
  const totals = document.getElementById('order-total');
  const night = document.getElementById('astro-night');
  const view = window.ScheduleView;

  // Zahl aus einem data-Attribut, null wenn leer oder ungültig
  function dataNumber(el, key) {
    const n = Number(el?.dataset[key]);
    return el?.dataset[key] && Number.isFinite(n) ? n : null;
  }

  // Astronomische Nacht {start, end, tz} in ms, null wenn unbekannt
  function nightWindow() {
    const start = dataNumber(night, 'nightStart');
    const end = dataNumber(night, 'nightEnd');
    return start !== null && end !== null && end > start
      ? { start, end, tz: night.dataset.nightTz || '' } : null;
  }

  // Beobachtungszeitraum eines Blocks: {start, end}, 'none' (nicht über 30° in der Nacht)
  // oder null (unbekannt)
  function blockWindow(block) {
    if (block.dataset.windowNone) return 'none';
    const start = dataNumber(block, 'windowStart');
    const end = dataNumber(block, 'windowEnd');
    return start !== null && end !== null ? { start, end } : null;
  }

  // Wert eines Zahlenfeldes, 0 bei leer oder ungültig
  function positiveInt(input) {
    const n = parseInt(input?.value, 10);
    return Number.isFinite(n) && n > 0 ? n : 0;
  }

  // Zahl aus einem Feld des Blocks, 0 bei leer oder ungültig
  function numberIn(block, selector) {
    const n = parseFloat(block.querySelector(selector)?.value);
    return Number.isFinite(n) ? n : 0;
  }

  // Anzahl Filter des gewählten Filtersets einer Zeile, mindestens 1
  function quantityOf(row) {
    const select = row.querySelector('select.filterset_box');
    const fromOption = parseInt(select?.selectedOptions[0]?.dataset.quantity, 10);
    if (fromOption > 0) return fromOption;
    return quantities[select?.value] || 1;
  }

  // Zeit je Filter einer Zeile in Sekunden
  function perFilterSeconds(row) {
    return positiveInt(row.querySelector('[name$="-exposure_count"]'))
         * positiveInt(row.querySelector('[name$="-exposure_time"]'));
  }

  // Ziel eines Blocks für Schedule.plan: Koordinaten in Grad, sobald ein Koordinatenfeld
  // ausgefüllt ist (leere Felder zählen als 0), dazu Mosaik-Panel und Objektname
  function targetOf(block) {
    const filled = [...block.querySelectorAll('.coord-fields input')].some(el => el.value !== '');
    let ra = null;
    let dec = null;
    if (filled) {
      ra = (numberIn(block, '.ra-h') * 3600 + numberIn(block, '.ra-m') * 60 + numberIn(block, '.ra-s')) / 240;
      const sign = block.querySelector('.dec-sign')?.value === '-' ? -1 : 1;
      dec = sign * (numberIn(block, '.dec-d') * 3600 + numberIn(block, '.dec-m') * 60
                    + numberIn(block, '.dec-s')) / 3600;
    }
    return {
      ra,
      dec,
      panel: block.querySelector('.mosaic_panel_input')?.value || '',
      name: block.querySelector('.target_input')?.value || '',
    };
  }

  // Eingabe für Schedule.plan aus dem Formular; schreibt nebenbei die Zeit je Zeile
  function readForm() {
    const blocks = [];
    root.querySelectorAll('.position-block').forEach(block => {
      let seconds = 0;
      block.querySelectorAll('tr.pos-row').forEach(row => {
        const perFilter = perFilterSeconds(row);
        const quantity = quantityOf(row);
        seconds += perFilter * quantity;
        const cell = row.querySelector('.row-time');
        if (cell) view.renderRowTime(cell, perFilter, quantity);
      });
      blocks.push({
        element: block,
        seconds,
        telescope: block.querySelector('select.telescope_box')?.value || '',
        target: targetOf(block),
        window: blockWindow(block),
      });
    });
    return { night: nightWindow(), blocks };
  }

  // alle Zeilen, Blöcke und den Ablauf neu berechnen und anzeigen
  function updateExposureTimes() {
    const input = readForm();
    const result = window.Schedule.plan(input);
    input.blocks.forEach(({ element }, i) => {
      const total = element.querySelector('.block-total');
      if (total) view.renderBlockTotal(total, result.blocks[i]);
      const schedule = element.querySelector('.block-schedule');
      if (schedule) view.renderBlockSchedule(schedule, result.blocks[i], result.night);
    });
    if (totals) view.renderOrderTotal(totals, result);
  }

  root.addEventListener('input', updateExposureTimes);
  root.addEventListener('change', updateExposureTimes);
  document.addEventListener('astro-night-change', updateExposureTimes);
  // Koordinaten aus dem Katalog ändern das Ziel, die Sichtbarkeit den Zeitraum eines Blocks
  root.addEventListener('coordinates-changed', updateExposureTimes);
  root.addEventListener('visibility-change', updateExposureTimes);
  // Zeilen/Blöcke kopieren, löschen, hinzufügen und verschieben ändern Summe und Ablauf.
  // Änderungen in den Zeit-Anzeigen selbst ignorieren, sonst Endlosschleife.
  new MutationObserver(records => {
    if (records.some(r => !r.target.closest?.('.row-time, .block-total, .block-schedule'))) updateExposureTimes();
  }).observe(root, { childList: true, subtree: true });
  updateExposureTimes();
})();

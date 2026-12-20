/* ===================== Sichtbarkeit: Zeitraum über 30° ===================== */
// Aus den Koordinaten eines Blocks (J2000), Observatorium und Datum berechnet der
// Server, wann das Objekt am Standort mindestens 30° über dem Horizont steht und
// welcher Teil davon in die astronomische Nacht fällt. Angezeigt wird das im
// Element .target-visibility des Blocks; dessen data-url nennt den Endpunkt.
// Andere Skripte melden geänderte Koordinaten mit dem Ereignis "coordinates-changed"
// am Block (z. B. target-autocomplete.js).
// Den Beobachtungszeitraum legt das Skript am Block ab (data-window-start/-end in ms seit
// 1970, data-window-none="1" ohne Zeitraum in der Nacht) und meldet jede Änderung mit
// "visibility-change" am Block (exposure-times.js).
(function () {
  const DELAY_MS = 400;
  const dateInput = document.querySelector('input[name="head-request_date"]');
  const observatory = document.getElementById('observatory_select');
  const timers = new WeakMap();
  // zuletzt abgefragte Parameter je Block. Eine WeakMap statt data-Attribut: verschobene
  // Blöcke behalten ihr Ergebnis, kopierte Blöcke (cloneNode) fehlen darin und rechnen neu.
  const queries = new WeakMap();

  // zweistellig mit führender Null
  const pad = (value, width = 2) => String(value).padStart(width, '0');

  // Koordinaten aus den Eingabefeldern des Blocks, sonst aus target_coordinates
  function coordinatesOf(block) {
    const value = sel => block.querySelector(sel)?.value.trim() ?? '';
    const [rh, rm, rs, dd, dm, ds] = ['.ra-h', '.ra-m', '.ra-s', '.dec-d', '.dec-m', '.dec-s'].map(value);
    if ([rh, rm, dd, dm].every(v => v !== '')) {
      const sign = value('.dec-sign') === '-' ? '-' : '+';
      return {
        ra: `${pad(rh)}:${pad(rm)}:${Number(rs || 0).toFixed(2).padStart(5, '0')}`,
        dec: `${sign}${pad(dd)}:${pad(dm)}:${Number(ds || 0).toFixed(2).padStart(5, '0')}`,
      };
    }
    const firstRow = block.querySelector('tbody.rows-body tr.pos-row');
    const saved = firstRow?.querySelector('input[name$="-target_coordinates"]')?.value.trim() || '';
    const parts = saved.split(/\s+/);
    return parts.length === 2 && parts.every(p => /^[+-]?\d+:\d+:\d+(\.\d+)?$/.test(p))
      ? { ra: parts[0], dec: parts[1] } : null;
  }

  // text: einfacher String oder Liste von Zeilen; eine Zeile ist eine Liste von
  // Teilen (String oder {bold: String}). Umgebrochen wird nur zwischen den Teilen.
  // shownQuery: Parameter des angezeigten Ergebnisses; nur bei einem Ergebnis gesetzt
  function show(block, text, warning, shownQuery) {
    const el = block.querySelector('.target-visibility');
    if (!el) return;
    if (shownQuery) el.dataset.shownQuery = shownQuery;
    else delete el.dataset.shownQuery;
    el.classList.remove('opacity-50');
    el.classList.toggle('text-warning-emphasis', !!warning);
    el.classList.toggle('text-muted', !warning);
    if (!Array.isArray(text)) {
      el.textContent = text;
      return;
    }
    el.replaceChildren(...text.map(parts => {
      const line = document.createElement('div');
      parts.forEach((part, i) => {
        const span = document.createElement(typeof part === 'string' ? 'span' : 'strong');
        span.className = 'text-nowrap';
        // Trenner am Ende des vorigen Teils, damit keine Zeile mit "·" beginnt
        span.textContent = (typeof part === 'string' ? part : part.bold) + (i < parts.length - 1 ? ' ·' : '');
        line.append(span);
        if (i < parts.length - 1) line.append(' ');
      });
      return line;
    }));
  }

  // Beobachtungszeitraum am Block ablegen und melden; v: Antwort der API oder null (unbekannt)
  function setWindow(block, v) {
    const before = [block.dataset.windowStart, block.dataset.windowEnd, block.dataset.windowNone].join('|');
    for (const key of ['windowStart', 'windowEnd', 'windowNone']) delete block.dataset[key];
    if (v && !v.missing_coordinates) {
      const start = Date.parse(v.usable?.start_utc || '');
      const end = Date.parse(v.usable?.end_utc || '');
      if (Number.isFinite(start) && Number.isFinite(end)) {
        block.dataset.windowStart = String(start);
        block.dataset.windowEnd = String(end);
      } else {
        block.dataset.windowNone = '1';
      }
    }
    const after = [block.dataset.windowStart, block.dataset.windowEnd, block.dataset.windowNone].join('|');
    if (after !== before) block.dispatchEvent(new Event('visibility-change', { bubbles: true }));
  }

  // Zeitspanne über der Mindesthöhe als Text; offene Enden reichen über Mittag hinaus
  function span(interval) {
    if (!interval.start && !interval.end) return 'ganztägig';
    if (!interval.start) return `bis ${interval.end}`;
    if (!interval.end) return `ab ${interval.start}`;
    return `${interval.start} – ${interval.end}`;
  }

  // Antwort der API in Anzeigetext und Warnstatus umsetzen
  function describe(v) {
    if (v.missing_coordinates) return [v.warning, true];
    const peak = `höchster Stand in der Nacht ${v.max_altitude}° um ${v.max_time}`;
    const zone = `${v.browser_time ? '' : 'Ortszeit '}(${v.timezone}, ${v.utc_offset})`;
    if (v.above.length === 0) {
      return [[[`Steht nicht höher als ${v.min_altitude}°`, peak, zone]], true];
    }
    const above = `Über ${v.min_altitude}°: ${v.above.map(span).join(', ')}`;
    if (!v.usable) {
      return [[[above, 'nicht während der astronomischen Nacht', peak, zone]], true];
    }
    return [[
      [{ bold: `Beobachtungszeitraum: ${v.usable.start} – ${v.usable.end} (${v.usable.duration} h)` }],
      [above, peak, zone],
    ], false];
  }

  // Sichtbarkeit eines Blocks berechnen lassen und anzeigen
  function update(block) {
    const el = block.querySelector('.target-visibility');
    if (!el?.dataset.url) return;
    const coordinates = coordinatesOf(block);
    if (!coordinates) {
      queries.delete(block);
      show(block, '', false);
      setWindow(block, null);
      return;
    }
    if (!dateInput?.value || !observatory?.value) {
      queries.delete(block);
      show(block, 'Für den Zeitraum über 30° bitte Observatorium und Datum wählen.', false);
      setWindow(block, null);
      return;
    }
    const query = new URLSearchParams({
      observatory_id: observatory.value, date: dateInput.value, ra: coordinates.ra, dec: coordinates.dec,
    }).toString();
    if (queries.get(block) === query) return;  // schon berechnet oder unterwegs
    queries.set(block, query);
    if (el.dataset.shownQuery === query) return;  // Ergebnis steht schon da, z. B. im kopierten Block
    // ein vorhandenes Ergebnis bleibt abgeblendet stehen, bis das neue da ist;
    // der kurze Wechsel auf "wird berechnet" ließ die Anzeige flackern
    if (el.dataset.shownQuery) el.classList.add('opacity-50');
    else show(block, 'Zeitraum über 30° wird berechnet …', false);
    fetch(`${el.dataset.url}?${query}`)
      .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(v => {
        if (queries.get(block) !== query) return;  // inzwischen geändert
        const [text, warning] = describe(v);
        show(block, text, warning, query);
        setWindow(block, v);
      })
      .catch(() => {
        if (queries.get(block) !== query) return;
        queries.delete(block);
        show(block, 'Zeitraum über 30° konnte nicht berechnet werden.', true);
        setWindow(block, null);
      });
  }

  // beim Tippen kurz warten, damit nicht jeder Tastendruck in den Koordinaten rechnet;
  // immediate: sofort rechnen (Laden, Datum, Observatorium, neuer Block)
  function schedule(block, immediate = false) {
    if (!block) return;
    clearTimeout(timers.get(block));
    if (immediate || !coordinatesOf(block)) {
      update(block);  // ohne Koordinaten sofort leeren
      return;
    }
    timers.set(block, setTimeout(() => update(block), DELAY_MS));
  }

  // alle Blöcke sofort neu berechnen, z. B. nach Wechsel von Datum oder Observatorium
  function updateAll() {
    document.querySelectorAll('#positions-root .position-block').forEach(block => schedule(block, true));
  }

  document.addEventListener('input', (e) => {
    if (e.target.closest?.('.coord-fields')) schedule(e.target.closest('.position-block'));
  });
  document.addEventListener('change', (e) => {
    if (e.target.closest?.('.coord-fields')) schedule(e.target.closest('.position-block'));
  });
  document.addEventListener('coordinates-changed', (e) => schedule(e.target.closest?.('.position-block')));
  observatory?.addEventListener('change', updateAll);
  // Der Kalender setzt das Datum ohne Ereignis
  document.getElementById('calendar-container-modal')?.addEventListener('hidden.bs.modal', updateAll);
  // gleich beim Laden aus den gespeicherten Koordinaten rechnen, nicht erst nach allen
  // Bildern; nach initCoordUIFromSaved (edit-pos.js, schreibt sie in die Felder) noch
  // einmal: gleiche Parameter fragen nicht erneut an
  updateAll();
  window.addEventListener('load', updateAll);

  // neue Blöcke rechnen selbst; verschobene (Pfeile) und kopierte mit fertigem Ergebnis
  // behalten ihre Anzeige, statt kurz "wird berechnet" zu zeigen
  const root = document.getElementById('positions-root');
  if (root) {
    new MutationObserver(records => {
      records.forEach(r => r.addedNodes.forEach(node => {
        if (node.classList?.contains('position-block')) schedule(node, true);
      }));
    }).observe(root, { childList: true });
  }
})();

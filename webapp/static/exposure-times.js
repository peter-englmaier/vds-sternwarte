/* ===================== Zeit je Zeile und Gesamtzeit je Block ===================== */
// Pro Zeile: Anzahl Bilder × Belichtungszeit (= Zeit je Filter) und bei mehreren
// Filtern im Filterset zusätzlich die Gesamtzeit der Zeile (Zelle .row-time).
// Unter jedem Block steht die Gesamtzeit aller Aufnahmen dieses Blocks (.block-total).
// Die Anzahl Filter je Filterset steht beim Laden in data-filterset-quantities von
// #positions-root; nach einem Teleskopwechsel in data-quantity der Optionen (edit-pos.js).
(function () {
  const root = document.getElementById('positions-root');
  if (!root || !root.dataset.filtersetQuantities) return;
  let quantities = {};
  try { quantities = JSON.parse(root.dataset.filtersetQuantities); } catch (e) { /* leer lassen */ }

  // Sekunden als h:mm:ss
  function formatDuration(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  // Wert eines Zahlenfeldes, 0 bei leer oder ungültig
  function positiveInt(input) {
    const n = parseInt(input?.value, 10);
    return Number.isFinite(n) && n > 0 ? n : 0;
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

  // alle Zeilen und Blöcke neu berechnen
  function updateExposureTimes() {
    root.querySelectorAll('tr.pos-row').forEach(row => {
      const cell = row.querySelector('.row-time');
      if (!cell) return;
      const perFilter = perFilterSeconds(row);
      const quantity = quantityOf(row);

      // nur neu schreiben, wenn sich etwas geändert hat
      const key = `${perFilter}x${quantity}`;
      if (cell.dataset.timeKey === key) return;
      cell.dataset.timeKey = key;

      if (!perFilter) {
        cell.textContent = '–';
        return;
      }
      const perFilterLine = document.createElement('div');
      perFilterLine.textContent = formatDuration(perFilter) + (quantity > 1 ? ' je Filter' : '');
      const lines = [perFilterLine];
      if (quantity > 1) {
        const totalLine = document.createElement('div');
        totalLine.className = 'fw-bold';
        totalLine.textContent = `${quantity} Filter: ${formatDuration(perFilter * quantity)}`;
        lines.push(totalLine);
      }
      cell.replaceChildren(...lines);
    });

    root.querySelectorAll('.position-block').forEach(block => {
      const el = block.querySelector('.block-total');
      if (!el) return;
      let blockSeconds = 0;
      block.querySelectorAll('tr.pos-row').forEach(row => {
        blockSeconds += perFilterSeconds(row) * quantityOf(row);
      });
      const text = `Gesamtzeit: ${formatDuration(blockSeconds)}`;
      el.classList.toggle('d-none', blockSeconds === 0);
      if (el.textContent !== text) el.textContent = text;
    });
  }

  root.addEventListener('input', updateExposureTimes);
  root.addEventListener('change', updateExposureTimes);
  // Zeilen/Blöcke kopieren, löschen, hinzufügen ändern die Summe.
  // Änderungen in den Zeit-Anzeigen selbst ignorieren, sonst Endlosschleife.
  new MutationObserver(records => {
    if (records.some(r => !r.target.closest?.('.row-time, .block-total'))) updateExposureTimes();
  }).observe(root, { childList: true, subtree: true });
  updateExposureTimes();
})();

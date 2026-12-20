/* ===================== Ablauf der Nacht: Anzeige ===================== */
// Schreibt das Ergebnis von Schedule.plan (schedule.js) in übergebene Elemente. Gemeinsam
// genutzt vom Antragsformular (exposure-times.js) und von Ansichten gespeicherter Anträge.
// Braucht schedule.js.
(function () {
  const { formatDuration, formatClock, BLOCK_TITLES, ORDER_TITLES } = window.Schedule;
  const LEVEL_CSS = { warn: 'text-warning-emphasis', danger: 'text-danger' };

  // Farbe und Tooltip setzen bzw. entfernen
  function applyLevel(el, level, title) {
    el.classList.remove(...Object.values(LEVEL_CSS));
    if (level) el.classList.add(LEVEL_CSS[level]);
    if (title) el.title = title;
    else el.removeAttribute('title');
  }

  // Zeit einer Zeile: Zeit je Filter und bei mehreren Filtern die Gesamtzeit der Zeile
  function renderRowTime(cell, perFilterSeconds, quantity) {
    // nur neu schreiben, wenn sich etwas geändert hat
    const key = `${perFilterSeconds}x${quantity}`;
    if (cell.dataset.timeKey === key) return;
    cell.dataset.timeKey = key;

    if (!perFilterSeconds) {
      cell.textContent = '–';
      return;
    }
    const perFilterLine = document.createElement('div');
    perFilterLine.textContent = formatDuration(perFilterSeconds) + (quantity > 1 ? ' je Filter' : '');
    const lines = [perFilterLine];
    if (quantity > 1) {
      const totalLine = document.createElement('div');
      totalLine.className = 'fw-bold';
      totalLine.textContent = `${quantity} Filter: ${formatDuration(perFilterSeconds * quantity)}`;
      lines.push(totalLine);
    }
    cell.replaceChildren(...lines);
  }

  // Gesamtzeit eines Blocks; Farbe und Tooltip aus seinem Plan (block aus result.blocks)
  function renderBlockTotal(el, block) {
    const text = `Gesamtzeit: ${formatDuration(block.seconds)}`;
    el.classList.toggle('d-none', block.seconds === 0);
    if (el.textContent !== text) el.textContent = text;
    const level = block.plan ? block.plan.level : null;
    applyLevel(el, level, level ? BLOCK_TITLES[block.plan.reason] : null);
  }

  // Geplanter Zeitraum eines Blocks; ohne Plan oder Nacht wird die Zeile ausgeblendet
  function renderBlockSchedule(el, block, night) {
    const plan = block?.plan;
    if (!plan || !night) {
      el.classList.add('d-none');
      el.textContent = '';
      applyLevel(el, null, null);
      return;
    }
    const parts = [];
    if (plan.reason === 'none') {
      parts.push('kein Beobachtungszeitraum in der Nacht');
    } else if (plan.reason === 'missed') {
      parts.push(`kein Beobachtungszeitraum mehr frei (endet ${formatClock(plan.windowEnd, night.tz)})`);
    } else {
      parts.push(`geplant ${formatClock(plan.start, night.tz)} – ${formatClock(plan.end, night.tz)}`);
      if (plan.wait >= 60000) parts.push(`Wartezeit ${formatDuration(plan.wait / 1000)}`);
      if (plan.reason === 'danger') {
        parts.push(plan.missing >= 1000
          ? `${formatDuration(plan.missing / 1000)} nach Ende des Beobachtungszeitraums`
          : 'endet erst mit dem Beobachtungszeitraum');
      }
    }
    el.textContent = parts.join(' · ');
    el.classList.remove('d-none');
    applyLevel(el, plan.level, plan.reason ? BLOCK_TITLES[plan.reason] : null);
  }

  // Gesamtzeit des Antrags mit Hinweis, Wartezeit, nicht einplanbarer Zeit und Restzeit
  function renderOrderTotal(el, result) {
    if (!result.seconds) {
      el.replaceChildren();
      return;
    }
    const line = document.createElement('div');
    line.className = 'order-total-time fw-bold';
    line.append(`Gesamtzeit Antrag: ${formatDuration(result.seconds)}`);
    if (result.hint) {
      const span = document.createElement('span');
      span.className = 'fw-normal';
      span.textContent = ` – ${result.hint}`;
      line.append(span);
    }
    applyLevel(line, result.level, result.title);
    const lines = [line];

    // kleine Zeilen darunter
    const note = (text, css = 'text-muted') => {
      const div = document.createElement('div');
      div.className = `small ${css}`;
      div.textContent = text;
      lines.push(div);
      return div;
    };
    if (result.seconds < result.sequentialSeconds) {
      note(`gleiche Ziele parallel gerechnet (nacheinander ${formatDuration(result.sequentialSeconds)})`)
        .title = ORDER_TITLES.parallel;
    }
    const night = result.night;
    if (night) {
      if (result.wait >= 60000) note(`Wartezeit auf Beobachtungszeiträume: ${formatDuration(result.wait / 1000)}`);
      if (result.missing >= 1000) {
        note(`Nicht einplanbar: ${formatDuration(result.missing / 1000)}`, 'text-danger order-missing');
      }
      const remaining = Math.max(0, (night.end - result.end) / 1000);
      note(`Ende geplant ${formatClock(result.end, night.tz)} · Restzeit der Nacht: ${formatDuration(remaining)}`,
           `${remaining > 0 ? 'text-muted' : 'text-danger'} order-rest`);
    }
    el.replaceChildren(...lines);
  }

  window.ScheduleView = { applyLevel, renderRowTime, renderBlockTotal, renderBlockSchedule, renderOrderTotal };
})();

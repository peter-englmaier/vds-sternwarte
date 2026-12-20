/* ===================== Ablauf der Nacht: reine Berechnung (ohne DOM) ===================== */
// Gemeinsam genutzt vom Antragsformular (exposure-times.js) und von Ansichten, die einen
// gespeicherten Antrag anzeigen. Anzeige: schedule-view.js.
//
// Ablauf: Die Blöcke laufen in der übergebenen Reihenfolge. Alle Teleskope sitzen auf
// derselben Montierung: Aufeinanderfolgende Blöcke mit demselben Ziel (gleiche Koordinaten
// und gleiches Mosaik-Panel) laufen parallel auf ihren Teleskopen, es zählt die längste Zeit
// eines Teleskops; Blöcke desselben Teleskops laufen darin nacheinander (z. B. ein kopierter
// Block). Ist die astronomische Nacht bekannt, beginnt der Ablauf mit der Nacht; jedes Ziel
// startet, sobald das vorige fertig ist, frühestens zu Beginn seines Beobachtungszeitraums
// (über 30° in der Nacht), und muss vor dessen Ende fertig sein. Ohne bekannten Zeitraum gilt
// die ganze Nacht.
//   rot (danger): endet nach dem Ende seines Zeitraums bzw. kein Zeitraum (mehr) frei
//   gelb (warn):  endet in den letzten 10 % seines Zeitraums (Totzeiten nicht eingerechnet)
// Ein roter Block belegt die Montierung nur, solange er beobachtet werden kann: bis zum Ende
// seines Zeitraums bzw. gar nicht, wenn dieser schon vorbei ist. Der Rest gilt als nicht
// einplanbar.
//
// Eingabe von Schedule.plan(input):
//   input.night   {start, end, tz} – Nacht in ms seit 1970 und Zeitzone der Anzeige,
//                 null wenn unbekannt (dann nur Summen, kein Ablauf)
//   input.blocks  Liste in Ablaufreihenfolge, je Block:
//     seconds     Summe aller Aufnahmen des Blocks in Sekunden
//     telescope   Kennung des Teleskops (z. B. ID als Text)
//     target      {ra, dec, panel, name}: ra/dec in Grad (null ohne Koordinaten),
//                 panel Mosaik-Panel (Text, leer ohne), name Objektname
//     window      Beobachtungszeitraum {start, end} in ms, 'none' (nicht über 30° in der
//                 Nacht) oder null (unbekannt)
//
// Ergebnis: siehe Schedule.plan.
(function () {
  const WARN_SHARE = 0.9;  // ab diesem Anteil des Zeitraums gelb

  // Tooltips der Blöcke je Grund (plan.reason)
  const BLOCK_TITLES = {
    warn: 'Block endet in den letzten 10 % seines Beobachtungszeitraums; '
        + 'die Berechnung berücksichtigt keine Totzeiten',
    danger: 'Block endet nach dem Beobachtungszeitraum (Objekt unter 30° oder Ende der Nacht); '
          + 'bitte reduzieren oder Reihenfolge ändern.',
    none: 'Das Objekt steht in dieser Nacht nicht über 30°.',
    missed: 'Der Beobachtungszeitraum ist vorbei, bevor der Block an der Reihe ist; '
          + 'bitte Reihenfolge ändern.',
  };
  // Tooltips der Gesamtzeit des Antrags
  const ORDER_TITLES = {
    nightWarn: 'Gesamtzeit > 90% der Nacht; die Berechnung berücksichtigt keine Totzeiten',
    nightDanger: 'Gesamtzeit >= Nacht; bitte reduzieren.',
    blockWarn: 'Mindestens ein Block endet knapp vor dem Ende seines Beobachtungszeitraums; '
             + 'die Berechnung berücksichtigt keine Totzeiten',
    blockDanger: 'Mindestens ein Block passt nicht in seinen Beobachtungszeitraum; '
               + 'bitte reduzieren oder Reihenfolge ändern.',
    parallel: 'Alle Teleskope sitzen auf einer Montierung: Aufeinanderfolgende Blöcke mit '
            + 'demselben Ziel laufen parallel, alle anderen nacheinander in der angezeigten Reihenfolge.',
  };

  // Sekunden als h:mm:ss
  function formatDuration(seconds) {
    seconds = Math.max(0, Math.round(seconds));
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  // Uhrzeit (ms seit 1970) als HH:MM in der Zeitzone der Nacht
  function formatClock(ms, timeZone) {
    const options = { hour: '2-digit', minute: '2-digit' };
    try {
      return new Intl.DateTimeFormat('de-DE', { ...options, timeZone: timeZone || undefined }).format(ms);
    } catch (e) {
      return new Intl.DateTimeFormat('de-DE', options).format(ms);  // unbekannte Zeitzone
    }
  }

  // Ziel eines Blocks als Schlüssel: Koordinaten (RA auf 0,1 s, Dec auf 1″ gerundet) und
  // Mosaik-Panel; ohne Koordinaten der Objektname ohne "(*)"; ohne beides eigenes Ziel je Block
  function targetKey(target, index) {
    const panel = (target?.panel || '').trim();
    if (Number.isFinite(target?.ra) && Number.isFinite(target?.dec)) {
      const ra = Math.round(target.ra * 2400);  // Grad -> Zehntel Zeitsekunden
      const dec = Math.sign(target.dec) * Math.round(Math.abs(target.dec) * 3600);  // Bogensekunden
      return `coord:${ra}:${dec}:${panel}`;
    }
    const name = (target?.name || '').replace(/\s*\(\*\)\s*$/, '').replace(/\s+/g, '').toUpperCase();
    return name ? `name:${name}:${panel}` : `block:${index}`;
  }

  // Blöcke mit Zeit zu Zielgruppen zusammenfassen: aufeinanderfolgende Blöcke mit demselben
  // Ziel laufen parallel; Dauer = längste Summe eines Teleskops. members sind Block-Indizes.
  function targetGroups(blocks) {
    const groups = [];
    blocks.forEach((block, index) => {
      if (!block.seconds) return;
      const key = targetKey(block.target, index);
      let group = groups[groups.length - 1];
      if (!group || group.target !== key) {
        group = { target: key, members: [], perTelescope: new Map() };
        groups.push(group);
      }
      group.members.push(index);
      const telescope = block.telescope ?? '';
      group.perTelescope.set(telescope, (group.perTelescope.get(telescope) || 0) + block.seconds);
    });
    groups.forEach(group => {
      group.seconds = Math.max(...group.perTelescope.values());
      // Zeitraum des ersten Blocks mit bekanntem Zeitraum; "kein Zeitraum" hat Vorrang
      const windows = group.members.map(i => blocks[i].window || null);
      group.window = windows.includes('none') ? 'none' : (windows.find(w => w) || null);
    });
    return groups;
  }

  // Plan eines Zeitabschnitts [start, start + duration] in einem Zeitraum: belegt höchstens
  // bis zum Ende des Zeitraums; liefert {start, end, wait, missing, level, reason}
  function planIn(window, start, duration, wait) {
    if (start >= window.end) {
      // Zeitraum schon vorbei: kommt nicht dran und belegt keine Zeit
      return { start: null, end: null, wait: 0, missing: duration, windowEnd: window.end,
               level: 'danger', reason: 'missed' };
    }
    const end = start + duration;
    if (end >= window.end) {
      // nur bis zum Ende des Zeitraums beobachtbar
      return { start, end: window.end, wait, missing: end - window.end, level: 'danger', reason: 'danger' };
    }
    const tight = end > window.start + WARN_SHARE * (window.end - window.start);
    return { start, end, wait, missing: 0, level: tight ? 'warn' : null, reason: tight ? 'warn' : null };
  }

  // Ablauf der Nacht simulieren. Liefert je Block-Index einen Plan (Array, null für Blöcke
  // ohne Zeit) sowie Ende, Wartezeit und nicht einplanbare Zeit (ms) der Montierung.
  // Innerhalb eines Ziels laufen die Blöcke eines Teleskops nacheinander, verschiedene
  // Teleskope parallel.
  function simulate(blocks, groups, night) {
    let t = night.start;
    let wait = 0;
    let missing = 0;
    const plans = blocks.map(() => null);
    groups.forEach(group => {
      const window = group.window === 'none' ? null : (group.window || night);
      if (!window) {
        missing += group.seconds * 1000;
        const plan = { start: null, end: null, wait: 0, missing: group.seconds * 1000,
                       level: 'danger', reason: 'none' };
        group.members.forEach(i => { plans[i] = plan; });
        return;
      }
      // die Montierung: Beginn und Plan des ganzen Ziels (längste Zeit eines Teleskops)
      const start = Math.max(t, window.start);
      const mount = planIn(window, start, group.seconds * 1000, start - t);
      missing += mount.missing;
      if (mount.reason === 'missed') {
        group.members.forEach(i => { plans[i] = mount; });
        return;
      }
      // die einzelnen Blöcke: je Teleskop nacheinander ab Beginn des Ziels
      const offsets = new Map();
      group.members.forEach(i => {
        const telescope = blocks[i].telescope ?? '';
        const offset = offsets.get(telescope) || 0;
        offsets.set(telescope, offset + blocks[i].seconds * 1000);
        plans[i] = planIn(window, start + offset, blocks[i].seconds * 1000, offset ? 0 : mount.wait);
      });
      wait += mount.wait;
      t = mount.end;
    });
    return { plans, end: t, wait, missing };
  }

  // Blocknummern (1-basiert) einer Liste von Block-Indizes, z. B. "2, 3"
  function blockNumbers(indices) {
    return indices.map(i => i + 1).join(', ');
  }

  // Stufe, Tooltip und Kurzhinweis der Gesamtzeit: Nacht voll bzw. fast voll, sonst
  // einzelne Blöcke; ohne Nacht nur der Hinweis auf parallele Ziele
  function orderLevel(groups, night, result) {
    if (!night) return { level: null, title: ORDER_TITLES.parallel, hint: '' };
    const members = groups.flatMap(g => g.members);
    const failing = members.filter(i => result.plans[i]?.level === 'danger');
    const tight = members.filter(i => result.plans[i]?.level === 'warn');
    const nightLength = night.end - night.start;
    if (result.missing && result.end >= night.end) {
      return { level: 'danger', title: ORDER_TITLES.nightDanger, hint: 'passt nicht in die Nacht' };
    }
    if (failing.length) {
      return { level: 'danger', title: ORDER_TITLES.blockDanger,
               hint: `Block ${blockNumbers(failing)} passt nicht in den Beobachtungszeitraum` };
    }
    if (result.end > night.start + WARN_SHARE * nightLength) {
      return { level: 'warn', title: ORDER_TITLES.nightWarn, hint: 'über 90 % der Nacht' };
    }
    if (tight.length) {
      return { level: 'warn', title: ORDER_TITLES.blockWarn, hint: `Block ${blockNumbers(tight)} knapp` };
    }
    return { level: null, title: ORDER_TITLES.parallel, hint: '' };
  }

  // Ablauf eines Antrags berechnen (Eingabe siehe Kopf der Datei). Ergebnis:
  //   night              die übergebene Nacht oder null
  //   blocks             je Block {seconds, plan}; plan null ohne Zeit oder ohne Nacht, sonst
  //                      {start, end, wait, missing (ms), level, reason, windowEnd}
  //   seconds            Gesamtzeit mit parallel laufenden gleichen Zielen
  //   sequentialSeconds  Gesamtzeit, wenn alle Blöcke nacheinander liefen
  //   end, wait, missing Ende des Ablaufs, Wartezeit und nicht einplanbare Zeit (ms);
  //                      null ohne Nacht
  //   level, title, hint Stufe (null, 'warn', 'danger'), Tooltip und Kurzhinweis der Gesamtzeit
  function plan(input) {
    const blocks = input?.blocks || [];
    const night = input?.night && input.night.end > input.night.start ? input.night : null;
    const groups = targetGroups(blocks);
    const result = night ? simulate(blocks, groups, night) : null;
    const order = orderLevel(groups, night, result);
    return {
      night,
      blocks: blocks.map((block, i) => ({ seconds: block.seconds || 0, plan: result?.plans[i] || null })),
      seconds: groups.reduce((sum, group) => sum + group.seconds, 0),
      sequentialSeconds: blocks.reduce((sum, block) => sum + (block.seconds || 0), 0),
      end: result ? result.end : null,
      wait: result ? result.wait : null,
      missing: result ? result.missing : null,
      ...order,
    };
  }

  window.Schedule = { plan, targetKey, formatDuration, formatClock, BLOCK_TITLES, ORDER_TITLES, WARN_SHARE };
})();

/* ===================== Text in die Zwischenablage kopieren ===================== */
// Knöpfe mit data-copy="…" kopieren ihren Text in die Zwischenablage, z. B. Koordinaten für
// die Aufnahmesoftware. Rückmeldung: Symbol bi-clipboard wird kurz zu bi-clipboard-check.
// navigator.clipboard gibt es nur bei https bzw. localhost; sonst über ein Hilfsfeld.
(function () {
  // Text kopieren; liefert ein Promise, das bei Erfolg erfüllt wird
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise((resolve, reject) => {
      const field = document.createElement('textarea');
      field.value = text;
      field.setAttribute('readonly', '');
      field.className = 'position-fixed opacity-0';
      document.body.append(field);
      field.select();
      const ok = document.execCommand('copy');
      field.remove();
      ok ? resolve() : reject(new Error('copy failed'));
    });
  }

  // kurze Rückmeldung am Knopf: Häkchen bzw. Fehlerkreuz, danach wieder das Ausgangssymbol
  function feedback(button, ok) {
    const icon = button.querySelector('i');
    if (!icon) return;
    icon.className = ok ? 'bi bi-clipboard-check text-success' : 'bi bi-clipboard-x text-danger';
    clearTimeout(button._copyTimer);
    button._copyTimer = setTimeout(() => { icon.className = 'bi bi-clipboard'; }, 1500);
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('[data-copy]');
    if (!button) return;
    copyText(button.dataset.copy).then(() => feedback(button, true), () => feedback(button, false));
  });
})();

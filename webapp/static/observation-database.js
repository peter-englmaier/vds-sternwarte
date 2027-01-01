/* Beobachtungsdatenbank (observation_database.html): Sortierung, Spaltenfilter,
   Tabellenhöhe und Hover-Karte. Wird am Ende der Seite geladen; die Elemente
   außerhalb von #observation-results bleiben bei htmx-Updates bestehen. */
/* Spaltenkopf-Sortierung: versteckte Formularfelder setzen und über htmx neu laden. */
function obsReset() {
    /* Suche, Zeitraum und Spaltenfilter zurücksetzen: Seite ohne Parameter
       neu laden. Bewusst kein htmx-Aufruf, damit keine noch laufende oder
       verzögerte Anfrage der Suche das Zurücksetzen überholen kann. */
    const form = document.querySelector('form.obs-filters');
    window.location.assign(form ? form.getAttribute('action') : window.location.pathname);
}

/* Das Suchfeld lädt schon beim Tippen nach (input). Sein change-Ereignis beim
   Verlassen würde eine zweite Anfrage auslösen, deren Antwort die Knöpfe
   genau während eines Klicks ersetzt; der Klick ginge dann verloren. */
document.getElementById('observation-search')
    .addEventListener('change', (event) => event.stopPropagation());

function obsSortBy(link) {
    const form = document.querySelector('form.obs-filters');
    if (!form || !window.htmx) return true;
    const on = link.dataset.rev === '1';
    form.elements.sort.value = link.dataset.sort;
    form.elements.rev.value = on ? '1' : '';
    form.dispatchEvent(new Event('change'));
    return false;
}

/* Spaltenfilter wie in Excel: Auswahl in versteckte Formularfelder cf_<Spalte>
   schreiben und die Ergebnisse über htmx neu laden. */
(function () {
    const form = () => document.querySelector('form.obs-filters');
    const visibleItems = (menu) => [...menu.querySelectorAll('.obs-cf-list .obs-cf-item')]
        .filter(item => !item.hidden);

    function syncAll(menu) {
        if (!menu.querySelector('.obs-cf-all')) return;   // Aktion, Mosaik: keine Werteliste
        const boxes = visibleItems(menu).map(i => i.querySelector('.obs-cf-value'));
        const all = menu.querySelector('.obs-cf-all');
        const checked = boxes.filter(b => b.checked).length;
        all.checked = boxes.length > 0 && checked === boxes.length;
        all.indeterminate = checked > 0 && checked < boxes.length;
        // Wie in Excel: ohne Auswahl ist OK gesperrt.
        menu.querySelector('.obs-cf-ok').disabled = checked === 0;
    }

    // Datumsbereich (nur im Popup der Spalte Datum) in df/dt übernehmen.
    // Ein Bereich gilt über alle Jahre, daher Jahr und Monat leeren.
    function setDateRange(menu, clear) {
        const from = menu.querySelector('.obs-cf-from');
        if (!from) return;
        const to = menu.querySelector('.obs-cf-to');
        const f = form();
        let a = clear ? '' : from.value, b = clear ? '' : to.value;
        if (a && b && a > b) [a, b] = [b, a];
        f.elements.df.value = a;
        f.elements.dt.value = b;
        if (a || b) { f.elements.year.value = ''; f.elements.month.value = ''; }
    }

    function apply(column, values) {
        const f = form();
        const box = document.getElementById('obs-colfilter-inputs');
        if (!f || !box) return;
        box.querySelectorAll(`input[name="cf_${column}"]`).forEach(i => i.remove());
        (values || []).forEach(value => {
            const input = document.createElement('input');
            input.type = 'hidden';
            input.name = 'cf_' + column;
            input.value = value;
            box.appendChild(input);
        });
        f.dispatchEvent(new Event('change'));
    }

    document.addEventListener('input', (e) => {
        const search = e.target.closest('.obs-cf-search');
        if (!search) return;
        const menu = search.closest('.obs-cf-menu');
        const needle = search.value.trim().toLowerCase();
        menu.querySelectorAll('.obs-cf-list .obs-cf-item').forEach(item => {
            item.hidden = needle !== '' && !item.textContent.toLowerCase().includes(needle);
        });
        syncAll(menu);
    });

    document.addEventListener('change', (e) => {
        const menu = e.target.closest('.obs-cf-menu');
        if (!menu) return;
        if (e.target.classList.contains('obs-cf-all')) {
            visibleItems(menu).forEach(i => { i.querySelector('.obs-cf-value').checked = e.target.checked; });
        }
        syncAll(menu);
    });

    document.addEventListener('click', (e) => {
        const menu = e.target.closest('.obs-cf-menu');
        if (!menu) return;
        const column = menu.closest('.obs-cf').dataset.column;
        const toggle = menu.closest('.obs-cf').querySelector('.obs-cf-toggle');
        if (e.target.closest('.obs-cf-ok') && menu.querySelector('.obs-cf-flag')) {
            // Aktion, Mosaik: gewählte Merkmale übernehmen, keines = kein Filter. Erst lesen,
            // dann schließen: hide.bs.dropdown setzt die Häkchen zurück.
            const flags = [...menu.querySelectorAll('.obs-cf-flag:checked')].map(b => b.value);
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            apply(column, flags);
        } else if (e.target.closest('.obs-cf-ok')) {
            setDateRange(menu, false);
            const searching = menu.querySelector('.obs-cf-search').value.trim() !== '';
            const all = [...menu.querySelectorAll('.obs-cf-value')];
            // Wie in Excel: bei aktiver Suche gilt nur die Auswahl unter den Treffern.
            const pool = searching ? visibleItems(menu).map(i => i.querySelector('.obs-cf-value')) : all;
            const chosen = pool.filter(b => b.checked).map(b => b.value);
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            if (!searching && chosen.length === all.length) apply(column, []);
            else apply(column, chosen);
        } else if (e.target.closest('.obs-cf-cancel')) {
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
        } else if (e.target.closest('.obs-cf-clear')) {
            // Filter der Spalte aufheben und Menü schließen; neu laden nur, wenn er aktiv war.
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            if (toggle.classList.contains('active')) {
                setDateRange(menu, true);
                apply(column, []);
            }
        } else if (e.target.closest('.obs-cf-own')) {
            // Spalten AS und PU: nur den angemeldeten Benutzer auswählen und gleich anwenden.
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            apply(column, [e.target.closest('.obs-cf-own').dataset.value]);
        } else if (e.target.closest('.obs-cf-sort')) {
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            obsSortBy(e.target.closest('.obs-cf-sort'));
        }
    });

    // Filtermenü auf die Höhe bis zum unteren Fensterrand begrenzen.
    const fitMenu = (menu) => {
        menu.style.maxHeight = '';
        const space = window.innerHeight - menu.getBoundingClientRect().top - 8;
        menu.style.maxHeight = Math.max(space, 120) + 'px';
    };
    document.addEventListener('shown.bs.dropdown', (e) => {
        const menu = e.target.closest('.obs-cf')?.querySelector('.obs-cf-menu');
        // Popper setzt die Position erst nach dem Ereignis; danach messen.
        if (menu) requestAnimationFrame(() => requestAnimationFrame(() => fitMenu(menu)));
    });
    window.addEventListener('resize', () => {
        document.querySelectorAll('.obs-cf-menu.show').forEach(fitMenu);
    });

    // Abbrechen oder Schließen verwirft Änderungen an den Häkchen.
    document.addEventListener('hide.bs.dropdown', (e) => {
        const menu = e.target.closest('.obs-cf')?.querySelector('.obs-cf-menu');
        if (!menu) return;
        menu.querySelectorAll('input[type=checkbox]').forEach(b => { b.checked = b.defaultChecked; b.indeterminate = false; });
        menu.querySelectorAll('input[type=date]').forEach(d => { d.value = d.defaultValue; });
        const search = menu.querySelector('.obs-cf-search');
        if (search) search.value = '';
        menu.querySelectorAll('.obs-cf-item').forEach(i => { i.hidden = false; });
        menu.querySelector('.obs-cf-ok').disabled = false;
    });
})();

/* Höhe des Tabellenbereichs: vom oberen Rand der Tabelle so weit, dass die Fußzeile
   der Seite noch ins Fenster passt. Dann scrollt nur die Tabelle und nicht die Seite,
   und Suchbereich und Kopfzeile bleiben stehen. */
(function () {
    if (window.obsTableHeightInit) return;
    window.obsTableHeightInit = true;
    function fit() {
        const box = document.getElementById('obs-table-scroll');
        if (!box) return;
        const rect = box.getBoundingClientRect();
        const top = rect.top + window.scrollY;
        // Platz unter der Tabelle: Abstände und Fußzeile samt ihrem unteren Rand
        const footer = document.querySelector('body > footer');
        const below = footer
            ? footer.getBoundingClientRect().bottom + parseFloat(getComputedStyle(footer).marginBottom) - rect.bottom
            : 12;
        box.style.maxHeight = Math.max(240, Math.floor(window.innerHeight - top - below)) + 'px';
    }
    window.addEventListener('resize', fit);
    window.addEventListener('load', fit);   // Schriften und Bilder können die Höhen noch ändern
    document.addEventListener('htmx:afterSettle', fit);
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fit);
    else fit();
})();

/* Hover-Karte: beim Überfahren einer Zeile alle Angaben zusammengefasst anzeigen.
   Die Einzel-Tooltips der Zellen entfallen dafür. Steht die Maus auf einem
   Aktionsknopf, steht dessen Aktion als Überschrift in der Karte, statt als
   zweiter Tooltip daneben. */
(function () {
    if (window.obsRowCardInit) return;
    window.obsRowCardInit = true;
    const card = document.getElementById('obs-rowcard');
    let row = null, action = null, timer = null, mx = 0, my = 0;

    function place() {
        /* Karte neben den Mauszeiger setzen, ohne über den Fensterrand zu ragen. */
        const pad = 14, w = card.offsetWidth, h = card.offsetHeight;
        let x = mx + pad, y = my + pad;
        if (x + w > innerWidth - 4) x = Math.max(4, mx - w - pad);
        if (y + h > innerHeight - 4) y = Math.max(4, my - h - pad);
        card.style.left = x + 'px';
        card.style.top = y + 'px';
    }
    function hide() {
        /* Karte ausblenden und eine verzögerte Anzeige abbrechen. */
        clearTimeout(timer);
        row = null;
        action = null;
        card.style.display = 'none';
    }
    function stripTitles(tr) {
        /* Browser-Tooltips der Zeile entfernen; die Knöpfe behalten aria-label. */
        tr.querySelectorAll('[title]').forEach(el => el.removeAttribute('title'));
    }
    function render(tr) {
        /* Karteninhalt aus dem Template der Zeile aufbauen, mit der Aktion des
           Knopfs unter der Maus als Überschrift. */
        const parts = [];
        if (action) {
            const head = document.createElement('div');
            head.className = 'fw-semibold border-bottom pb-1 mb-1';
            head.textContent = action.getAttribute('aria-label');
            parts.push(head);
        }
        parts.push(tr.querySelector('template.obs-row-info').content.cloneNode(true));
        card.replaceChildren(...parts);
        card.style.display = 'block';
        place();
    }
    document.addEventListener('mouseover', (event) => {
        const tr = event.target.closest('.obs-table tbody tr');
        const btn = event.target.closest('.obs-icon-btn[aria-label]');
        if (tr === row) {
            // Innerhalb der Zeile: nur die Überschrift wechselt.
            if (btn !== action) {
                action = btn;
                if (card.style.display === 'block') render(tr);
            }
            return;
        }
        hide();
        if (!tr || !tr.querySelector('template.obs-row-info')) return;
        row = tr;
        action = btn;
        stripTitles(tr);
        timer = setTimeout(() => {
            if (row === tr) render(tr);
        }, 250);
    });
    document.addEventListener('mousemove', (event) => {
        mx = event.clientX; my = event.clientY;
        if (card.style.display === 'block') place();
    });
    document.addEventListener('scroll', hide, true);
    document.addEventListener('htmx:beforeSwap', hide);
})();

// Wspolny ekran: narzedzie (pMain) + Argus (pArgus) + Cel skanera (pCel).
// Kazde okno: dok (podzial z aktywna granica 1/4-3/4), pływajace (przeciaganie, zmiana rozmiaru), zwiniete. Iframe nie sa przenoszone w DOM (nie przeladowuja sie przy zmianie trybu).
// Kanal zdarzen: window.Argus.send({t:'cel', typ, klucz}) + BroadcastChannel 'argus-bus'.
(() => {
  const shell = document.getElementById('shell'), split = document.getElementById('split'), split2 = document.getElementById('split2'), P = {main: document.getElementById('pMain'), argus: document.getElementById('pArgus'), cel: document.getElementById('pCel'), kom: document.getElementById('pKom')};
  const DEF = {main: {mode: 'dock', x: 60, y: 40, w: 980, h: 700}, argus: {mode: 'min', x: 80, y: 40, w: 430, h: 800}, cel: {mode: 'min', x: 140, y: 120, w: 380, h: 520}, kom: {mode: 'min', x: 600, y: 60, w: 560, h: 700}, aw: .4, kw: .36, rev: false, follow: false};
  let ST; try { ST = JSON.parse(localStorage.getItem('dock_state') || 'null'); } catch (e) { ST = null; } ST = Object.assign({}, DEF, ST || {}); for (const k of ['main', 'argus', 'cel', 'kom']) ST[k] = Object.assign({}, DEF[k], ST[k] || {});
  const save = () => { try { localStorage.setItem('dock_state', JSON.stringify(ST)); } catch (e) {} }; let zTop = 60;
  const load = k => { const fr = P[k].querySelector('iframe'); if (fr && !fr.src && fr.dataset.src) fr.src = fr.dataset.src; };
  const apply = () => {
    const docked = ['main', 'argus'].filter(k => ST[k].mode == 'dock'), both = docked.length == 2; shell.classList.toggle('rev', !!ST.rev);
    for (const k of ['main', 'argus', 'cel', 'kom']) { const p = P[k], s = ST[k], on = s.mode != 'min'; p.style.display = on ? '' : 'none'; p.classList.toggle('dock', s.mode == 'dock'); p.classList.toggle('float', s.mode == 'float'); p.classList.remove('solo');
      if (s.mode == 'float') { s.w = Math.min(s.w, innerWidth - 10); s.h = Math.min(s.h, innerHeight - 10); s.x = Math.max(0, Math.min(s.x, innerWidth - 80)); s.y = Math.max(0, Math.min(s.y, innerHeight - 40)); Object.assign(p.style, {left: s.x + 'px', top: s.y + 'px', width: s.w + 'px', height: s.h + 'px', flex: ''}); }
      else { Object.assign(p.style, {left: '', top: '', width: '', height: ''}); }
      if (on) load(k);
      const fb = p.querySelector('[data-a=float]'); if (fb) fb.textContent = s.mode == 'float' ? 'Zadokuj' : 'Okno'; }
    P.argus.style.setProperty('--aw', (ST.aw * 100) + '%'); if (ST.argus.mode == 'dock' && !both) P.argus.classList.add('solo');
    split.style.display = both ? 'block' : 'none'; P.kom.style.setProperty('--kw', (ST.kw * 100) + '%'); split2.style.display = (ST.kom.mode == 'dock' && (ST.main.mode == 'dock' || ST.argus.mode == 'dock')) ? 'block' : 'none';
    document.querySelectorAll('#dockbar button[data-w]').forEach(b => b.classList.toggle('on', ST[b.dataset.w].mode != 'min'));
    const fc = document.getElementById('argFollow'); if (fc) fc.checked = !!ST.follow; fit(); save();
  };
  const fit = () => { const w = P.main.clientWidth; P.main.classList.toggle('narrow', w < 940); P.main.classList.toggle('xnarrow', w < 620); };
  const front = p => { p.style.zIndex = ++zTop; };
  // przyciski w paskach
  document.addEventListener('click', e => { const b = e.target.closest('[data-a]'); if (!b) return; const p = b.closest('.pane'), k = p.dataset.p, s = ST[k], a = b.dataset.a;
    if (a == 'min') s.mode = 'min'; else if (a == 'float') { s.mode = s.mode == 'float' ? (k == 'cel' ? 'float' : 'dock') : 'float'; if (s.mode == 'float') front(p); } else if (a == 'swap') ST.rev = !ST.rev; apply(); });
  document.querySelectorAll('#dockbar button[data-w]').forEach(b => b.onclick = () => { const k = b.dataset.w, s = ST[k]; if (s.mode == 'min') { s.mode = k == 'cel' ? 'float' : 'dock'; if (s.mode == 'float') front(P[k]); } else s.mode = 'min'; apply(); });
  document.getElementById('argFollow').onchange = e => { ST.follow = e.target.checked; save(); if (ST.follow) followNow(); };
  // przeciaganie okien plywajacych za pasek tytulowy + zmiana rozmiaru uchwytem
  let drag = null; shell.addEventListener('pointerdown', e => { const p = e.target.closest('.pane.float'); if (!p) return; front(p); const k = p.dataset.p, s = ST[k];
    if (e.target.closest('.rz')) drag = {k, mode: 'rz', x: e.clientX, y: e.clientY, w: s.w, h: s.h}; else if (e.target.closest('.tb') && !e.target.closest('button,label,input')) drag = {k, mode: 'mv', x: e.clientX, y: e.clientY, ox: s.x, oy: s.y};
    if (drag) { shell.classList.add('drag'); e.preventDefault(); } });
  addEventListener('pointermove', e => { if (drag) { const s = ST[drag.k], p = P[drag.k]; if (drag.mode == 'mv') { s.x = drag.ox + e.clientX - drag.x; s.y = drag.oy + e.clientY - drag.y; Object.assign(p.style, {left: s.x + 'px', top: s.y + 'px'}); } else { s.w = Math.max(280, drag.w + e.clientX - drag.x); s.h = Math.max(200, drag.h + e.clientY - drag.y); Object.assign(p.style, {width: s.w + 'px', height: s.h + 'px'}); } }
    if (sp2) { const r = shell.getBoundingClientRect(), kw = ST.rev ? (e.clientX - r.left) / r.width : (r.right - e.clientX) / r.width; ST.kw = Math.max(.2, Math.min(.6, kw)); P.kom.style.setProperty('--kw', ST.kw * 100 + '%'); fit(); }
    if (sp) { const r = shell.getBoundingClientRect(), ko = ST.kom.mode == 'dock' ? ST.kw : 0, aw = ST.rev ? (e.clientX - r.left) / r.width - ko : (r.right - e.clientX) / r.width - ko; ST.aw = Math.max(.25, Math.min(.75, aw)); P.argus.style.setProperty('--aw', ST.aw * 100 + '%'); fit(); } });
  let sp = false, sp2 = false; split2.addEventListener('pointerdown', e => { sp2 = true; shell.classList.add('drag'); split2.classList.add('on'); split2.setPointerCapture(e.pointerId); e.preventDefault(); });
   split.addEventListener('pointerdown', e => { sp = true; shell.classList.add('drag'); split.classList.add('on'); split.setPointerCapture(e.pointerId); e.preventDefault(); });
  addEventListener('pointerup', () => { if (drag || sp || sp2) { drag = null; sp = sp2 = false; shell.classList.remove('drag'); split.classList.remove('on'); split2.classList.remove('on'); fit(); save(); } });
    new ResizeObserver(fit).observe(P.main);
  // przewijanie do gory przy zmianie widoku: przewija panel narzedzia, nie okno
  const st0 = window.scrollTo.bind(window); window.scrollTo = (...a) => { const b = document.getElementById('mainBody'); if (b && (a[0] === 0 && a[1] === 0)) b.scrollTop = 0; else if (b && typeof a[0] == 'object') b.scrollTop = a[0].top || 0; else st0(...a); };
  // ===== kanal zdarzen =====
  const bc = 'BroadcastChannel' in window ? new BroadcastChannel('argus-bus') : null, handlers = [];
  async function cel(typ, klucz) { try { const r = await (await fetch('/api/live/cel/ustaw?typ=' + encodeURIComponent(typ) + '&klucz=' + encodeURIComponent(klucz))).json(); return r; } catch (e) { return {ok: false}; } }
  function send(m) { if (bc) bc.postMessage(m); handlers.forEach(h => h(m)); const f = document.getElementById('argFrame'); if (f && f.contentWindow) f.contentWindow.postMessage({argus: m}, '*'); if (m.t == 'cel') return cel(m.typ, m.klucz); }
  if (bc) bc.onmessage = e => { if (e.data && e.data.t == 'cel') cel(e.data.typ, e.data.klucz); };
  window.Argus = {send, cel: (typ, klucz) => { if (ST.argus.mode == 'min') { ST.argus.mode = 'dock'; apply(); } return send({t: 'cel', typ, klucz}); }, on: h => handlers.push(h), open: () => { if (ST.argus.mode == 'min') { ST.argus.mode = 'dock'; apply(); } }, state: () => ST};
  // tryb "podazaj": po otwarciu strony spolki Argus celuje w jej ticker
  let lastTk = null; const followNow = async () => { const m = location.hash.match(/^#\/c\/([A-Z0-9]{12})/); if (!ST.follow || !m) return; try { const c = await (await fetch('/api/company/' + m[1])).json(), tk = c.company && c.company.ticker; if (tk && tk != lastTk) { lastTk = tk; cel('spolka', tk); } } catch (e) {} };
  addEventListener('hashchange', followNow);

  // przeciaganie komunikatow i spolek z Podgladu na Argusa (upusc = Argus czyta komunikat / celuje w spolke)
  const drop = document.createElement('div'); drop.id = 'argDrop'; drop.innerHTML = '<div>Upuść tutaj: Argus przeczyta komunikat lub pokaże spółkę</div>'; P.argus.querySelector('.pbody').appendChild(drop);
  const dragInfo = el => { const rep = el.closest('.rep[data-gid]'); if (rep) return {typ: 'dokument', klucz: rep.dataset.gid, et: 'komunikat'}; const row = el.closest('tr[onclick*="#/c/"],a[href^="#/c/"]'); if (row) { const m = (row.getAttribute('onclick') || row.getAttribute('href') || '').match(/#\/c\/([A-Z0-9]{12})/); if (m) return {typ: 'spolka', isin: m[1], et: 'spółka'}; } return null; };
  document.addEventListener('mousedown', e => { const r = e.target.closest && e.target.closest('tr[onclick*="#/c/"]'); if (r) r.draggable = true; }, true);
  document.addEventListener('dragstart', e => { const d = dragInfo(e.target); if (!d) return; e.dataTransfer.setData('application/x-argus', JSON.stringify(d)); e.dataTransfer.effectAllowed = 'copy'; if (ST.argus.mode == 'min') { ST.argus.mode = 'dock'; apply(); } shell.classList.add('dnd'); });
  document.addEventListener('dragend', () => shell.classList.remove('dnd'));
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('hot'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('hot'));
  drop.addEventListener('drop', async e => { e.preventDefault(); drop.classList.remove('hot'); shell.classList.remove('dnd'); let d; try { d = JSON.parse(e.dataTransfer.getData('application/x-argus')); } catch (x) { return; } if (d.typ == 'spolka') { try { const c = await (await fetch('/api/company/' + d.isin)).json(); d.klucz = c.company.ticker; } catch (x) { return; } } if (d.klucz) window.Argus.cel(d.typ, d.klucz); });

  // skan PDF: przycisk lub upuszczenie pliku z dysku na Argusa
  const pdfIn = document.getElementById('pdfIn'), pdfMsg = document.getElementById('pdfMsg');
  async function skan1(file) { const fd = new FormData(); fd.append('plik', file); try { return await (await fetch('/api/live/skan', {method: 'POST', body: fd})).json(); } catch (e) { return {ok: false, blad: 'błąd wgrywania'}; } }
  async function skan(files) {
    files = [...(files.length === undefined ? [files] : files)].filter(Boolean); if (!files.length) return; const res = [];
    for (let i = 0; i < files.length; i++) { pdfMsg.textContent = 'czytam ' + (i + 1) + '/' + files.length + '…'; res.push(await skan1(files[i])); }
    const ok = res.filter(r => r.ok), bad = res.length - ok.length;
    if (files.length == 1) pdfMsg.textContent = ok.length ? (ok[0].spolka ? ok[0].spolka + ' · ' : '') + ok[0].kat : (res[0].blad || 'błąd'); else pdfMsg.textContent = ok.length + '/' + files.length + ' odczytanych' + (bad ? ', błędów: ' + bad : '') + ' → Skany PDF';
    if (ok.length) { if (ST.argus.mode == 'min') { ST.argus.mode = 'dock'; apply(); } window.Argus.cel('dokument', String(ok[ok.length - 1].id)); if (files.length > 1) setTimeout(() => { location.hash = '#/pdf'; }, 400); }
  }
  document.getElementById('pdfBtn').addEventListener('click', () => pdfIn.click()); pdfIn.addEventListener('change', () => { skan(pdfIn.files); pdfIn.value = ''; });
  document.addEventListener('dragenter', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { if (ST.argus.mode == 'min') { ST.argus.mode = 'dock'; apply(); } shell.classList.add('dnd'); } });
  drop.addEventListener('drop', e => { const f = e.dataTransfer.files && e.dataTransfer.files.length ? e.dataTransfer.files : null; if (f) { e.stopImmediatePropagation(); skan(f); } }, true);

  // klik w komunikat w Podgladzie otwiera go w Argusie (czytnik dokumentu), a nie w nowej karcie; Ctrl/Shift/srodkowy przycisk = oryginal na GPW
  document.addEventListener('click', e => { if (e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey) return; const a = e.target.closest && e.target.closest('.rep[data-gid] a[href^="http"]'); if (!a) return; const g = a.closest('.rep[data-gid]').dataset.gid; if (!g) return; e.preventDefault(); window.Argus.cel('dokument', g); openKom(g); }, true);

  // pelny komunikat jako trzecia kolumna (wspoldzielony ekran: Podglad | Argus | oryginal), mozna tez zrobic z niego okno "Komunikat" (tresc z bazy + strona GPW w osobnej zakladce), bez opuszczania ekranu
  function openKom(id) { const fr = document.getElementById('komFrame'), s = ST.kom; fr.src = '/static/komunikat.html?id=' + encodeURIComponent(id); if (s.mode == 'min') { s.mode = 'dock'; if (ST.aw > .3) ST.aw = .3; if (ST.kw > .4) ST.kw = .36; } apply(); front(P.kom); }
  window.Argus.kom = openKom;

  // oryginal z GPW (GPW zabrania ramek): osobne okno ustawione dokladnie nad trzecia kolumna
  function gpwOkno(url) {
    if (!url) return; const r = P.kom.getBoundingClientRect(); if (ST.kom.mode == 'min' || r.width < 100) { r.w = 560; }
    const bx = (outerWidth - innerWidth) / 2, left = Math.round(screenX + bx + (r.width >= 100 ? r.left : innerWidth * .62)), top = Math.round(screenY + (outerHeight - innerHeight) - bx + (r.width >= 100 ? r.top : 0)), w = Math.round(r.width >= 100 ? r.width : innerWidth * .38), h = Math.round(r.width >= 100 ? r.height : innerHeight);
    const win = window.open(url, 'gpw_oryginal', `popup=yes,left=${left},top=${top},width=${w},height=${h}`); if (win) { try { win.focus(); } catch (e) {} } else { const m = document.getElementById('pdfMsg'); if (m) m.textContent = 'przeglądarka zablokowała okno GPW: zezwól na wyskakujące okna dla tej strony'; }
  }
  window.Argus.gpw = gpwOkno; addEventListener('message', e => { if (e.data && e.data.gpw && /^https:\/\/(www\.)?gpw\.pl\//.test(e.data.gpw)) gpwOkno(e.data.gpw); });
  const gb = document.getElementById('gpwBtn'); if (gb) gb.onclick = () => { const fr = document.getElementById('komFrame'); try { const u = fr.contentWindow.document.getElementById('ext').dataset.u; gpwOkno(u); } catch (e) {} };

  // pelny ekran (bez kart i paska adresu); Esc lub ten sam przycisk konczy
  const fsb = document.getElementById('fsBtn'), fsOn = () => !!document.fullscreenElement;
  const fsLab = () => { fsb.textContent = fsOn() ? 'Zamknij pełny ekran' : 'Pełny ekran'; fsb.classList.toggle('on', fsOn()); };
  fsb.onclick = () => { if (fsOn()) document.exitFullscreen(); else document.documentElement.requestFullscreen({navigationUI: 'hide'}).catch(() => {}); };
  document.addEventListener('fullscreenchange', () => { fsLab(); fit(); }); fsLab();
  document.addEventListener('keydown', e => { if (e.key == 'F9' && !e.ctrlKey && !e.altKey) { e.preventDefault(); fsb.click(); } });
  apply();
})();

// Badanie zdarzen ESPI/EBI: co dzieje sie z kursem po komunikatach (nadwyzka nad rynkiem rownych wag), liczone co miesiac.
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const f = (v, d = 2) => v == null ? 'n/d' : Number(v).toLocaleString('pl-PL', {minimumFractionDigits: d, maximumFractionDigits: d});
  const sg = (v, d = 2) => v == null ? 'n/d' : (v > 0 ? '+' : '') + f(v, d);
  const cls = v => v == null ? '' : v >= 0 ? 'up' : 'dn';
  const esc = s => (s == null ? '' : String(s)).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const PL = {GPW: ['wszystkie', 'obrot<300k', '300k-2mln', '>=2mln'], NC: ['wszystkie', 'obrot<50k', '>=50k']};
  function ocena(r) {   // wiarygodnosc: FDR + |t10|>=2 + ten sam znak w obu polowach okresu
    const x = r['10']; if (!x) return ['', 'brak danych'];
    const st = r.h10_pol_I != null && r.h10_pol_II != null && Math.sign(r.h10_pol_I) === Math.sign(r.h10_pol_II) && Math.sign(r.h10_pol_I) === Math.sign(x.srednia);
    const fdr = r['5'] && r['5'].fdr10 || x.fdr10;
    if (fdr && Math.abs(x.t) >= 2 && st) return ['', Math.abs(x.srednia) >= 0.5 ? 'mocny' : 'pewny, ale mały efekt'];
    if (Math.abs(x.t) >= 2 && st) return ['', 'umiarkowany'];
    return ['mut', 'słaby / szum'];
  }
  window.zdarzeniaBadanie = async function (q) {
    const rynek = q.get('r') === 'NC' ? 'NC' : 'GPW', pl = PL[rynek].includes(q.get('p')) ? q.get('p') : 'wszystkie';
    const app = $('#app'); app.innerHTML = '<h1>Badanie zdarzeń</h1><div class="sub">ładowanie…</div>';
    try {
      const resp = await fetch('/api/zdarzenia'); if (!resp.ok) throw new Error('badanie jeszcze nie policzone');
      const d = await resp.json(); let rp = null; try { rp = await fetch('/api/zdarzenia/raporty').then(r => r.ok ? r.json() : null); } catch (e) {} if (!location.hash.startsWith('#/zdarzenia')) return;
      const rows = d.wyniki.filter(r => r.rynek === rynek && r.plynnosc === pl && r['10']).sort((a, b) => Math.abs(b['10'].t) - Math.abs(a['10'].t));
      const tabs = ['GPW', 'NC'].map(m => `<a class="kd-tab ${m === rynek ? 'on' : ''}" href="#/zdarzenia?r=${m}" style="text-decoration:none;display:block"><small>${m === 'GPW' ? 'GPW (główny rynek)' : 'NewConnect'}</small></a>`).join('');
      const pls = PL[rynek].map(p => `<a href="#/zdarzenia?r=${rynek}&p=${encodeURIComponent(p)}" style="margin-right:12px;${p === pl ? 'font-weight:700' : ''}">${esc(p)}</a>`).join('');
      const tr = rows.map(r => { const [c, o] = ocena(r), c5 = r['5'], c10 = r['10'], c20 = r['20'], a0 = r.ar0;
        return `<tr><td>${esc(r.grupa)}</td><td class="r">${r.n}</td><td class="r ${cls(a0 && a0.srednia)}">${sg(a0 && a0.srednia)}</td>
          <td class="r ${cls(c5 && c5.srednia)}">${sg(c5 && c5.srednia)} <span class="mut">(${f(c5 && c5.t, 1)})</span></td><td class="r ${cls(c10.srednia)}">${sg(c10.srednia)} <span class="mut">(${f(c10.t, 1)})</span></td>
          <td class="r ${cls(c20 && c20.srednia)}">${sg(c20 && c20.srednia)} <span class="mut">(${f(c20 && c20.t, 1)})</span></td>
          <td class="r mut">${sg(r.h10_pol_I, 1)} / ${sg(r.h10_pol_II, 1)}</td><td class="r mut">${r.h10_poprzednio == null ? '' : sg(r.h10_poprzednio)}</td><td class="${c}">${o}</td></tr>`; }).join('');
      const cell = (x) => x ? `<td class="r ${cls(x.srednia)}">${sg(x.srednia)} <span class="mut">(${f(x.t, 1)})</span></td>` : '<td class="r mut">n/d</td>';
      const raport = rp && rynek === 'GPW' ? `<div class="card" style="margin-top:16px"><h3>Raporty okresowe: przed, w dniu i po publikacji</h3><div class="mut" style="font-size:12px;margin-bottom:8px">${f(rp.z_kursem, 0)} raportów (głównie półroczne od 2021). Nadwyżka ponad rynek równych wag w %, w nawiasie t. Kierunek = zysk netto kwartału względem tego samego kwartału rok wcześniej.</div><table><tr><th>Grupa</th><th class="r">N</th><th class="r">10 sesji przed</th><th class="r">5 sesji przed</th><th class="r">Dzień reakcji</th><th class="r">1 po</th><th class="r">5 po</th><th class="r">20 po</th></tr>${rp.tabela.map(r => `<tr><td>${esc(r.grupa)}</td><td class="r">${r.n}</td>${cell(r.pre10)}${cell(r.pre5)}${cell(r.ar0)}${cell(r.po1)}${cell(r.po5)}${cell(r.po20)}</tr>`).join('')}</table>
        <div style="margin-top:10px;font-size:13px">Prognoza terminu raportu (data sprzed roku + 365 dni): w ciągu 7 dni od faktu w ${f(rp.termin_prognoza.w_7_dni_pct, 0)}% przypadków (mediana błędu ${f(rp.termin_prognoza.mediana_bledu_dni, 0)} dzień, N=${rp.termin_prognoza.n}).</div>
        ${rp.nadchodzace.length ? `<div style="margin-top:8px;font-size:13px"><b>Przewidywane w najbliższych 45 dniach:</b> ${rp.nadchodzace.map(x => esc(x.przewidywana_data.slice(5)) + ' ' + esc(x.ticker || x.nazwa || '')).join(' · ')}</div>` : ''}</div>` : '';
      app.innerHTML = `<h1>Badanie zdarzeń</h1><div class="sub">Co robi kurs po komunikatach ESPI/EBI. Liczone co miesiąc, ostatnio ${esc(d.czas)} (${f(d.zdarzen_surowych, 0)} komunikatów). Wartości to nadwyżka ponad rynek równych wag, w %; w nawiasie statystyka t (powyżej 2 = raczej nie przypadek).</div>
        <div class="kd-tabs" style="grid-template-columns:repeat(2,1fr)">${tabs}</div>
        ${rynek === 'NC' ? '<div class="card" style="margin-top:12px"><b>Uwaga:</b> dane NewConnect są mniej wiarygodne (brak pełnych korekt scaleń i splitów oraz duże spready); traktuj jako hipotezy.</div>' : ''}
        <div class="card" style="margin-top:12px"><div style="margin-bottom:8px">Płynność spółek: ${pls}</div><div class="kd-scroll" style="max-height:680px"><table><tr><th>Zdarzenie</th><th class="r">N</th><th class="r" title="Reakcja w dniu komunikatu, nie do zarobienia bez wcześniejszej pozycji">Dzień reakcji</th><th class="r">Po 5 sesjach</th><th class="r">Po 10 sesjach</th><th class="r">Po 20 sesjach</th><th class="r" title="Średnia po 10 sesjach w pierwszej / drugiej połowie okresu">10 s.: połowy</th><th class="r" title="Wynik po 10 sesjach w poprzednim przebiegu">Poprzednio</th><th>Wiarygodność</th></tr>${tr}</table></div>
        <div class="mut" style="font-size:12px;margin-top:8px">Wejście po zamknięciu sesji reakcji (wykonalne), nie od ceny sprzed komunikatu. "Mocny" = przechodzi poprawkę na wielokrotne testy (FDR 10%), |t| ≥ 2 i ma ten sam znak w obu połowach okresu. Badanie opisuje przeszłość, nie jest obietnicą.</div></div>${raport}`;
    } catch (e) { app.innerHTML = '<h1>Badanie zdarzeń</h1><div class="sub">Błąd: ' + esc(e.message) + '</div>'; }
  };
})();

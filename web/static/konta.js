// Konta demo: widok jak w serwisie maklerskim (wirtualne środki). Odświeżanie na żywo w sesji.
(function () {
  const st = document.createElement('style');
  st.textContent = `
  .kd-tabs{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:16px}
  .kd-tab{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 16px;cursor:pointer;transition:border-color .15s}
  .kd-tab.on{border-color:var(--ac);box-shadow:0 0 0 1px var(--ac) inset}.kd-tab small{color:var(--mut);letter-spacing:.8px;text-transform:uppercase;font-size:11px}
  .kd-tab b{display:block;font-size:22px;color:#fff;margin:2px 0}
  .kd-head{display:flex;flex-wrap:wrap;gap:28px;align-items:flex-end}.kd-big{font-size:40px;font-weight:800;color:#fff;line-height:1}
  .kd-k small{display:block;color:var(--mut);font-size:11px;letter-spacing:.8px;text-transform:uppercase}.kd-k b{font-size:18px;color:#fff}
  .kd-live{font-size:12px;color:var(--mut)}.kd-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--mut);margin-right:6px}.kd-dot.on{background:var(--up);box-shadow:0 0 8px var(--up);animation:kdp 1.6s infinite}
  @keyframes kdp{50%{opacity:.35}}
  .kd-seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden;margin-left:12px}.kd-seg button{background:none;border:0;color:var(--mut);padding:4px 12px;cursor:pointer;font-size:12px}.kd-seg button.on{background:var(--ac);color:#041018}
  .kd-note{color:var(--mut);font-size:13px;padding:30px 10px;text-align:center}
  td.fl-up{animation:kdu .9s}td.fl-dn{animation:kdd .9s}@keyframes kdu{from{background:rgba(46,230,168,.35)}}@keyframes kdd{from{background:rgba(255,93,108,.35)}}
  .kd-tag{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;border:1px solid var(--line);color:var(--mut)}
  .kd-tag.k{color:var(--up);border-color:var(--up)}.kd-tag.s{color:var(--dn);border-color:var(--dn)}.kd-tag.z{color:var(--ac);border-color:var(--ac)}
  .kd-scroll{max-height:420px;overflow:auto}
  @media(max-width:860px){.kd-tabs{grid-template-columns:1fr}}`;
  document.head.appendChild(st);

  const $ = (s, r = document) => r.querySelector(s);
  const fp = v => v == null ? 'n/d' : Number(v).toLocaleString('pl-PL', {minimumFractionDigits: 2, maximumFractionDigits: 4});   // ceny z krokiem notowan (np. 65,975)
  const f = (v, d = 2) => v == null ? 'n/d' : Number(v).toLocaleString('pl-PL', {minimumFractionDigits: d, maximumFractionDigits: d});
  const sg = (v, d = 2) => v == null ? 'n/d' : (v > 0 ? '+' : '') + f(v, d);
  const cls = v => v == null ? '' : v >= 0 ? 'up' : 'dn';
  const esc = s => (s == null ? '' : String(s)).replace(/[&<>]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;'}[c]));
  let timer = null, view = 'dzis', prev = {};

  function chart(d) {
    const W = 900, H = 260, P = {l: 56, r: 12, t: 12, b: 24};
    let pts, xs, lab;
    if (view === 'dzis') { pts = d.krzywa_sesji.map(p => p.y); xs = d.krzywa_sesji.map(p => p.t); }
    else {   // od startu: punkt startowy (wplata) + zamkniecia sesji + biezaca wartosc, zeby wykres byl od pierwszego dnia
      const P = [{x: 'start', y: d.budzet}].concat(d.krzywa.map(p => ({x: p.x, y: p.y})));
      if (d.sesja && d.sesja.data && !P.some(p => p.x === d.sesja.data)) P.push({x: d.sesja.data, y: d.wartosc});
      pts = P.map(p => p.y); xs = P.map(p => p.x);
    }
    if (pts.length < 2) return `<div class="kd-note">${view === 'dzis' ? 'Wykres sesji pojawi się, gdy konto będzie miało pozycje w trakcie sesji (od jutra od 9:00).' : 'Wykres od startu pojawi się po kolejnych sesjach (teraz jest jeden punkt: ' + (pts[0] != null ? f(pts[0]) + ' zł' : 'brak') + ').'}</div>`;
    let wig = [];
    if (view !== 'dzis' && d.wig.length) { const m = {start: d.budzet}; d.wig.forEach(p => m[p.x] = p.y); wig = xs.map(x => m[x] ?? null); }
    let bl = [], bb = null;
    if (view !== 'dzis' && d.bliznieta && d.bliznieta.length) { const m = {start: {y: d.budzet, lo: d.budzet, hi: d.budzet}}; d.bliznieta.forEach(p => m[p.x] = p); bb = xs.map(x => m[x] || null); bl = bb.map(p => p ? p.y : null); }
    const all = pts.concat(wig.filter(v => v != null), bl.filter(v => v != null), [d.budzet]);
    let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * 0.1 || hi * 0.002; lo -= pad; hi += pad;
    const X = i => P.l + (W - P.l - P.r) * i / (pts.length - 1), Y = v => P.t + (H - P.t - P.b) * (1 - (v - lo) / (hi - lo));
    const line = arr => arr.map((v, i) => v == null ? '' : (i && arr[i - 1] != null ? 'L' : 'M') + X(i).toFixed(1) + ',' + Y(v).toFixed(1)).join(' ');
    const col = pts[pts.length - 1] >= d.budzet ? 'var(--up)' : 'var(--dn)';
    const ticks = [0, .25, .5, .75, 1].map(k => lo + (hi - lo) * k);
    const xl = [0, Math.floor(pts.length / 2), pts.length - 1].map(i => `<text x="${X(i)}" y="${H - 6}" fill="var(--mut)" font-size="11" text-anchor="${i === 0 ? 'start' : i === pts.length - 1 ? 'end' : 'middle'}">${esc(xs[i])}</text>`).join('');
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">${ticks.map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--line)"/><text x="${P.l - 6}" y="${Y(t) + 4}" fill="var(--mut)" font-size="11" text-anchor="end">${f(t, 0)}</text>`).join('')}
      <line x1="${P.l}" x2="${W - P.r}" y1="${Y(d.budzet)}" y2="${Y(d.budzet)}" stroke="var(--mut)" stroke-dasharray="5 5"/>
      ${wig.length ? `<path d="${line(wig)}" fill="none" stroke="var(--ac)" stroke-width="1.6" stroke-dasharray="4 3" opacity=".8"/>` : ''}
      ${bl.length && bb.filter(p => p).length > 1 ? `<path d="${(() => { const ix = bb.map((p, i) => p ? i : -1).filter(i => i >= 0); return 'M' + ix.map(i => X(i).toFixed(1) + ',' + Y(bb[i].hi).toFixed(1)).join(' L') + ' ' + ix.slice().reverse().map(i => 'L' + X(i).toFixed(1) + ',' + Y(bb[i].lo).toFixed(1)).join(' ') + ' Z'; })()}" fill="var(--mut)" opacity=".15"/><path d="${line(bl)}" fill="none" stroke="var(--mut)" stroke-width="1.6" opacity=".9"/>` : ''}
      <path d="${line(pts)} L${X(pts.length - 1)},${Y(lo)} L${X(0)},${Y(lo)} Z" fill="${col}" opacity=".08"/>
      <path d="${line(pts)}" fill="none" stroke="${col}" stroke-width="2.4"/>
      <circle cx="${X(pts.length - 1)}" cy="${Y(pts[pts.length - 1])}" r="4" fill="${col}"/>${xl}</svg>
      <div class="mut" style="font-size:12px">${view === 'dzis' ? 'Wartość konta w sesji, minuta po minucie.' : 'Wartość konta po sesjach'}${wig.length ? ' · linia przerywana niebieska: WIG przeliczony na budżet konta' : ''}${bl.length ? ' · szara linia i pasmo: losowy bliźniak (mediana i zakres 10-90% z 25 losowych portfeli o tych samych zasadach)' : ''} · szara kreska: wpłata początkowa</div>`;
  }

  const sc = v => v > 0 ? 'up' : v < 0 ? 'dn' : '';
  function anal(isin) {
    const a = window._rek && window._rek.analiza && window._rek.analiza[isin]; if (!a) return '';
    return `<span title="${esc(a.opis.join(' | '))}">Tech <b class="${sc(a.tech)}">${a.tech > 0 ? '+' : ''}${a.tech}</b> · Fund <b class="${sc(a.fund)}">${a.fund > 0 ? '+' : ''}${a.fund}</b>${a.raport ? '<br>raport ' + esc(a.raport) : ''}</span>`;
  }
  function planyHtml() {
    const P = (window._rek && window._rek.plany || []).filter(p => p.status === 'aktywny' || p.status === 'oczekuje');
    if (!P.length) return '<div class="mut">Brak aktywnych planów wejścia.</div>';
    return '<div class="kd-scroll"><table><tr><th>Spółka</th><th class="r">Transza</th><th class="r">Poziom wejścia</th><th class="r">Kwota</th><th>Ważny do</th><th>Analiza</th></tr>' + P.map(p => `<tr><td><b>${esc(p.ticker)}</b></td><td class="r">${p.transza}</td><td class="r">${p.status === 'oczekuje' ? 'od ' + esc(p.aktywacja) : f(p.poziom)}</td><td class="r">${f(p.kwota, 0)} zł</td><td>${esc(p.valid_until)}</td><td class="mut" style="font-size:12px">${anal(p.isin)}</td></tr>`).join('') + '</table></div>';
  }
  function trafHtml() {
    const T = window._rek && window._rek.trafnosc || {}, k = Object.keys(T);
    if (!k.length) return '<div class="mut">Brak ocenionych rekomendacji. Ocena następuje 5, 10 i 20 sesji po wydaniu rekomendacji.</div>';
    return '<table><tr><th>Reguła</th><th class="r">Ocenione</th><th class="r">Trafne</th><th class="r">Śr. wynik ponad WIG po 10 sesjach</th></tr>' + k.map(r => `<tr><td>${esc(r)}</td><td class="r">${T[r].ile}</td><td class="r">${T[r].trafnosc_pct}%</td><td class="r ${cls(T[r].sr_10)}">${sg(T[r].sr_10)}%</td></tr>`).join('') + '</table>';
  }
  function kartaHtml() {
    const k = window._karta; if (!k) return '<div class="mut">Karta strategii jeszcze nie policzona.</div>';
    const lata = Object.keys(k.roczne).map(y => `<tr><td>${y}</td><td class="r ${cls(k.roczne[y].strategia)}">${sg(k.roczne[y].strategia, 1)}%</td><td class="r ${cls(k.roczne[y].wig)}">${k.roczne[y].wig == null ? 'n/d' : sg(k.roczne[y].wig, 1) + '%'}</td></tr>`).join('');
    return `<div class="kd-head" style="gap:24px"><div class="kd-k"><small>CAGR (po kosztach)</small><b>${sg(k.cagr_pct, 1)}%</b></div><div class="kd-k"><small>WIG</small><b>${sg(k.cagr_wig_pct, 1)}%</b></div><div class="kd-k"><small>Sharpe</small><b>${f(k.sharpe)}</b></div><div class="kd-k"><small>Maks. spadek</small><b class="dn">${f(k.max_obsuniecie_pct, 1)}%</b></div><div class="kd-k"><small>Lata lepsze od WIG</small><b>${esc(k.lata_lepsze_od_wig)}</b></div><div class="kd-k"><small>CAGR bez roku ${esc(k.najlepszy_rok)}</small><b>${sg(k.cagr_bez_najlepszego_roku_pct, 1)}%</b></div><div class="kd-k"><small>Percentyl vs losowe portfele</small><b>${f(k.losowe.percentyl_cagr, 0)}</b></div></div>
      <div class="mut" style="font-size:12px;margin:8px 0">Okres ${esc(k.okres)}; spółki wycofane dołączone (${k.spolek_wycofanych_dodanych}); koszt ${k.koszt_na_strone_pb} pb na stronę zależny od płynności; losowe portfele (${k.losowe.n}): CAGR p5/p50/p95 = ${k.losowe.cagr_p5_p50_p95.join(' / ')}%. ${esc(k.zastrzezenie)}</div>
      <details><summary>Wyniki rok po roku</summary><table><tr><th>Rok</th><th class="r">Strategia</th><th class="r">WIG</th></tr>${lata}</table></details>`;
  }
  function draw(list, d) {
    const tabs = list.map(a => `<div class="kd-tab ${a.pid === d.pid ? 'on' : ''}" data-pid="${a.pid}" role="tab" tabindex="0" aria-selected="${a.pid === d.pid}"><small>${esc(a.nazwa)}</small>${a.do_decyzji ? `<span style="float:right;background:#d33;color:#fff;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:700">${a.do_decyzji} do decyzji</span>` : ''}<b>${f(a.wartosc, 0)} zł</b><span class="${cls(a.dzien_pct)}">${sg(a.dzien_pct)}% dziś</span> · <span class="${cls(a.wynik_pct)}">${sg(a.wynik_pct)}% od startu</span></div>`).join('');
    const rows = d.pozycje.map(p => {
      const k = prev[p.ticker], fl = k != null && p.kurs != null && p.kurs !== k ? (p.kurs > k ? 'fl-up' : 'fl-dn') : '';
      return `<tr><td><b>${esc(p.ticker)}</b> <span class="mut" style="font-size:12px">${esc(p.name)}</span></td><td class="r">${p.qty}</td><td class="r">${f(p.avg)}</td><td class="r ${fl}">${f(p.kurs)}</td><td class="r ${cls(p.zm_dnia_pct)}">${sg(p.zm_dnia_pct)}%</td>
        <td class="r">${f(p.wartosc)}</td><td class="r">${f(p.udzial_pct, 1)}%</td><td class="r ${cls(p.dzien_zl)}">${sg(p.dzien_zl)}</td><td class="r ${cls(p.wynik_zl)}">${sg(p.wynik_zl)} <small>(${sg(p.wynik_pct)}%)</small></td>
        <td class="r">${p.stop != null ? fp(p.stop) : '–'}</td><td class="r mut">${p.do_stopa_pct != null ? f(p.do_stopa_pct) + '%' : ''}</td><td class="mut" style="font-size:12px;min-width:150px">${anal(p.isin)}</td><td><button class="kd-btn" data-sprzedaj="${esc(p.isin)}" data-t="${esc(p.ticker)}" data-q="${p.qty}">Sprzedaj</button></td></tr>`;
    }).join('') || '<tr><td colspan="13" class="mut">brak pozycji</td></tr>';
    d.pozycje.forEach(p => prev[p.ticker] = p.kurs);
    const zl = d.zlecenia.map(o => `<tr><td>${esc(o.utworzono)}</td><td>${esc(o.ticker)}</td><td><span class="kd-tag z">${esc(o.typ)}</span> ${esc(o.strona)}</td><td class="r">${o.ilosc}</td><td class="r">${o.cena != null ? fp(o.cena) : 'rynkowa'}</td><td class="mut" style="font-size:12px">${esc(o.zrodlo)}: ${esc(o.opis)}</td><td><button class="kd-btn" data-anuluj="${o.id}">Anuluj</button></td></tr>`).join('') || '<tr><td colspan="7" class="mut">brak otwartych zleceń</td></tr>';
    const pr = d.protokol.map(e => {
      const k = e.rodzaj === 'Kupno' ? 'k' : e.rodzaj === 'Sprzedaż' ? 's' : 'z';
      return `<tr><td class="mut" style="white-space:nowrap">${esc(e.czas)}</td><td><span class="kd-tag ${k}">${esc(e.rodzaj)}</span></td><td><b>${esc(e.ticker)}</b></td><td class="r">${e.ilosc ?? ''}</td><td class="r">${e.cena != null ? fp(e.cena) : ''}</td><td class="r">${e.wartosc != null ? f(e.wartosc) : ''}</td><td class="r mut">${e.prowizja != null ? f(e.prowizja) : ''}</td><td class="mut" style="font-size:12px">${esc(e.opis)}</td></tr>`;
    }).join('');
    const rekHtml = (window._rek && window._rek.rekom_sys.filter(r => r.status === 'open').map(r => `<div style="padding:8px 0;border-bottom:1px solid #eee"><b>${esc(r.ticker)}</b> <span class="kd-tag z">${esc(r.akcja)}</span> <span class="mut" style="font-size:12px">${esc(r.czas)}</span><br>${esc(r.tresc)}<br>${r.regula.startsWith('wygasl_') ? `<button class="kd-btn" data-dec="rynek" data-r="${r.id}">Kup po rynku</button> <button class="kd-btn" data-dec="zmien" data-r="${r.id}">Zmień poziom</button>` : `<button class="kd-btn" data-dec="wykonaj" data-r="${r.id}">${r.akcja === 'plan' ? 'Anuluj plan' : r.akcja === 'warn' ? 'Przyjmuję do wiadomości' : r.regula === 'radar_nowa' ? 'Utwórz plan wejścia' : 'Wykonaj'}</button>`} <button class="kd-btn" data-dec="odrzuc" data-r="${r.id}">Odrzuć</button></div>`).join('')) || '<div class="mut">Brak rekomendacji wymagających decyzji.</div>';
    const s = d.sesja; const keep = document.getElementById('kd-ticket');
    $('#app').innerHTML = `<h1>Konta demo</h1><div class="sub">Wirtualne środki, zasady jak na koncie maklerskim: kursy z GPW z opóźnieniem ok. 15 minut, zlecenia wykonywane tylko w sesji (9:00–17:05), prowizja 0,39% (min. 5 zł), stop loss wykonywany automatycznie. Wirtualne konta edukacyjne: to nie jest rekomendacja inwestycyjna ani porada, przeszłe wyniki nie gwarantują przyszłych.</div>
    <div class="kd-tabs" role="tablist" aria-live="polite">${tabs}</div>
    <div id="kd-slot"></div>
    <div class="card" style="margin-top:16px"><h3>Do decyzji (rekomendacje systemu)</h3>${window._mk ? `<div class="mut" style="font-size:13px;margin-bottom:6px"><b>Rynek: ${esc(window._mk.rezim)}.</b> ${esc(window._mk.opis.join('; '))}</div>` : ''}${rekHtml}</div>
    <div class="card"><div class="kd-head"><div><div class="kd-live"><span class="kd-dot ${s.otwarta ? 'on' : ''}"></span>${s.otwarta ? 'Sesja trwa' : 'Sesja zamknięta'} · odświeżono ${esc(s.czas)}</div><div class="kd-big">${f(d.wartosc)} zł</div></div>
      <div class="kd-k"><small>Zmiana dziś</small><b class="${cls(d.dzien_zl)}">${sg(d.dzien_zl)} zł (${sg(d.dzien_pct)}%)</b></div>
      <div class="kd-k"><small>Wynik od startu</small><b class="${cls(d.wynik_zl)}">${sg(d.wynik_zl)} zł (${sg(d.wynik_pct)}%)</b></div>
      <div class="kd-k"><small>WIG od startu</small><b class="${cls(d.wig_od_startu_pct)}">${sg(d.wig_od_startu_pct)}%</b></div>
      <div class="kd-k"><small>Akcje</small><b>${f(d.akcje)} zł</b></div><div class="kd-k"><small>Gotówka</small><b>${f(d.gotowka)} zł</b></div>
      <div class="kd-k"><small>Maks. spadek</small><b class="${cls(d.max_spadek_pct)}">${f(d.max_spadek_pct)}%</b></div><div class="kd-k"><small>Prowizje</small><b>${f(d.prowizje)} zł</b></div></div>
      <div class="mut" style="margin-top:10px;font-size:13px">${esc(d.opis)}</div>${d.profil ? `<div style="margin-top:8px;font-size:13px"><b>Profil: ${esc(d.profil.nazwa)}</b> · cel: ${esc(d.profil.cel)} · tolerancja straty: ${esc(d.profil.tolerancja_straty)} · horyzont: ${esc(d.profil.horyzont)} · styl: ${esc(d.profil.styl)}</div>` : ''}</div>
    <div class="card" style="margin-top:16px"><h3>Plany wejścia</h3>${planyHtml()}</div>
    <div class="card" style="margin-top:16px"><h3>Trafność rekomendacji systemu (po fakcie, względem WIG)</h3>${trafHtml()}</div>
    <div class="card" style="margin-top:16px"><h3>Karta strategii (backtest historyczny, nie obietnica)</h3>${kartaHtml()}</div>
    <div class="card" style="margin-top:16px"><h3>Wykres <span class="kd-seg"><button data-v="dzis" class="${view === 'dzis' ? 'on' : ''}">Dzisiejsza sesja</button><button data-v="start" class="${view === 'start' ? 'on' : ''}">Od startu</button></span></h3>${chart(d)}</div>
    <div class="card" style="margin-top:16px"><h3>Pozycje (${d.pozycje.length})</h3><div style="overflow-x:auto"><table><tr><th>Instrument</th><th class="r">Ilość</th><th class="r">Śr. cena</th><th class="r">Kurs</th><th class="r">Zm. dnia</th><th class="r">Wartość</th><th class="r">Udział</th><th class="r">Dziś zł</th><th class="r">Wynik</th><th class="r">Stop</th><th class="r">Do stopa</th><th>Analiza</th><th></th></tr>${rows}</table></div></div>
    <div class="grid g2" style="margin-top:16px;grid-template-columns:1fr"><div class="card"><h3>Otwarte zlecenia (${d.zlecenia.length})</h3><div class="kd-scroll"><table><tr><th>Złożone</th><th>Instrument</th><th>Rodzaj</th><th class="r">Ilość</th><th class="r">Cena</th><th>Źródło i opis</th><th></th></tr>${zl}</table></div></div>
    <div class="card"><h3>Protokół zdarzeń <a class="kd-btn" href="/api/konta/${d.pid}/wyciag.csv" style="text-decoration:none">Pobierz wyciąg CSV</a> <a class="kd-btn" href="/api/konta/${d.pid}/skrot" target="_blank" style="text-decoration:none">Skrót kontrolny</a></h3><div class="kd-scroll"><table><tr><th>Czas</th><th>Zdarzenie</th><th>Instrument</th><th class="r">Ilość</th><th class="r">Cena</th><th class="r">Wartość</th><th class="r">Prowizja</th><th>Opis</th></tr>${pr}</table></div></div></div>`;
    const slot = document.getElementById('kd-slot');
    if (keep && keep.dataset.pid === String(d.pid)) slot.replaceWith(keep); else slot.replaceWith(bilet(d));
    document.querySelectorAll('[data-sprzedaj]').forEach(b => b.onclick = () => { const t = document.getElementById('kd-ticket'); t.querySelector('[name=side]').value = 'sell'; t.querySelector('[name=isin]').value = b.dataset.sprzedaj; t.querySelector('[name=szuk]').value = b.dataset.t; t.querySelector('[name=qty]').value = b.dataset.q; t.querySelector('[name=type]').value = 'market'; t.scrollIntoView({behavior: 'smooth'}); });
    document.querySelectorAll('[data-dec]').forEach(b => b.onclick = async () => { b.disabled = true; await fetch(`/api/rekom/${b.dataset.r}/decyzja`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({decyzja: b.dataset.dec, cena: b.dataset.dec === 'zmien' ? prompt('Nowy poziom wejścia (zł):') : undefined})}); load(d.pid); });
    document.querySelectorAll('[data-anuluj]').forEach(b => b.onclick = async () => { b.disabled = true; await fetch(`/api/portfel/${d.pid}/order/${b.dataset.anuluj}/cancel`, {method: 'POST'}); load(d.pid); });
    document.querySelectorAll('.kd-tab').forEach(t => { t.onclick = () => { location.hash = '#/konta/' + t.dataset.pid; }; t.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); t.onclick(); } }; });
    document.querySelectorAll('.kd-seg button').forEach(b => b.onclick = () => { view = b.dataset.v; draw(list, d); });
  }

  function bilet(d) {
    const t = document.createElement('div'); t.id = 'kd-ticket'; t.dataset.pid = d.pid; t.className = 'card'; t.style.marginTop = '16px';
    t.innerHTML = `<h3>Złóż zlecenie</h3><div style="display:flex;flex-wrap:wrap;gap:8px;align-items:end">
      <label>Instrument<br><input name="szuk" autocomplete="off" placeholder="nazwa lub ticker" style="width:180px"><input type="hidden" name="isin"><div class="kd-sug" style="position:absolute;background:#fff;border:1px solid #ccc;z-index:9"></div></label>
      <label>Strona<br><select name="side"><option value="buy">Kupno</option><option value="sell">Sprzedaż</option></select></label>
      <label>Rodzaj<br><select name="type"><option value="market">Rynkowe</option><option value="limit">Limit</option><option value="stop">Stop</option><option value="trailing">Trailing stop</option><option value="take_profit">Take profit</option></select></label>
      <label>Ilość<br><input name="qty" type="number" min="1" style="width:90px"></label>
      <label>Cena / wyzwolenie / odstęp %<br><input name="price" type="number" step="0.01" style="width:130px"></label>
      <label>Ważność<br><select name="valid"><option value="day">na dzień</option><option value="gtc">do odwołania</option></select></label>
      <button class="kd-btn" name="ok">Złóż zlecenie</button></div>
      <div class="mut" style="font-size:12px;margin-top:6px" id="kd-msg">Zlecenia rynkowe i stopy wykonuje silnik w sesji (9:00–17:05) po najlepszej ofercie; poza sesją czekają w kolejce.</div>`;
    const q = n => t.querySelector(`[name=${n}]`), sug = t.querySelector('.kd-sug'); let tm;
    q('szuk').oninput = () => { clearTimeout(tm); q('isin').value = ''; tm = setTimeout(async () => { const v = q('szuk').value; if (!v) { sug.innerHTML = ''; return; } const r = await (await fetch('/api/search?qs=' + encodeURIComponent(v))).json(); sug.innerHTML = r.map(x => `<div data-i="${esc(x.isin)}" data-t="${esc(x.ticker || x.name)}" style="padding:3px 8px;cursor:pointer">${esc(x.ticker || '')} ${esc(x.name)}</div>`).join(''); sug.querySelectorAll('div').forEach(e => e.onclick = () => { q('isin').value = e.dataset.i; q('szuk').value = e.dataset.t; sug.innerHTML = ''; }); }, 250); };
    q('ok').onclick = async () => {
      const ty = q('type').value, p = parseFloat(q('price').value), body = {isin: q('isin').value, side: q('side').value, type: ty, qty: parseInt(q('qty').value), valid: q('valid').value, note: 'Ręcznie'};
      if (ty === 'limit' || ty === 'take_profit') body.limit_price = p; else if (ty === 'stop') body.trigger_price = p; else if (ty === 'trailing') body.trail_pct = p;
      const m = t.querySelector('#kd-msg'); if (!body.isin || !body.qty) { m.textContent = 'Wybierz instrument z listy i podaj ilość.'; return; }
      const r = await fetch(`/api/portfel/${d.pid}/order`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      if (r.ok) { m.textContent = 'Zlecenie przyjęte.'; load(d.pid); } else { const e = await r.json().catch(() => ({})); m.textContent = 'Odrzucone: ' + (e.detail || r.status); }
    };
    return t;
  }

  async function load(pid) {
    try {
      const list = await (await fetch('/api/konta')).json();
      if (!list.length) { $('#app').innerHTML = '<h1>Konta demo</h1><div class="sub">Brak kont.</div>'; return; }
      const id = list.some(a => String(a.pid) === String(pid)) ? +pid : list[0].pid;
      const d = await (await fetch('/api/konta/' + id)).json(); try { window._karta = d.strategia_plik ? await fetch('/api/karta/' + d.strategia_plik).then(r => r.ok ? r.json() : null) : null; } catch (e) { window._karta = null; } try { window._mk = await (await fetch('/api/analiza/makro')).json(); } catch (e) { window._mk = null; } try { window._rek = await (await fetch('/api/rekom/' + id)).json(); } catch (e) { window._rek = null; }
      if (!location.hash.startsWith('#/konta')) return;
      const mb = document.getElementById('mainBody') || document.scrollingElement, sy = mb.scrollTop, inner = [...document.querySelectorAll('.kd-scroll')].map(e => e.scrollTop); draw(list, d); mb.scrollTop = sy; document.querySelectorAll('.kd-scroll').forEach((e, i) => { if (inner[i]) e.scrollTop = inner[i]; });   // zachowanie przewijania tabel przy odswiezaniu (audyt D1)
      clearTimeout(timer); timer = setTimeout(() => { if (location.hash.startsWith('#/konta')) load(pid); }, d.sesja.otwarta ? 5000 : 30000);
    } catch (e) { $('#app').innerHTML = '<h1>Konta demo</h1><div class="sub">Błąd ładowania: ' + esc(e.message) + '</div>'; }
  }
  window.kontaDemo = function (pid) { clearTimeout(timer); prev = {}; $('#app').innerHTML = '<h1>Konta demo</h1><div class="sub">ładowanie…</div>'; load(pid); };
})();

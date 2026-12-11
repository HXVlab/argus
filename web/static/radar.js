// Radar v1: ranking spółek GPW na najbliższy czas wg profilu konta; skuteczność liczona po fakcie.
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const f = (v, d = 2) => v == null ? 'n/d' : Number(v).toLocaleString('pl-PL', {minimumFractionDigits: d, maximumFractionDigits: d});
  const sg = (v, d = 2) => v == null ? 'n/d' : (v > 0 ? '+' : '') + f(v, d);
  const cls = v => v == null ? '' : v >= 0 ? 'up' : 'dn';
  const esc = s => (s == null ? '' : String(s)).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const PROF = [['10k', 'Młody gracz (10 tys.)'], ['100k', 'Pragmatyk (100 tys.)'], ['500k', 'Biznesmen (500 tys.)'], ['nc', 'NewConnect (monitoring)']];
  window.radarKarta = async function (profil) {
    profil = PROF.some(p => p[0] === profil) ? profil : '100k';
    const app = $('#app'); app.innerHTML = '<h1>Radar spółek</h1><div class="sub">liczenie…</div>';
    try {
      const [d, sk] = await Promise.all([fetch('/api/radar?profil=' + profil + '&n=30').then(r => r.json()), fetch('/api/radar/skutecznosc').then(r => r.json())]);
      if (!location.hash.startsWith('#/radar')) return;
      const tabs = PROF.map(p => `<a class="kd-tab ${p[0] === profil ? 'on' : ''}" href="#/radar/${p[0]}" style="text-decoration:none;display:block"><small>${esc(p[1])}</small></a>`).join('');
      const wiersze = d.lista.map(r => `<tr><td class="r">${r.pozycja}</td><td><a href="#/c/${esc(r.isin)}"><b>${esc(r.ticker || '')}</b></a> <span class="mut" style="font-size:12px">${esc(r.nazwa)}</span></td><td class="r"><b>${f(r.wynik)}</b></td>
        <td class="mut" style="font-size:12px">zmienność ${sg(r.skladowe.zmiennosc, 1)} · momentum ${sg(r.skladowe.momentum, 1)} · ${profil === 'nc' ? 'brak skoków' : 'max 52t'} ${sg(r.skladowe.max52t, 1)} · zysk ${sg(r.skladowe.zysk, 1)} · zdarzenia ${sg(r.skladowe.zdarzenia, 1)}</td>
        <td style="font-size:12px">${esc(r.uzasadnienie.join('; '))}</td><td class="r">${f(r.kurs)}</td><td class="r">${f(r.koszt_wejscia_pct)}%</td></tr>`).join('');
      const p = sk.profile[profil], ok = ['o5', 'o10', 'o20', 'o60'].some(k => p[k].n_top);
      const skut = ok ? '<table><tr><th>Horyzont</th><th class="r">Top 10: wynik ponad WIG</th><th class="r">Wszystkie w rankingu</th><th class="r">Trafność top 10</th><th class="r">N</th></tr>' + [['o5', '5 sesji'], ['o10', '10 sesji'], ['o20', '20 sesji'], ['o60', '60 sesji']].map(([k, l]) => `<tr><td>${l}</td><td class="r ${cls(p[k].top10_sr)}">${p[k].top10_sr == null ? 'brak' : sg(p[k].top10_sr) + '%'}</td><td class="r">${p[k].wszyscy_sr == null ? 'brak' : sg(p[k].wszyscy_sr) + '%'}</td><td class="r">${p[k].trafnosc_top_pct == null ? 'brak' : p[k].trafnosc_top_pct + '%'}</td><td class="r">${p[k].n_top}</td></tr>`).join('') + '</table>' : `<div class="mut">Za wcześnie na ocenę: log ma ${sk.dni_w_logu} dni, a pierwsza ocena (5 sesji) pojawi się po tygodniu. Każdego dnia po sesji zapisujemy pełny ranking, a potem liczymy, jak spółki z góry listy wypadły względem WIG.</div>`;
      app.innerHTML = `<h1>Radar spółek</h1><div class="sub">Ranking GPW wg profilu konta, stan z sesji ${esc(d.data)} (spółki z obrotem od ${f(d.min_obrot_tys, 0)} tys. zł dziennie, ${d.ile_w_uniwersum} w uniwersum). Wagi ustalone z góry, bez dopasowania do historii. ${esc(d.uwaga)}</div>
        <div class="kd-tabs" style="grid-template-columns:repeat(4,1fr)">${tabs}</div>
        ${d.nowe_w_top.length ? `<div class="card" style="margin-bottom:16px"><b>Nowe w pierwszej ${d.lista.length}:</b> ${esc(d.nowe_w_top.join(', '))}</div>` : ''}
        <div class="card"><h3>Ranking (${esc(d.nazwa)})</h3><div class="kd-scroll" style="max-height:640px"><table><tr><th class="r">#</th><th>Spółka</th><th class="r">Wynik</th><th>Składowe (punkty)</th><th>Uzasadnienie</th><th class="r">Kurs</th><th class="r">Koszt wejścia</th></tr>${wiersze}</table></div></div>
        <div class="card" style="margin-top:16px"><h3>Skuteczność po fakcie (względem WIG)</h3>${skut}</div>`;
    } catch (e) { app.innerHTML = '<h1>Radar spółek</h1><div class="sub">Błąd: ' + esc(e.message) + '</div>'; }
  };
})();

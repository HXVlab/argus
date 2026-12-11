// Wykres jak w aplikacji maklerskiej: linia, obszar, swiece, OHLC, Heikin-Ashi; interwaly D/T/M; zakresy; wskazniki; podwykresy; log; zoom i przesuwanie.
class PChart {
  constructor(host, rows, o = {}) {
    this.host = host; this.opts = o; this.ib = {}; this.base = this.mapRows(rows);
    this.st = Object.assign({type: 'candle', tf: 'D', range: '1R', ind: {sma20: false, sma50: true, sma200: false, ema20: false, bb: false}, sub: {t: true, v: false, rsi: false, macd: false}, log: false}, o);
    this.hasVol = true;
    this.build(); this.recalc(); this.setRange(this.st.range); this.vis(); new ResizeObserver(() => this.draw()).observe(this.host);
  }
  loadLines() { try { this.lines = JSON.parse(localStorage.getItem('pc_lines_' + (this.opts.key || '')) || '[]'); } catch (e) { this.lines = []; } }
  rt(d) { return this.isIntra() || !this.st.adj || !this.adjR ? 1 : (this.adjR[d.slice(0, 10)] || 1); }
  saveLines() { try { localStorage.setItem('pc_lines_' + (this.opts.key || ''), JSON.stringify(this.lines)); } catch (e) {} this.draw(); }
  drawClick(e) {
    if (!this.inv || this.st.type == 'pf') return false; const r0 = this.cv.getBoundingClientRect(), x = e.clientX - r0.left, y = e.clientY - r0.top, i = this.idxAt(x);
    if (i == null || y < 8 || y > this.PHh - 18) return false; const pd = this.inv(y), d = this.isIntra() ? this.bars[i].d : this.bars[i].d.slice(0, 10), p = pd / this.rt(d);   // cena zapisywana w skali surowej (bez korekty o operacje)
    if (this.dm == 'h') { this.lines.push({t: 'h', p: pd}); this.saveLines(); return true; }
    if (!this.tmp) { this.tmp = {d1: d, p1: p}; this.draw(); return true; }
    this.lines.push({t: 't', d1: this.tmp.d1, p1: this.tmp.p1, d2: d, p2: p}); this.tmp = null; this.saveLines(); return true;
  }
  pf() {
    const b = this.bars || this.base, it = this.isIntra(); if (b.length < (it ? 8 : 30)) return {cols: [], box: 1};
    const last = b[b.length - 1].c, raw = last * (it ? .0025 : .01), pw = Math.pow(10, Math.floor(Math.log10(raw))), box = [1, 2, 2.5, 5, 10].map(m => m * pw).reduce((a, v) => Math.abs(v - raw) < Math.abs(a - raw) ? v : a);
    const bx = v => Math.floor(v / box + 1e-9); let cols = [], cur = null;
    for (const r of b) { const k = bx(r.c);
      if (!cur) { cur = {dir: null, lo: k, hi: k, d: r.d}; continue; }
      if (cur.dir == null) { if (k >= cur.hi + 1) { cur.dir = 'X'; cur.hi = k; } else if (k <= cur.lo - 1) { cur.dir = 'O'; cur.lo = k; } continue; }
      if (cur.dir == 'X') { if (k > cur.hi) cur.hi = k; else if (k <= cur.hi - 3) { cols.push(cur); cur = {dir: 'O', hi: cur.hi - 1, lo: k, d: r.d}; } }
      else { if (k < cur.lo) cur.lo = k; else if (k >= cur.lo + 3) { cols.push(cur); cur = {dir: 'X', lo: cur.lo + 1, hi: k, d: r.d}; } }
    }
    if (cur && cur.dir) cols.push(cur); return {cols, box};
  }
  drawPF() {
    const cv = this.cv, dpr = devicePixelRatio || 1, W = this.W = cv.clientWidth || this.host.clientWidth, x = cv.getContext('2d'), {cols, box} = this.pf();
    const H = 420; cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + 'px'; x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, W, H); this.inv = null; this.L = 8; this.R = 62; this.panels = [];
    const el = this.host.querySelector('.pc-stats'); if (el) { el.innerHTML = `<div class="ps-h">Wykres punktowo-symboliczny: pole = <b>${f(box, box < 1 ? 2 : 1)}</b>, zwrot po <b>3</b> polach, oparty na kursach zamknięcia (${this.isIntra() ? 'świece ' + this.st.tf + ' min' : {D: 'dziennych', W: 'tygodniowych', M: 'miesięcznych'}[this.st.tf]}) <span class="mut">(${cols.length} kolumn; X = wzrost, O = spadek; interwał wybierasz przyciskami nad wykresem)</span></div>`; this._sk = null; }
    if (!cols.length) { x.fillStyle = '#7f93bd'; x.font = '13px system-ui'; x.fillText(this.isIntra() ? 'Za mało danych śróddziennych dla P&F (min. 8 świec).' : 'za mało danych', 12, 30); return; }
    const vc = Math.max(10, Math.floor((W - 70) / 14)), sh = cols.slice(-vc), lo = Math.min(...sh.map(c => c.lo)), hi = Math.max(...sh.map(c => c.hi)), rows = hi - lo + 1, ch = Math.min(18, (H - 40) / rows), cw = (W - 70) / sh.length, T = 10;
    x.font = '10px system-ui'; const Y = k => T + (hi - k) * ch;
    for (let k = lo; k <= hi; k++) { x.strokeStyle = '#1f2b4a'; x.beginPath(); x.moveTo(8, Y(k) + ch); x.lineTo(W - 62, Y(k) + ch); x.stroke(); if ((k - lo) % Math.max(1, Math.round(rows / 14)) == 0) { x.fillStyle = '#7f93bd'; x.fillText(f(k * box, box < 1 ? 2 : 1), W - 58, Y(k) + ch / 2 + 3); } }
    sh.forEach((c, i) => { const cx = 8 + i * cw + cw / 2; for (let k = c.lo; k <= c.hi; k++) { const cy = Y(k) + ch / 2; if (c.dir == 'X') { x.strokeStyle = '#2ee6a8'; x.lineWidth = 1.6; const w = Math.min(cw, ch) * .32; x.beginPath(); x.moveTo(cx - w, cy - w); x.lineTo(cx + w, cy + w); x.moveTo(cx + w, cy - w); x.lineTo(cx - w, cy + w); x.stroke(); } else { x.strokeStyle = '#ff5d6c'; x.lineWidth = 1.6; x.beginPath(); x.ellipse(cx, cy, Math.min(cw, ch) * .34, Math.min(cw, ch) * .34, 0, 0, 7); x.stroke(); } }
      if (i % Math.max(1, Math.round(70 / cw)) == 0) { x.fillStyle = '#7f93bd'; x.fillText(this.isIntra() ? c.d.slice(11, 16) : c.d.slice(2, 7), cx - 14, H - 8); } });
    x.lineWidth = 1;
  }
  mapRows(rows) { return rows.filter(r => r.close != null).map(r => ({d: r.date, o: r.open ?? r.close, h: r.high ?? r.close, l: r.low ?? r.close, c: r.close, v: r.volume, t: r.turnover_k, n: r.trades})); }
  async reloadAdj() { try { const rows = await this.opts.adjLoad(!!this.st.adj); if (this.st.adj && !this.rawBase) this.rawBase = this.base; const nb = this.mapRows(rows); if (this.st.adj && this.rawBase) { const rw = {}; for (const r of this.rawBase) rw[r.d] = r.c; this.adjR = {}; for (const r of nb) if (rw[r.d]) this.adjR[r.d] = r.c / rw[r.d]; } this.base = nb; this.recalc(); this.setRange(this.st.range && this.st.range[0] != 'S' ? this.st.range : '1R'); } catch (e) {} }
  build() {
    const chip = (grp, k, l, on) => `<span class="tab${on ? ' on' : ''}" data-g="${grp}" data-k="${k}">${l}</span>`, S = this.st;
    this.host.innerHTML = `<div class="pc-bar">
      <div class="tabs">${[['line', 'Linia'], ['area', 'Obszar'], ['candle', 'Świece'], ['ohlc', 'OHLC'], ['ha', 'Heikin-Ashi'], ['pf', 'P&F']].map(([k, l]) => chip('type', k, l, S.type == k)).join('')}<span class="pc-sep"></span>${this.opts.intra ? [['1', '1 min'], ['5', '5 min'], ['15', '15 min'], ['30', '30 min'], ['60', '1 godz.']].map(([k, l]) => chip('tf', k, l, S.tf == k)).join('') + '<span class="pc-sep"></span>' : ''}${[['D', 'Dzień'], ['W', 'Tydzień'], ['M', 'Miesiąc']].map(([k, l]) => chip('tf', k, l, S.tf == k)).join('')}</div>
      <div class="tabs">${['1M', '3M', '6M', 'YTD', '1R', '3L', '5L', 'Max'].map(k => chip('range', k, k, S.range == k)).join('')}${[['S1', '1 sesja'], ['S2', '2 sesje'], ['S5', '5 sesji']].map(([k, l]) => chip('range', k, l, false)).join('')}<span class="pc-sep"></span>${chip('log', 'log', 'Skala log.', S.log)}${this.opts.adjLoad ? chip('adj', 'adj', 'Korekta o operacje', S.adj) : ''}${this.opts.events ? chip('ind', 'ev', 'Zdarzenia', S.ind.ev) : ''}<span class="pc-sep"></span>${chip('draw', 'trend', 'Linia trendu', false)}${chip('draw', 'h', 'Linia pozioma', false)}${chip('draw', 'clr', 'Usuń linie', false)}</div>
      <div class="tabs">${[['sma20', 'SMA 20'], ['sma50', 'SMA 50'], ['sma200', 'SMA 200'], ['ema20', 'EMA 20'], ['bb', 'Bollinger']].map(([k, l]) => chip('ind', k, l, S.ind[k])).join('')}<span class="pc-sep"></span>${[['t', 'Obrót'], ...(this.hasVol ? [['v', 'Wolumen']] : []), ['rsi', 'RSI'], ['macd', 'MACD'], ['sts', 'STS'], ['wr', 'Williams %R'], ['roc', 'ROC']].map(([k, l]) => chip('sub', k, l, S.sub[k])).join('')}</div></div>
      <div class="pc-meas"><span class="tab" data-m="sel">Zaznacz okres myszką</span> <span class="mut">lub shift + przeciągnięcie · okres od</span> <input type="date" class="inp pc-from"> <span class="mut">do</span> <input type="date" class="inp pc-to"> <button class="btn pc-go">Pokaż okres</button> <span class="tab" data-m="clr">Wyczyść</span></div>
      <canvas class="pc-cv"></canvas><div class="pc-stats"></div>`;
    this.cv = this.host.querySelector('canvas'); this.hi = null;
    this.host.querySelector('.pc-bar').onclick = async e => { const t = e.target.closest('.tab'); if (!t) return; const g = t.dataset.g, k = t.dataset.k, S = this.st;
      if (g == 'type') S.type = k; else if (g == 'tf') { await this.setTf(k); } else if (g == 'range') this.setRange(k); else if (g == 'draw') { if (k == 'clr') { this.lines = []; this.tmp = null; this.saveLines(); this.dm = null; } else { this.dm = this.dm == k ? null : k; this.tmp = null; } this.cv.style.cursor = this.dm ? 'crosshair' : ''; } else if (g == 'log') S.log = !S.log; else if (g == 'adj') { S.adj = !S.adj; await this.reloadAdj(); } else if (g == 'ind') S.ind[k] = !S.ind[k]; else if (g == 'sub') S.sub[k] = !S.sub[k];
      this.host.querySelectorAll('.tab').forEach(x => { const gg = x.dataset.g, kk = x.dataset.k; x.classList.toggle('on', gg == 'type' ? S.type == kk : gg == 'tf' ? S.tf == kk : gg == 'range' ? S.range == kk : gg == 'log' ? S.log : gg == 'draw' ? this.dm == kk : gg == 'adj' ? !!S.adj : gg == 'ind' ? S.ind[kk] : S.sub[kk]); }); this.draw(); };
    const mh = this.host.querySelector('.pc-meas'); this.meas = false;
    mh.onclick = e => { const t = e.target.closest('.tab'); if (t && t.dataset.m == 'sel') { this.meas = !this.meas; t.classList.toggle('on', this.meas); this.cv.style.cursor = this.meas ? 'crosshair' : ''; } if (t && t.dataset.m == 'clr') { this.sel = null; this.ms = null; this.host.querySelector('.pc-from').value = ''; this.host.querySelector('.pc-to').value = ''; this.draw(); } };
    mh.querySelector('.pc-go').onclick = () => { const a = mh.querySelector('.pc-from').value, b = mh.querySelector('.pc-to').value; if (a || b) this.selDates(a, b); };
    const cv = this.cv; let drag = null;
    cv.addEventListener('pointerdown', e => { if (this.dm && this.drawClick(e)) return; if (this.meas || e.shiftKey) { const r0 = cv.getBoundingClientRect(), i = this.idxAt(e.clientX - r0.left); if (i != null) { this.ms = {a: i, b: i}; cv.setPointerCapture(e.pointerId); } return; } drag = {x: e.clientX, f: this.v0, t: this.v1}; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener('pointerup', () => { drag = null; if (this.ms) { const m = this.ms; this.ms = null; this.sel = {a: Math.min(m.a, m.b), b: Math.max(m.a, m.b)}; this.syncDates(); this.draw(); } });
    cv.addEventListener('pointermove', e => { const r = cv.getBoundingClientRect(); this.mx = e.clientX - r.left; this.my = e.clientY - r.top;
      if (this.ms) { const i = this.idxAt(this.mx); if (i != null) this.ms.b = i; this.hi = i; this.draw(); return; }
      if (drag) { const per = (this.v1 - this.v0 + 1) / (this.W - this.L - this.R), d = Math.round((drag.x - e.clientX) * per), n = this.bars.length; let a = drag.f + d, b = drag.t + d; if (a < 0) { b -= a; a = 0; } if (b > n - 1) { a -= b - (n - 1); b = n - 1; } this.v0 = Math.max(0, a); this.v1 = Math.min(n - 1, b); this.st.range = null; this.host.querySelectorAll('[data-g=range]').forEach(x => x.classList.remove('on')); }
      this.hi = this.idxAt(this.mx); this.draw(); });
    cv.addEventListener('pointerleave', () => { this.hi = null; this.draw(); });
    cv.addEventListener('wheel', e => { e.preventDefault(); const n = this.bars.length, w = this.v1 - this.v0 + 1, c = this.idxAt(e.clientX - cv.getBoundingClientRect().left) ?? this.v1, k = e.deltaY > 0 ? 1.18 : 1 / 1.18, nw = Math.max(15, Math.min(n, Math.round(w * k))), fr = (c - this.v0) / w;
      this.v0 = Math.max(0, Math.round(c - fr * nw)); this.v1 = Math.min(n - 1, this.v0 + nw - 1); this.v0 = Math.max(0, this.v1 - nw + 1); this.st.range = null; this.host.querySelectorAll('[data-g=range]').forEach(x => x.classList.remove('on')); this.draw(); }, {passive: false});
  }
  isIntra() { return /^\d+$/.test(this.st.tf); }
  vis() { const ii = this.isIntra(); this.host.querySelectorAll('[data-g=range]').forEach(x => x.style.display = (x.dataset.k[0] == 'S') == ii ? '' : 'none'); }
  async setTf(k) {
    const S = this.st;
    if (/^\d+$/.test(k)) { if (!this.ib[k]) { let rows = []; try { rows = await this.opts.intra(+k, 5); } catch (e) {} this.ib[k] = rows.map(r => ({d: r.date, o: r.open, h: r.high, l: r.low, c: r.close, v: r.volume, t: r.turnover_k, n: r.trades})); } S.tf = k; this.recalc(); this.setRange('S1'); }
    else { S.tf = k; this.recalc(); this.setRange(!S.range || S.range[0] == 'S' ? '1R' : S.range); }
    this.vis();
  }
  agg(tf) {
    if (/^\d+$/.test(tf)) return (this.ib[tf] || []).map(b => ({...b}));
    if (tf == 'D') return this.base.map(b => ({...b}));
    const key = d => { if (tf == 'M') return d.slice(0, 7); const t = new Date(d + 'T00:00:00Z'), wd = (t.getUTCDay() + 6) % 7; t.setUTCDate(t.getUTCDate() - wd); return t.toISOString().slice(0, 10); }, out = [];
    for (const b of this.base) { const k = key(b.d), l = out[out.length - 1]; if (l && l.k == k) { l.h = Math.max(l.h, b.h); l.l = Math.min(l.l, b.l); l.c = b.c; l.d = b.d; l.t = (l.t ?? 0) + (b.t ?? 0); if (b.v != null) l.v = (l.v ?? 0) + b.v; if (b.n != null) l.n = (l.n ?? 0) + b.n; } else out.push({...b, k}); }
    return out;
  }
  recalc() {
    this.sel = null; this.ms = null;
    const b = this.bars = this.agg(this.st.tf), c = b.map(x => x.c);
    const sma = n => c.map((_, i) => i < n - 1 ? null : c.slice(i - n + 1, i + 1).reduce((a, v) => a + v, 0) / n);
    const ema = (arr, n) => { const k = 2 / (n + 1); let p = null; return arr.map(v => v == null ? null : (p = p == null ? v : v * k + p * (1 - k))); };
    this.I = {sma20: sma(20), sma50: sma(50), sma200: sma(200), ema20: ema(c, 20)};
    const m = this.I.sma20, sd = c.map((_, i) => { if (i < 19) return null; const s = c.slice(i - 19, i + 1), mu = m[i]; return Math.sqrt(s.reduce((a, v) => a + (v - mu) ** 2, 0) / 20); });
    this.I.bbu = c.map((_, i) => sd[i] == null ? null : m[i] + 2 * sd[i]); this.I.bbl = c.map((_, i) => sd[i] == null ? null : m[i] - 2 * sd[i]);
    let ag = 0, al = 0; this.I.rsi = c.map((v, i) => { if (!i) return null; const d = v - c[i - 1], g = Math.max(d, 0), l = Math.max(-d, 0); if (i <= 14) { ag += g / 14; al += l / 14; return i == 14 ? (al == 0 ? 100 : 100 - 100 / (1 + ag / al)) : null; } ag = (ag * 13 + g) / 14; al = (al * 13 + l) / 14; return al == 0 ? 100 : 100 - 100 / (1 + ag / al); });
    const e12 = ema(c, 12), e26 = ema(c, 26), ml = c.map((_, i) => i < 25 ? null : e12[i] - e26[i]), sg = ema(ml, 9); this.I.macd = ml; this.I.sig = sg; this.I.hist = ml.map((v, i) => v == null || sg[i] == null ? null : v - sg[i]);
    const hh = b.map(x => x.h), ll = b.map(x => x.l), n = c.length, mx = (a, i, w) => Math.max(...a.slice(Math.max(0, i - w + 1), i + 1)), mn = (a, i, w) => Math.min(...a.slice(Math.max(0, i - w + 1), i + 1));
    const kk = c.map((v, i) => i < 13 ? null : (mx(hh, i, 14) - mn(ll, i, 14) > 0 ? 100 * (v - mn(ll, i, 14)) / (mx(hh, i, 14) - mn(ll, i, 14)) : null)), sm3 = a => a.map((_, i) => i < 2 || a[i] == null || a[i - 1] == null || a[i - 2] == null ? null : (a[i] + a[i - 1] + a[i - 2]) / 3);
    this.I.stk = sm3(kk); this.I.std = sm3(this.I.stk); this.I.wr = c.map((v, i) => i < 9 ? null : (mx(hh, i, 10) - mn(ll, i, 10) > 0 ? -100 * (mx(hh, i, 10) - v) / (mx(hh, i, 10) - mn(ll, i, 10)) : null)); this.I.roc = c.map((v, i) => i < 12 ? null : (v / c[i - 12] - 1) * 100);
    this.evAt = null; if (this.opts.events && this.evs && !/^\d+$/.test(this.st.tf)) { this.evAt = {}; for (const e of this.evs) { const i = b.findIndex(x => x.d.slice(0, 10) >= e.date); if (i >= 0 && (i > 0 || b[0].d.slice(0, 10) <= e.date)) (this.evAt[i] = this.evAt[i] || []).push(e); } }
    let po = null, pc = null; this.ha = b.map(x => { const c2 = (x.o + x.h + x.l + x.c) / 4, o2 = po == null ? (x.o + x.c) / 2 : (po + pc) / 2; po = o2; pc = c2; return {o: o2, c: c2, h: Math.max(x.h, o2, c2), l: Math.min(x.l, o2, c2)}; });
  }
  setRange(k) {
    this.sel = null; this.ms = null;
    const b = this.bars, n = b.length; if (!n) { this.st.range = k; this.v0 = 0; this.v1 = -1; this.draw(); return; } this.st.range = k; let from;
    if (k[0] == 'S') { const days = [...new Set(b.map(x => x.d.slice(0, 10)))], fd = days[Math.max(0, days.length - +k.slice(1))]; this.v0 = Math.max(0, b.findIndex(x => x.d.slice(0, 10) >= fd)); this.v1 = n - 1; if (this.v1 - this.v0 < 14) this.v0 = Math.max(0, this.v1 - 14); this.draw(); return; }
    if (k == 'Max') from = b[0].d; else { const t = new Date(b[n - 1].d + 'T00:00:00Z'); if (k == 'YTD') t.setUTCMonth(0, 1); else { const m = {'1M': 1, '3M': 3, '6M': 6, '1R': 12, '3L': 36, '5L': 60}[k]; t.setUTCMonth(t.getUTCMonth() - m); } from = t.toISOString().slice(0, 10); }
    this.v0 = Math.max(0, b.findIndex(x => x.d >= from)); if (this.v0 < 0) this.v0 = 0; this.v1 = n - 1; if (this.v1 - this.v0 < 14) this.v0 = Math.max(0, this.v1 - 14); this.draw();
  }
  idxAt(px) { if (!this.W) return null; const n = this.v1 - this.v0 + 1, i = this.v0 + Math.floor((px - this.L) / ((this.W - this.L - this.R) / n)); return i < this.v0 || i > this.v1 ? null : i; }
  draw() {
    if (this.st.type == 'pf') return this.drawPF();
    const cv = this.cv, dpr = devicePixelRatio || 1, W = this.W = cv.clientWidth || this.host.clientWidth, S = this.st, subs = ['t', 'v', 'rsi', 'macd', 'sts', 'wr', 'roc'].filter(k => S.sub[k] && (k != 'v' || (this.bars && this.bars.some(b => b.v != null))));
    const PH = 330, SH = 96, H = PH + subs.length * SH + 28; cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + 'px'; const x = cv.getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, W, H);
    this.L = 8; this.R = 62; const L = this.L, R = this.R, T = 8, bars = this.bars; if (!bars || !bars.length) { x.fillStyle = '#7f93bd'; x.font = '13px system-ui'; x.fillText(this.isIntra() ? 'Brak danych śróddziennych. Zbieranie działa w sesji (pn–pt 9:00–17:05), historia rośnie od dnia uruchomienia.' : 'brak danych notowań', 20, 30); return; }
    const i0 = this.v0, i1 = this.v1, n = i1 - i0 + 1, slot = (W - L - R) / n, X = i => L + (i - i0 + .5) * slot, UP = '#2ee6a8', DN = '#ff5d6c', GR = '#1f2b4a', TX = '#7f93bd';
    const vis = bars.slice(i0, i1 + 1), useHA = S.type == 'ha', ser = useHA ? this.ha : bars, line = S.type == 'line' || S.type == 'area';
    let lo = Math.min(...vis.map((_, k) => line ? bars[i0 + k].c : ser[i0 + k].l)), hi = Math.max(...vis.map((_, k) => line ? bars[i0 + k].c : ser[i0 + k].h));
    for (const k of ['sma20', 'sma50', 'sma200', 'ema20']) if (S.ind[k]) for (let i = i0; i <= i1; i++) { const v = this.I[k][i]; if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
    if (S.ind.bb) for (let i = i0; i <= i1; i++) { if (this.I.bbu[i] != null) { hi = Math.max(hi, this.I.bbu[i]); lo = Math.min(lo, this.I.bbl[i]); } }
    const pd = (hi - lo) * .06 || 1; lo -= pd; hi += pd; if (S.log) lo = Math.max(lo, 1e-6); const tf = v => S.log ? Math.log(v) : v, a = tf(lo), bb = tf(hi), Y = v => T + (PH - T - 18) * (1 - (tf(v) - a) / (bb - a || 1));
    this.PHh = PH; this.inv = yy => S.log ? Math.exp(a + (bb - a) * (1 - (yy - T) / (PH - T - 18))) : lo + (hi - lo) * (1 - (yy - T) / (PH - T - 18));
    x.font = '11px system-ui'; x.lineWidth = 1; x.strokeStyle = GR; x.fillStyle = TX;
    for (let k = 0; k <= 5; k++) { const v = S.log ? Math.exp(a + (bb - a) * k / 5) : lo + (hi - lo) * k / 5, yy = Y(v); x.beginPath(); x.moveTo(L, yy); x.lineTo(W - R, yy); x.stroke(); x.fillText(f(v, v >= 100 ? 1 : 2), W - R + 6, yy + 4); }
    const intra = this.isIntra(), oneDay = intra && bars[i0].d.slice(0, 10) == bars[i1].d.slice(0, 10), fmtD = d => intra ? (oneDay ? d.slice(11) : d.slice(5, 16)) : S.tf == 'M' ? d.slice(0, 7) : d.slice(2), step = Math.max(1, Math.ceil(n / Math.max(3, Math.floor((W - L - R) / 80)))); const xl = (yb) => { for (let i = i0; i <= i1; i += step) { x.strokeStyle = GR; x.beginPath(); x.moveTo(X(i), T); x.lineTo(X(i), yb); x.stroke(); } };
    xl(PH - 18); x.fillStyle = TX; for (let i = i0; i <= i1; i += step) x.fillText(fmtD(bars[i].d), Math.max(L, X(i) - 22), PH - 4);
    // zakres gornego wykresu (przycinanie)
    x.save(); x.beginPath(); x.rect(L, T, W - L - R, PH - T - 18); x.clip();
    if (S.ind.bb) { x.fillStyle = 'rgba(155,140,255,.08)'; x.beginPath(); for (let i = i0; i <= i1; i++) if (this.I.bbu[i] != null) x.lineTo(X(i), Y(this.I.bbu[i])); for (let i = i1; i >= i0; i--) if (this.I.bbl[i] != null) x.lineTo(X(i), Y(this.I.bbl[i])); x.fill(); this.ln(x, this.I.bbu, i0, i1, X, Y, 'rgba(155,140,255,.7)'); this.ln(x, this.I.bbl, i0, i1, X, Y, 'rgba(155,140,255,.7)'); }
    if (line) { const col = bars[i1].c >= bars[i0].c ? UP : DN; x.beginPath(); for (let i = i0; i <= i1; i++) i == i0 ? x.moveTo(X(i), Y(bars[i].c)) : x.lineTo(X(i), Y(bars[i].c)); x.strokeStyle = col; x.lineWidth = 2; x.stroke();
      if (S.type == 'area') { const g = x.createLinearGradient(0, T, 0, PH); g.addColorStop(0, col + '55'); g.addColorStop(1, col + '00'); x.lineTo(X(i1), PH - 18); x.lineTo(X(i0), PH - 18); x.fillStyle = g; x.fill(); } }
    else for (let i = i0; i <= i1; i++) { const s = ser[i], up = bars[i].c >= (useHA ? s.o : bars[i].o), col = up ? UP : DN, cx = X(i), bw = Math.max(1, slot * .66); x.strokeStyle = col; x.fillStyle = col; x.lineWidth = 1;
      x.beginPath(); x.moveTo(cx, Y(s.h)); x.lineTo(cx, Y(s.l)); x.stroke();
      if (S.type == 'ohlc') { x.beginPath(); x.moveTo(cx - bw / 2, Y(s.o)); x.lineTo(cx, Y(s.o)); x.moveTo(cx, Y(useHA ? s.c : bars[i].c)); x.lineTo(cx + bw / 2, Y(useHA ? s.c : bars[i].c)); x.stroke(); }
      else { const yo = Y(useHA ? s.o : bars[i].o), yc = Y(useHA ? s.c : bars[i].c); x.fillRect(cx - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yo - yc))); } }
    x.lineWidth = 1.4; const IC = {sma20: '#ffb84d', sma50: '#3fb7ff', sma200: '#ff7ad9', ema20: '#c8ff5a'}; for (const k in IC) if (S.ind[k]) this.ln(x, this.I[k], i0, i1, X, Y, IC[k]);
    if (!this.lines) this.loadLines(); x.lineWidth = 1.5; x.setLineDash([]);
    for (const ln of this.lines) { if (ln.t == 'h') { x.strokeStyle = '#ffb84d'; x.beginPath(); x.moveTo(L, Y(ln.p)); x.lineTo(W - R, Y(ln.p)); x.stroke(); x.fillStyle = '#ffb84d'; x.fillText(f(ln.p), L + 4, Y(ln.p) - 3); continue; }
      if ((ln.d1.length > 10) != this.isIntra()) continue; const kd = q => this.isIntra() ? q.d : q.d.slice(0, 10), ia = bars.findIndex(q => kd(q) >= ln.d1), ib = bars.findIndex(q => kd(q) >= ln.d2); if (ia < 0 || ib < 0 || ia == ib) continue; const q1 = ln.p1 * this.rt(ln.d1), q2 = ln.p2 * this.rt(ln.d2), sl = (tf(q2) - tf(q1)) / (ib - ia), pv = i => { const v = tf(q1) + sl * (i - ia); return T + (PH - T - 18) * (1 - (v - a) / (bb - a || 1)); };
      x.strokeStyle = '#3fb7ff'; x.beginPath(); x.moveTo(X(i0), pv(i0)); x.lineTo(X(i1), pv(i1)); x.stroke(); x.fillStyle = '#3fb7ff'; for (const ii of [ia, ib]) if (ii >= i0 && ii <= i1) x.fillRect(X(ii) - 3, pv(ii) - 3, 6, 6); }
    if (this.tmp && (this.tmp.d1.length > 10) == this.isIntra()) { const ia = bars.findIndex(q => (this.isIntra() ? q.d : q.d.slice(0, 10)) >= this.tmp.d1); if (ia >= i0 && ia <= i1) { x.fillStyle = '#3fb7ff'; x.fillRect(X(ia) - 3, Y(this.tmp.p1 * this.rt(this.tmp.d1)) - 3, 6, 6); } }
    x.restore();
    if (S.ind.ev && this.evAt) { const EC = {D: '#ffb84d', S: '#c07dff', R: '#3fb7ff', IK: UP, IS: DN, I: '#9aa8c7'}; x.font = 'bold 9px system-ui'; for (let i = i0; i <= i1; i++) { const es = this.evAt[i]; if (!es) continue; const ks = [...new Set(es.map(e => e.k))]; ks.forEach((kx, q) => { const cx = X(i), cy = PH - 18 - 9 - q * 13; x.fillStyle = EC[kx] || '#9aa8c7'; x.fillRect(cx - 5, cy - 5, 11, 11); x.fillStyle = '#04141c'; x.textAlign = 'center'; x.fillText(kx == 'IK' ? '+' : kx == 'IS' ? '-' : kx, cx + .5, cy + 3); x.textAlign = 'left'; }); } x.font = '11px system-ui'; }
    const last = bars[i1].c, ly = Y(last); x.setLineDash([3, 3]); x.strokeStyle = last >= bars[i0].c ? UP : DN; x.beginPath(); x.moveTo(L, ly); x.lineTo(W - R, ly); x.stroke(); x.setLineDash([]); x.fillStyle = last >= bars[i0].c ? UP : DN; x.fillRect(W - R, ly - 8, R - 2, 16); x.fillStyle = '#04141c'; x.font = 'bold 11px system-ui'; x.fillText(f(last), W - R + 4, ly + 4);
    // podwykresy
    let y0 = PH; this.panels = [];
    for (const k of subs) { const top = y0 + 6, h = SH - 12; x.strokeStyle = GR; x.strokeRect(L, top, W - L - R, h); x.fillStyle = TX; x.font = '11px system-ui';
      const lab = {t: 'Obrót (tys. zł)', v: 'Wolumen (szt.)', rsi: 'RSI 14', macd: 'MACD 12,26,9', sts: 'STS 14,3 (%K, %D)', wr: 'Williams %R 10', roc: 'ROC 12 (%)'}[k]; x.fillText(lab, L + 6, top + 12);
      if (k == 't' || k == 'v') { const key = k, vals = bars.map(b => b[key] ?? 0), mx = Math.max(1, ...vals.slice(i0, i1 + 1)), bw = Math.max(1, slot * .7); for (let i = i0; i <= i1; i++) { x.fillStyle = bars[i].c >= bars[i].o ? 'rgba(46,230,168,.6)' : 'rgba(255,93,108,.6)'; const bh = (h - 18) * vals[i] / mx; x.fillRect(X(i) - bw / 2, top + h - bh, bw, bh); } x.fillStyle = TX; x.fillText(f(mx, 0), W - R + 6, top + 12); }
      if (k == 'rsi') { const Yr = v => top + h * (1 - v / 100); for (const lv of [30, 70]) { x.setLineDash([3, 3]); x.strokeStyle = GR; x.beginPath(); x.moveTo(L, Yr(lv)); x.lineTo(W - R, Yr(lv)); x.stroke(); x.setLineDash([]); x.fillStyle = TX; x.fillText(lv, W - R + 6, Yr(lv) + 4); } this.ln(x, this.I.rsi, i0, i1, X, Yr, '#9b8cff'); }
      if (k == 'macd') { const vs = [...this.I.macd, ...this.I.sig].slice(0).filter(v => v != null), vis2 = []; for (let i = i0; i <= i1; i++) for (const a2 of [this.I.macd[i], this.I.sig[i], this.I.hist[i]]) if (a2 != null) vis2.push(a2); const m2 = Math.max(1e-9, ...vis2.map(Math.abs)), Ym = v => top + h / 2 - (h / 2 - 8) * v / m2, bw = Math.max(1, slot * .6); x.strokeStyle = GR; x.beginPath(); x.moveTo(L, Ym(0)); x.lineTo(W - R, Ym(0)); x.stroke(); for (let i = i0; i <= i1; i++) { const v = this.I.hist[i]; if (v == null) continue; x.fillStyle = v >= 0 ? 'rgba(46,230,168,.55)' : 'rgba(255,93,108,.55)'; x.fillRect(X(i) - bw / 2, Math.min(Ym(0), Ym(v)), bw, Math.abs(Ym(v) - Ym(0))); } this.ln(x, this.I.macd, i0, i1, X, Ym, '#3fb7ff'); this.ln(x, this.I.sig, i0, i1, X, Ym, '#ffb84d'); }
      if (k == 'sts' || k == 'wr') { const lo2 = k == 'wr' ? -100 : 0, hi2 = k == 'wr' ? 0 : 100, Yr = v => top + h * (1 - (v - lo2) / (hi2 - lo2)), lv = k == 'wr' ? [-80, -20] : [20, 80]; for (const l2 of lv) { x.setLineDash([3, 3]); x.strokeStyle = GR; x.beginPath(); x.moveTo(L, Yr(l2)); x.lineTo(W - R, Yr(l2)); x.stroke(); x.setLineDash([]); x.fillStyle = TX; x.fillText(l2, W - R + 6, Yr(l2) + 4); }
        if (k == 'wr') this.ln(x, this.I.wr, i0, i1, X, Yr, '#9b8cff'); else { this.ln(x, this.I.stk, i0, i1, X, Yr, '#3fb7ff'); this.ln(x, this.I.std, i0, i1, X, Yr, '#ffb84d'); } }
      if (k == 'roc') { const vv = []; for (let i = i0; i <= i1; i++) if (this.I.roc[i] != null) vv.push(Math.abs(this.I.roc[i])); const m3 = Math.max(1e-9, ...vv), Yr = v => top + h / 2 - (h / 2 - 8) * v / m3; x.strokeStyle = GR; x.beginPath(); x.moveTo(L, Yr(0)); x.lineTo(W - R, Yr(0)); x.stroke(); this.ln(x, this.I.roc, i0, i1, X, Yr, '#9b8cff'); }
      this.panels.push([k, top, h]); y0 += SH; }
    // zaznaczony okres
    const sl = this.ms ? {a: Math.min(this.ms.a, this.ms.b), b: Math.max(this.ms.a, this.ms.b)} : this.sel;
    if (sl) { const xa = X(Math.max(sl.a, i0)) - slot / 2, xb = X(Math.min(sl.b, i1)) + slot / 2; x.fillStyle = 'rgba(63,183,255,.13)'; x.fillRect(xa, T, xb - xa, PH - 18 - T); x.strokeStyle = 'rgba(63,183,255,.8)'; x.setLineDash([4, 3]); x.beginPath(); x.moveTo(xa, T); x.lineTo(xa, PH - 18); x.moveTo(xb, T); x.lineTo(xb, PH - 18); x.stroke(); x.setLineDash([]); }
    this.stats(sl ? sl.a : i0, sl ? sl.b : i1, !!sl);
    // celownik i opis
    const hi2 = this.hi; if (hi2 != null && hi2 >= i0 && hi2 <= i1) { const b = bars[hi2], cx = X(hi2); x.strokeStyle = 'rgba(219,230,255,.5)'; x.setLineDash([4, 3]); x.beginPath(); x.moveTo(cx, T); x.lineTo(cx, H - 22); x.stroke();
      if (this.my > T && this.my < PH - 18) { x.beginPath(); x.moveTo(L, this.my); x.lineTo(W - R, this.my); x.stroke(); x.setLineDash([]); const pv = S.log ? Math.exp(a + (bb - a) * (1 - (this.my - T) / (PH - T - 18))) : lo + (hi - lo) * (1 - (this.my - T) / (PH - T - 18)); x.fillStyle = '#2a3a63'; x.fillRect(W - R, this.my - 8, R - 2, 16); x.fillStyle = '#fff'; x.font = '11px system-ui'; x.fillText(f(pv), W - R + 4, this.my + 4); } x.setLineDash([]);
      const prev = hi2 > 0 ? bars[hi2 - 1].c : b.o, ch = (b.c / prev - 1) * 100, col = ch >= 0 ? UP : DN; x.font = '12px system-ui'; const parts = [[b.d, '#fff'], ['O ' + f(b.o), TX], ['H ' + f(b.h), TX], ['L ' + f(b.l), TX], ['Z ' + f(b.c), col], [(ch > 0 ? '+' : '') + f(ch) + '%', col], b.t != null ? ['obrót ' + f(b.t, 0) + ' tys.', TX] : null, b.v != null ? ['wol. ' + b.v.toLocaleString('pl-PL'), TX] : null, b.n != null ? ['transakcji ' + b.n.toLocaleString('pl-PL'), TX] : null].filter(Boolean);
      if (this.evAt && S.ind.ev) (this.evAt[hi2] || []).slice(0, 2).forEach(e => parts.push([({D: 'dywidenda', S: 'split', R: 'raport', IK: 'insider kupno', IS: 'insider sprzedaż', I: 'insider'})[e.k] + ': ' + (e.txt || '').slice(0, 60), '#ffb84d']));
      let px = L + 8; const tw = parts.reduce((s, p) => s + x.measureText(p[0]).width + 12, 0); x.fillStyle = 'rgba(11,16,32,.85)'; x.fillRect(L + 2, T + 2, Math.min(tw + 10, W - L - R - 4), 20); parts.forEach(p => { x.fillStyle = p[1]; x.fillText(p[0], px, T + 16); px += x.measureText(p[0]).width + 12; });
      x.font = '11px system-ui'; const dw = x.measureText(b.d).width + 12; x.fillStyle = '#2a3a63'; x.fillRect(Math.min(cx - dw / 2, W - R - dw), H - 20, dw, 16); x.fillStyle = '#fff'; x.fillText(b.d, Math.min(cx - dw / 2, W - R - dw) + 6, H - 8); }
    else { const b = bars[i1]; x.font = '12px system-ui'; x.fillStyle = TX; x.fillText(`${b.d}   O ${f(b.o)}  H ${f(b.h)}  L ${f(b.l)}  Z ${f(b.c)}`, L + 8, T + 14); }
  }
  selDates(a, b) {
    const bars = this.bars; if (!bars || !bars.length) return; const dd = x => x.d.slice(0, 10);
    let i = a ? bars.findIndex(x => dd(x) >= a) : 0; if (i < 0) i = bars.length - 1; let j = -1; for (let k = bars.length - 1; k >= 0; k--) if (!b || dd(bars[k]) <= b) { j = k; break; } if (j < 0) j = 0; if (j < i) [i, j] = [j, i];
    this.sel = {a: i, b: j}; const pad = Math.max(2, Math.round((j - i) * .04)); this.v0 = Math.max(0, i - pad); this.v1 = Math.min(bars.length - 1, j + pad); if (this.v1 - this.v0 < 14) this.v0 = Math.max(0, this.v1 - 14);
    this.st.range = null; this.host.querySelectorAll('[data-g=range]').forEach(x => x.classList.remove('on')); this.syncDates(); this.draw();
  }
  syncDates() { if (!this.sel || this.isIntra()) return; const b = this.bars; this.host.querySelector('.pc-from').value = b[this.sel.a].d.slice(0, 10); this.host.querySelector('.pc-to').value = b[this.sel.b].d.slice(0, 10); }
  stats(a, b, isSel) {
    const el = this.host.querySelector('.pc-stats'), bars = this.bars; if (!el || !bars || !bars.length || a == null) return; const key = [a, b, isSel, bars.length, this.st.tf, bars[b].c].join('|'); if (key == this._sk) return; this._sk = key;
    const v = bars.slice(a, b + 1), n = v.length, c0 = v[0].c, c1 = v[n - 1].c, ch = c1 - c0, chp = (c1 / c0 - 1) * 100;
    let mn = v[0], mx = v[0], pk = v[0].c, dd = 0, ddD = '', up = 0, dn = 0, best = null, worst = null, tsum = 0, vsum = 0, hasV = false, sc = 0;
    const rets = []; v.forEach((x, i) => { if (x.l < mn.l) mn = x; if (x.h > mx.h) mx = x; if (x.c > pk) pk = x.c; const d = x.c / pk - 1; if (d < dd) { dd = d; ddD = x.d; } tsum += x.t ?? 0; if (x.v != null) { vsum += x.v; hasV = true; } sc += x.c;
      if (i) { const r = (x.c / v[i - 1].c - 1) * 100; rets.push(r); if (r > 0) up++; else if (r < 0) dn++; if (!best || r > best.r) best = {r, d: x.d}; if (!worst || r < worst.r) worst = {r, d: x.d}; } });
    const m = rets.reduce((s, r) => s + r, 0) / (rets.length || 1), sd = Math.sqrt(rets.reduce((s, r) => s + (r - m) ** 2, 0) / Math.max(1, rets.length - 1)), per = {D: 252, W: 52, M: 12}[this.st.tf], vol = per ? sd * Math.sqrt(per) : null;
    const dt = d => d.slice(0, this.isIntra() ? 16 : 10), cell = (l, val, cls = '') => `<div class="ps"><small>${l}</small><b class="${cls}">${val}</b></div>`, sg = x => (x > 0 ? '+' : '') + f(x), cl = x => x >= 0 ? 'up' : 'dn';
    el.innerHTML = `<div class="ps-h">${isSel ? 'Zaznaczony okres' : 'Widoczny okres'}: <b>${dt(v[0].d)}</b> – <b>${dt(v[n - 1].d)}</b> <span class="mut">(${n} ${this.isIntra() ? 'świec' : {D: 'sesji', W: 'tygodni', M: 'miesięcy'}[this.st.tf]})${isSel ? '' : ' · zaznacz okres myszką, żeby zmierzyć dowolny przedział'}</span></div><div class="ps-g">`
      + cell('Zmiana', `${sg(ch)} (${sg(chp)}%)`, cl(ch)) + cell('Kurs początek → koniec', `${f(c0)} → ${f(c1)}`) + cell('Minimum (low)', `${f(mn.l)} <small>${dt(mn.d)}</small>`, 'dn') + cell('Maksimum (high)', `${f(mx.h)} <small>${dt(mx.d)}</small>`, 'up')
      + cell('Rozstęp max/min', `${f((mx.h / mn.l - 1) * 100)}%`) + cell('Koniec okresu vs maksimum', `${f((c1 / mx.h - 1) * 100)}%`, cl(c1 / mx.h - 1)) + cell('Maks. obsunięcie w okresie', `${f(dd * 100)}%${ddD ? ' <small>' + dt(ddD) + '</small>' : ''}`, 'dn')
      + cell('Średni kurs', f(sc / n)) + cell('Dni wzrostu / spadku', `${up} / ${dn}`) + cell('Najlepszy dzień', best ? `${sg(best.r)}% <small>${dt(best.d)}</small>` : 'n/d', 'up') + cell('Najgorszy dzień', worst ? `${sg(worst.r)}% <small>${dt(worst.d)}</small>` : 'n/d', 'dn')
      + cell('Zmienność roczna', vol == null ? 'n/d' : f(vol, 1) + '%') + cell('Obrót w okresie', `${f(tsum / 1000, 1)} mln zł`) + cell('Wolumen w okresie', hasV ? vsum.toLocaleString('pl-PL') + ' szt.' : 'n/d') + `</div>`;
  }
  ln(x, arr, i0, i1, X, Y, col) { x.beginPath(); let st = false; for (let i = i0; i <= i1; i++) { const v = arr[i]; if (v == null) { st = false; continue; } st ? x.lineTo(X(i), Y(v)) : x.moveTo(X(i), Y(v)); st = true; } x.strokeStyle = col; x.lineWidth = 1.4; x.stroke(); }
}

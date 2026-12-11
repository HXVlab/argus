"""Silnik backtestow i symulacji wariantow. Strategia = slownik (JSON), tak aby AI mogla je uklad'ac bez zmiany kodu.
spec = {name, universe:{min_turnover_k, avg_days, min_price}, signals:[{factor, lb, skip, w, dir}], filters:[{factor, lb, op, value}],
        top_n, rebalance_days, weighting:'equal'|'inv_vol', stop_loss_pct, max_weight, cost_bps, start, end, tax:true|false, benchmark:'WIG'}
Czynniki: mom (zwrot lb sesji, skip), vol (zmiennosc lb), sma (kurs/SMA lb), dd (kurs/max z lb), hi (blisko max z lb), rev (-zwrot lb), turn (sredni obrot lb), rsi (lb).
Sygnaly na zamknieciu sesji t, transakcje po kursie zamkniecia t+1 (bez zagladania w przyszlosc). Koszty: cost_bps za kazda strone (prowizja + polowa spreadu)."""
import numpy as np, copy, json, math
from panel import build

def rolling_mean(a, n):
    c = np.nancumsum(np.nan_to_num(a), axis=0); cnt = np.cumsum(~np.isnan(a), axis=0); out = np.full_like(a, np.nan)
    s = c[n:] - c[:-n]; k = cnt[n:] - cnt[:-n]; out[n:] = np.where(k >= max(2, n // 2), s / np.maximum(k, 1), np.nan); return out

def factor(P, name, lb, skip=0):
    ck = (name, lb, skip); cache = P.setdefault('_cache', {})
    if ck not in cache: cache[ck] = _factor(P, name, lb, skip)
    return cache[ck]

def _factor(P, name, lb, skip=0):
    L = P['tr']; T = L.shape[0]
    def sh(a, k):
        o = np.full_like(a, np.nan)
        if k < T: o[k:] = a[:T - k] if k > 0 else a
        return o
    if name == 'mom': return sh(L, skip) / sh(L, lb) - 1
    if name == 'rev': return -(L / sh(L, lb) - 1)
    ret = L / sh(L, 1) - 1
    if name == 'vol': 
        m = rolling_mean(ret, lb); m2 = rolling_mean(ret ** 2, lb); return np.sqrt(np.maximum(m2 - m ** 2, 0))
    if name == 'sma': return L / rolling_mean(L, lb)
    if name in ('dd', 'hi'):
        out = np.full_like(L, np.nan)
        for t in range(lb, T): out[t] = L[t] / np.nanmax(L[t - lb:t + 1], axis=0)
        return out
    if name == 'turn': return rolling_mean(P['turn'], lb)
    if name == 'rsi':
        up = rolling_mean(np.maximum(ret, 0), lb); dn = rolling_mean(np.maximum(-ret, 0), lb); return 100 - 100 / (1 + up / np.where(dn == 0, np.nan, dn))
    if name == 'rsi_w':   # RSI Wildera (zgodny ze strona spolki)
        d = L - sh(L, 1); g = np.where(d > 0, d, 0.0); l = np.where(d < 0, -d, 0.0); g[np.isnan(d)] = np.nan; l[np.isnan(d)] = np.nan
        out = np.full_like(L, np.nan)
        if T <= lb + 1: return out
        with np.errstate(all='ignore'):
            ag = np.nanmean(g[1:lb + 1], axis=0); al = np.nanmean(l[1:lb + 1], axis=0)
            for t in range(lb + 1, T):
                gt, lt = np.nan_to_num(g[t]), np.nan_to_num(l[t]); ag = (ag * (lb - 1) + gt) / lb; al = (al * (lb - 1) + lt) / lb
                out[t] = np.where(al == 0, 100.0, 100 - 100 / (1 + ag / np.where(al == 0, np.nan, al))); out[t][np.isnan(L[t])] = np.nan
        return out
    raise ValueError(name)

def zscore(x, elig):
    x = np.where(elig, x, np.nan); m = np.nanmean(x, axis=1, keepdims=True); s = np.nanstd(x, axis=1, keepdims=True); return (x - m) / np.where(s == 0, np.nan, s)

DEFAULT = dict(name='strategia', universe=dict(min_turnover_k=300, avg_days=60, min_price=1.0), signals=[dict(factor='mom', lb=126, skip=0, w=1, dir=1)], filters=[], top_n=15, rebalance_days=21, weighting='equal', stop_loss_pct=None, max_weight=0.25, cost_bps=40, start=None, end=None, tax=False, benchmark='WIG')

def run(spec, P=None):
    sp = copy.deepcopy(DEFAULT); sp.update({k: v for k, v in spec.items() if k != 'universe'}); sp['universe'] = {**DEFAULT['universe'], **spec.get('universe', {})}
    P = P or build(); dates = P['dates']; L = P['tr']; T, N = L.shape
    if T < 300: return {'error': 'za malo danych historycznych (%d sesji)' % T}
    u = sp['universe']; elig_turn = factor(P, 'turn', u['avg_days']) >= u['min_turnover_k']; elig = elig_turn & (P['close'] >= u['min_price']) & ~np.isnan(L)
    score = np.zeros((T, N)); anyf = False
    for s in sp['signals']:
        z = zscore(factor(P, s['factor'], s['lb'], s.get('skip', 0)), elig) * s.get('dir', 1) * s.get('w', 1); score = score + np.nan_to_num(z, nan=-9); anyf = True
    ok = elig.copy()
    for s in sp['signals']: ok &= ~np.isnan(factor(P, s['factor'], s['lb'], s.get('skip', 0)))
    for fl in sp['filters']:
        v = factor(P, fl['factor'], fl['lb'], fl.get('skip', 0)); op = fl.get('op', '>'); ok &= (v > fl['value']) if op == '>' else (v < fl['value'])
    score = np.where(ok, score, -np.inf)
    t0 = max(260, next((i for i, d in enumerate(dates) if sp['start'] and d >= sp['start']), 260)); t1 = next((i for i, d in enumerate(dates) if sp['end'] and d > sp['end']), T) - 1
    ret = np.where(np.isnan(L[1:] / L[:-1]), 1.0, L[1:] / L[:-1]); ret = np.vstack([np.ones((1, N)), ret])      # zwrot dzienny, brak danych = 0%
    w = np.zeros(N); cost = sp['cost_bps'] / 1e4; V = 1.0; vals = []; held_cost = np.zeros(N); realized = {}; carry = 0.0; hist_n = []; turn_sum = 0.0
    pend = None; entry = np.full(N, np.nan); rb_days = set(range(t0, t1, sp['rebalance_days']))
    taxes_paid = 0.0; year = dates[t0][:4]; year_gain = 0.0; basis = np.zeros(N)
    for t in range(t0, t1 + 1):
        # dzien t: kapital rosnie wg wag z poprzedniego dnia
        if t > t0:
            g = w * (ret[t] - 1); V *= 1 + g.sum(); w = w * ret[t] / (1 + g.sum()) if (1 + g.sum()) != 0 else w
            if sp['stop_loss_pct']:
                lv = L[t]; hit = (w > 0) & (lv / entry - 1 < -sp['stop_loss_pct'] / 100)
                if hit.any():
                    V *= 1 - cost * w[hit].sum()
                    if sp['tax']: year_gain += float(sum(w[i] * V * (1 - entry[i] / L[t, i]) for i in np.where(hit)[0]))
                    w[hit] = 0
        if pend is not None:   # wykonanie zlecen rebalansu z poprzedniej sesji po kursie t
            new = pend; pend = None; d = np.abs(new - w).sum(); V *= 1 - cost * d; turn_sum += d
            if sp['tax']:   # uproszczony podatek: zysk realizowany przy sprzedazy czesci pozycji
                for i in np.where(new < w - 1e-9)[0]:
                    sold = w[i] - new[i]
                    if entry[i] == entry[i]: year_gain += sold * V * (1 - entry[i] / L[t, i])
            for i in np.where((new > 1e-9) & (w < 1e-9))[0]: entry[i] = L[t, i]
            for i in np.where((new > w + 1e-9) & (w > 1e-9))[0]: entry[i] = (entry[i] * w[i] + L[t, i] * (new[i] - w[i])) / new[i]
            w = new
        if sp['tax'] and dates[t][:4] != year or (sp['tax'] and t == t1):
            net = year_gain - carry
            if net > 0: tx = 0.19 * net; V -= tx; taxes_paid += tx; carry = 0
            else: carry = -net
            year_gain = 0.0; year = dates[t][:4]
        if t in rb_days:
            sc = score[t]; fin = np.isfinite(sc); k = min(sp['top_n'], fin.sum())
            if k > 0:
                top = np.argsort(-np.where(fin, sc, -np.inf))[:k]; nw = np.zeros(N)
                if sp['weighting'] == 'inv_vol':
                    vv = factor(P, 'vol', 60)[t, top]; inv = 1 / np.where(vv > 0, vv, np.nanmedian(vv)); nw[top] = inv / inv.sum()
                else: nw[top] = 1 / k
                nw = np.minimum(nw, sp['max_weight']); pend = nw
            else: pend = np.zeros(N)
        vals.append(V); hist_n.append(int((w > 1e-9).sum()))
    vals = np.array(vals); dts = dates[t0:t1 + 1]
    bi = list(P['idx_names']).index(sp['benchmark']) if sp['benchmark'] in list(P['idx_names']) else None; bench = None
    if bi is not None:
        b = P['idx'][t0:t1 + 1, bi]
        if np.isfinite(b).sum() > len(b) * .8: bench = np.where(np.isnan(b), np.nan, b / b[np.isfinite(b)][0])
    return _py({'spec': sp, 'dates': [str(d) for d in dts], 'equity': vals.tolist(), 'bench': None if bench is None else [None if x != x else float(x) for x in bench], 'metrics': metrics(vals, bench, hist_n, turn_sum, len(vals), taxes_paid)})

def _py(o):
    if isinstance(o, dict): return {k: _py(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [_py(v) for v in o]
    if isinstance(o, np.generic): return o.item()
    if isinstance(o, float) and o != o: return None
    return o

def metrics(v, b, hn, turn_sum, n, taxes):
    if len(v) < 30: return {'sharpe': -9, 'cagr_pct': -100, 'za_malo_danych': True}
    r = v[1:] / v[:-1] - 1; yrs = n / 252; cagr = v[-1] ** (1 / yrs) - 1 if v[-1] > 0 else -1; vol = r.std() * math.sqrt(252); dd = (v / np.maximum.accumulate(v) - 1).min()
    m = {'zwrot_calkowity_pct': round((v[-1] - 1) * 100, 1), 'cagr_pct': round(cagr * 100, 2), 'zmiennosc_pct': round(vol * 100, 2), 'sharpe': round(r.mean() * 252 / (vol or 1), 2), 'max_obsuniecie_pct': round(dd * 100, 1), 'calmar': round(cagr / abs(dd), 2) if dd < 0 else None,
         'srednia_liczba_spolek': round(float(np.mean(hn)), 1), 'obrot_roczny_pct': round(turn_sum / yrs * 100, 0), 'lata': round(yrs, 1), 'podatek_zl_na_1': round(taxes, 3)}
    if b is not None:
        bb = np.where(np.isnan(b), np.nan, b); ok = np.isfinite(bb); bb = bb[ok]; vv = v[ok]
        if len(bb) > 50:
            br = bb[1:] / bb[:-1] - 1; sr = vv[1:] / vv[:-1] - 1; beta = np.cov(sr, br)[0, 1] / br.var() if br.var() > 0 else None; bc = (bb[-1]) ** (252 / len(bb)) - 1
            m.update({'cagr_wig_pct': round(bc * 100, 2), 'przewaga_nad_wig_pp': round((cagr - bc) * 100, 2), 'beta': None if beta is None else round(float(beta), 2), 'alfa_roczna_pct': None if beta is None else round(float((sr.mean() - beta * br.mean()) * 252 * 100), 2),
                      'dni_lepszych_niz_wig_pct': round(float((sr > br).mean() * 100), 1)})
    return m

def bootstrap(equity, horizon=252, paths=3000, block=21, seed=1):
    """Symulacja wariantow przyszlosci: blokowy bootstrap dziennych zwrotow strategii. Zwraca percentyle wyniku po horizon sesji."""
    v = np.array(equity); r = v[1:] / v[:-1] - 1; rng = np.random.default_rng(seed); n = len(r); out = np.empty(paths); curves = np.empty((paths, horizon // 21 + 1))
    for p in range(paths):
        acc = 1.0; got = 0; path = [1.0]
        while got < horizon:
            s = rng.integers(0, n - block); seg = r[s:s + block][:horizon - got]; 
            for x in seg:
                acc *= 1 + x; got += 1
                if got % 21 == 0: path.append(acc)
        out[p] = acc - 1; curves[p, :len(path)] = path[:curves.shape[1]]
    q = lambda a: [round(float(np.percentile(a, x)) * 100, 1) for x in (5, 25, 50, 75, 95)]
    return _py({'horyzont_sesji': horizon, 'percentyle_5_25_50_75_95_pct': q(out), 'szansa_straty_pct': round(float((out < 0).mean() * 100), 1), 'szansa_ponad_20pct': round(float((out > .2).mean() * 100), 1),
            'sciezki_percentyle': [[round(float(np.percentile(curves[:, i], x)), 3) for x in (5, 25, 50, 75, 95)] for i in range(curves.shape[1])]})

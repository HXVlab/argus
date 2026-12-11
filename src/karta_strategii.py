"""Karta strategii (krok 6 planu 9.12.2026): backtest po uczciwszych zasadach: panel uzupelniony o spolki wycofane, koszt zalezny od plynnosci uniwersum,
wynik rok po roku vs WIG, wynik bez najlepszego roku, percentyl wzgledem losowych portfeli. Zapis: dane/karty/<strategia>.json.
Uzycie: python3 karta_strategii.py demo_10k [losowych=60]   (tylko odczyt baz; panel z cache dane/panel.npz)"""
import os, sys, json, copy, time, sqlite3, shutil, tempfile
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); PROJ = os.path.join(HERE, '..')
sys.path.insert(0, HERE)
from backtest import run, rolling_mean
from panel import corp_events

def db(): return sqlite3.connect('file:' + os.path.join(PROJ, 'dane', 'gielda.db') + '?mode=ro', uri=True, timeout=60)

def panel():
    z = np.load(os.path.join(PROJ, 'dane', 'panel.npz'), allow_pickle=True); P = {k: z[k] for k in z.files}; P['dates_s'] = [str(d) for d in P['dates']]; return P

def z_delisted(P):
    c = db(); dates = P['dates_s']; di = {d: i for i, d in enumerate(dates)}; T = len(dates)
    rows = c.execute('select name, date, close, change_pct, turnover_k, open, high, low from quotes_raw where close is not null order by name, date').fetchall(); by = {}
    for r in rows: by.setdefault(r[0], []).append(r)
    cl = P['close']; keep = []; dup = 0
    for nm, rs in by.items():
        last = [r for r in rs[-30:] if r[1] in di]
        if not last: continue
        if sum(int(np.any(np.abs(cl[di[r[1]]] - r[2]) < 1e-9)) for r in last) >= 0.8 * len(last): dup += 1; continue
        keep.append(nm)
    n0 = P['tr'].shape[1]; add = len(keep); Q = {}
    for k in ('close', 'tr', 'turn', 'opn', 'high', 'low'): Q[k] = np.hstack([P[k], np.full((T, add), np.nan)])
    for j, nm in enumerate(keep):
        rs = [r for r in by[nm] if r[1] in di]; idx = np.array([di[r[1]] for r in rs]); c_ = np.array([r[2] for r in rs], float); ch = np.array([r[3] if r[3] is not None else np.nan for r in rs], float)
        rr, ev = corp_events(idx, c_, ch); lv = np.nancumprod(np.where(np.isnan(rr), 1.0, rr)); lv = lv / lv[-1] * c_[-1]
        Q['close'][idx, n0 + j] = c_; Q['tr'][idx, n0 + j] = lv; Q['turn'][idx, n0 + j] = [r[4] for r in rs]
    Q.update({'dates': P['dates'], 'dates_s': dates, 'isins': np.concatenate([P['isins'], np.array(['RAW:' + k for k in keep])]), 'idx': P['idx'], 'idx_names': P['idx_names']})
    return Q, add, dup

def koszt_bps(sp):
    """Koszt na strone: prowizja 30 pb + pol spreadu wg plynnosci uniwersum (spread z pliku dziennego GPW: >5 mln 0,14%, 1-5 mln 0,5%, 0,1-1 mln 0,71%, <100 tys. 1,83%)."""
    t = sp.get('universe', {}).get('min_turnover_k', 300); sp_ = 0.14 if t >= 5000 else 0.5 if t >= 1000 else 0.71 if t >= 100 else 1.83
    return round(30 + sp_ * 100 / 2)

def roczne(res):
    d = res['dates']; v = np.array(res['equity']); b = np.array([np.nan if x is None else x for x in res['bench']]) if res['bench'] else None; out = {}
    for y in sorted({x[:4] for x in d}):
        ix = [i for i, x in enumerate(d) if x[:4] == y]; i0 = max(0, ix[0] - 1); i1 = ix[-1]
        bw = (b[i1] / b[i0] - 1) * 100 if b is not None and np.isfinite(b[i1]) and np.isfinite(b[i0]) else None
        out[y] = {'strategia': round((v[i1] / v[i0] - 1) * 100, 1), 'wig': None if bw is None else round(bw, 1)}
    return out

def losowe(P, sp, n, seed=7):
    T, N = P['tr'].shape; rng = np.random.default_rng(seed); cg = []; sh = []
    for k in range(n):
        key = ('rnd', 100000 + k, 0); P.setdefault('_cache', {})[key] = rng.random((T, N)); s2 = copy.deepcopy(sp); s2['signals'] = [{'factor': 'rnd', 'lb': 100000 + k, 'w': 1, 'dir': 1}]; s2['filters'] = []
        r = run(s2, P)['metrics']; cg.append(r['cagr_pct']); sh.append(r['sharpe']); del P['_cache'][key]
    return np.array(cg), np.array(sh)

def karta(nazwa, nl=60):
    t0 = time.time(); sp = json.load(open(os.path.join(PROJ, 'strategie', nazwa + '.json'))); sp = {k: v for k, v in sp.items() if k not in ('profil', 'wejscie', 'cel_zysku_pct', 'zrodlo', 'radar_profil')}
    kb = koszt_bps(sp); P = panel(); Q, add, dup = z_delisted(P)
    r = run({**sp, 'cost_bps': kb}, Q); m = r['metrics']; ro = roczne(r)
    lat = {y: v['strategia'] for y, v in ro.items()}; best = max(lat, key=lat.get)
    eq = 1.0
    for y, v in lat.items():
        if y != best: eq *= 1 + v / 100
    cagr_bez_best = round((eq ** (1 / max(1, len(lat) - 1)) - 1) * 100, 1)
    lat_wig = {y: v['wig'] for y, v in ro.items() if v['wig'] is not None}; lepsze = sum(1 for y, v in ro.items() if v['wig'] is not None and v['strategia'] > v['wig'])
    c, s = losowe(Q, {**sp, 'cost_bps': kb}, nl); rb = run({**sp, 'cost_bps': kb}, Q)['metrics']
    out = {'strategia': nazwa, 'wygenerowano': time.strftime('%Y-%m-%d %H:%M'), 'okres': f"{r['dates'][0]} - {r['dates'][-1]}", 'koszt_na_strone_pb': kb, 'spolek_wycofanych_dodanych': add,
           'cagr_pct': m['cagr_pct'], 'cagr_wig_pct': m.get('cagr_wig_pct'), 'sharpe': m['sharpe'], 'max_obsuniecie_pct': m['max_obsuniecie_pct'], 'obrot_roczny_pct': m.get('obrot_roczny_pct'),
           'roczne': ro, 'lata_lepsze_od_wig': f'{lepsze}/{len(ro)}', 'najlepszy_rok': best, 'cagr_bez_najlepszego_roku_pct': cagr_bez_best,
           'losowe': {'n': nl, 'cagr_p5_p50_p95': [round(float(np.percentile(c, q)), 1) for q in (5, 50, 95)], 'percentyl_cagr': round(float((c < rb['cagr_pct']).mean() * 100), 1), 'percentyl_sharpe': round(float((s < rb['sharpe']).mean() * 100), 1)},
           'zastrzezenie': 'Backtest historyczny 2018-2026 (spolki wycofane dolaczone, koszt zalezny od plynnosci). Wyniki zawyzone przez przezywalnosc i wielokrotne testowanie, nie sa obietnica skutecznosci; prawdziwy test to konto demo w czasie rzeczywistym.', 'czas_s': round(time.time() - t0)}
    os.makedirs(os.path.join(PROJ, 'dane', 'karty'), exist_ok=True); json.dump(out, open(os.path.join(PROJ, 'dane', 'karty', nazwa + '.json'), 'w'), ensure_ascii=False, indent=1); return out

if __name__ == '__main__':
    o = karta(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 60); print(json.dumps({k: o[k] for k in ('strategia', 'cagr_pct', 'cagr_wig_pct', 'sharpe', 'max_obsuniecie_pct', 'lata_lepsze_od_wig', 'cagr_bez_najlepszego_roku_pct', 'losowe', 'czas_s')}, ensure_ascii=False))

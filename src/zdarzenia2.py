"""Badanie reakcji kursu na komunikaty - wersja ostrozna: deduplikacja (spolka, dzien, kategoria), t-statystyka z klastrowaniem po tygodniu, podzial na dwie polowy okresu,
spojnosc znaku po kwartalach i poprawka FDR (Benjamini-Hochberg) na liczbe testow. CLI: python3 zdarzenia2.py [q_FDR=0.10]"""
import sys, os, json, math, datetime
import numpy as np
from zdarzenia import zdarzenia
OUT = os.path.join(os.path.dirname(__file__), '..', 'dane', 'wyniki', 'zdarzenia2.json'); HZ = (1, 5, 20)

def pval(t): return math.erfc(abs(t) / math.sqrt(2))   # normalne przyblizenie, dwustronnie

def stats(items):
    """items: [(date, value)]. Zwraca n, srednia, t naiwne, t po tygodniach (klastrowane)."""
    v = np.array([x[1] for x in items], float); n = len(v)
    if n < 3: return None
    t_naiv = v.mean() / (v.std(ddof=1) / math.sqrt(n)) if v.std(ddof=1) > 0 else 0.0
    wk = {}
    for d, x in items: wk.setdefault(datetime.date.fromisoformat(d).isocalendar()[:2], []).append(x)
    m = np.array([np.mean(a) for a in wk.values()]); w = np.array([len(a) for a in wk.values()], float)
    if len(m) < 4: return {'n': n, 'mean': float(v.mean()), 't_naiv': float(t_naiv), 't_cl': None, 'weeks': len(m)}
    mu = float(np.average(m, weights=w)); se = math.sqrt(np.sum(w ** 2 * (m - mu) ** 2)) / w.sum() if len(m) > 1 else None   # blad standardowy sredniej wazonej po klastrach (przyblizony)
    return {'n': n, 'mean': float(v.mean()), 't_naiv': float(t_naiv), 't_cl': float(mu / se) if se else None, 'weeks': len(m)}

def fdr(ps, q):
    idx = np.argsort(ps); m = len(ps); ok = np.zeros(m, bool); k = -1
    for r, i in enumerate(idx, 1):
        if ps[i] <= q * r / m: k = r
    if k > 0: ok[idx[:k]] = True
    return ok

def run(q=0.10, minn=30):
    ev = zdarzenia(); seen = set(); E = []
    for e in ev:
        k = (e['isin'], e['date'], e['cat'])
        if k in seen: continue
        seen.add(k); E.append(e)
    dates = sorted(e['date'] for e in E); mid = dates[len(dates) // 2]
    rows = []
    for cat in sorted({e['cat'] for e in E}):
        for h in HZ:
            it = [(e['date'], e[h]) for e in E if e['cat'] == cat and e[h] is not None]
            if len(it) < minn: continue
            s = stats(it)
            if not s or s['t_cl'] is None: continue
            a = [x for x in it if x[0] < mid]; b = [x for x in it if x[0] >= mid]
            ma = float(np.mean([x[1] for x in a])) if len(a) >= 10 else None; mb = float(np.mean([x[1] for x in b])) if len(b) >= 10 else None
            qs = {}
            for d, x in it: qs.setdefault(d[:4] + 'Q' + str((int(d[5:7]) - 1) // 3 + 1), []).append(x)
            qm = [np.mean(v) for v in qs.values() if len(v) >= 8]; same = sum(1 for z in qm if np.sign(z) == np.sign(s['mean'])) if qm else 0
            rows.append({'cat': cat, 'h': h, **s, 'p': pval(s['t_cl']), 'mean_I': ma, 'mean_II': mb, 'n_I': len(a), 'n_II': len(b), 'kwartaly_zgodne': f'{same}/{len(qm)}'})
    ok = fdr(np.array([r['p'] for r in rows]), q)
    for r, o in zip(rows, ok):
        r['fdr'] = bool(o); r['stabilne'] = bool(o and r['mean_I'] is not None and r['mean_II'] is not None and np.sign(r['mean_I']) == np.sign(r['mean_II']) == np.sign(r['mean']))
    rows.sort(key=lambda r: -abs(r['t_cl']))
    os.makedirs(os.path.dirname(OUT), exist_ok=True); json.dump({'podzial': mid, 'q': q, 'n_zdarzen': len(E), 'testow': len(rows), 'wyniki': rows}, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print(f'zdarzen po deduplikacji: {len(E)} (z {len(ev)}), testow: {len(rows)}, podzial okresu: {mid}, FDR q={q}')
    print(f"{'kategoria':20s} {'h':>2s} {'n':>5s} {'sr pp':>6s} {'t_nai':>6s} {'t_kl':>6s} {'I':>6s} {'II':>6s} {'kw':>5s}  FDR  stabilne")
    for r in rows[:28]:
        f = lambda x: '   n/d' if x is None else f'{x:6.2f}'
        print(f"{r['cat']:20s} {r['h']:2d} {r['n']:5d} {r['mean']:6.2f} {r['t_naiv']:6.2f} {r['t_cl']:6.2f} {f(r['mean_I'])} {f(r['mean_II'])} {r['kwartaly_zgodne']:>5s}  {'tak' if r['fdr'] else '-':3s}  {'TAK' if r['stabilne'] else '-'}")

if __name__ == '__main__': run(float(sys.argv[1]) if len(sys.argv) > 1 else 0.10)

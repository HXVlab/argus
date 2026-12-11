"""Badanie zdarzen: co robil kurs (ponad srednia plynnych spolek, rowne wagi) po komunikatach danej kategorii.
Baza: ostatnie zamkniecie przed reakcja; reakcja = pierwsza sesja >= data komunikatu (przed 17:00) albo > data (po 17:00).
CLI: python3 zdarzenia.py   -> tabela per kategoria i horyzont (1/5/20 sesji), zapis dane/wyniki/zdarzenia.json"""
import sqlite3, os, json, bisect
import numpy as np
from panel import build

HZ = (1, 5, 20)
DB = os.path.join(os.path.dirname(__file__), '..', 'dane', 'gielda.db')
OUT = os.path.join(os.path.dirname(__file__), '..', 'dane', 'wyniki', 'zdarzenia.json')

def zdarzenia(P=None, grupuj=('cat',)):
    P = P or build(); dates = [str(d) for d in P['dates']]; ii = {s: i for i, s in enumerate(P['isins'])}
    tr = P['tr']; wig = P['idx'][:, list(P['idx_names']).index('WIG')]
    c = sqlite3.connect(DB, timeout=60)
    rows = c.execute('select r.geru_id, r.isin, r.published_at, k.cat, k.dir from reports r join klasa k using(geru_id) where r.isin is not null and r.published_at is not null').fetchall()
    ev = []
    for gid, isin, pub, cat, d in rows:
        j = ii.get(isin)
        if j is None: continue
        day, tm = pub[:10], pub[11:16]
        r = bisect.bisect_right(dates, day) if tm >= '17:00' else bisect.bisect_left(dates, day)
        if r < 1 or r >= len(dates): continue
        base = r - 1; rec = {'geru_id': gid, 'isin': isin, 'date': day, 'cat': cat, 'dir': d}
        for h in HZ:
            t = r + h - 1
            if t >= len(dates) or not (tr[base, j] > 0) or not (tr[t, j] > 0): rec[h] = None; continue
            a = tr[t, j] / tr[base, j] - 1
            ok = (tr[base] > 0) & (tr[t] > 0) & (np.nan_to_num(P['turn'][base]) > 100)
            w = float(np.mean(tr[t][ok] / tr[base][ok] - 1)) if ok.sum() > 20 else 0.0   # benchmark: srednia plynnych spolek (rowne wagi), nie WIG
            rec[h] = (a - w) * 100
        ev.append(rec)
    return ev

def tabela(ev, klucz=lambda e: e['cat']):
    g = {}
    for e in ev: g.setdefault(klucz(e), []).append(e)
    out = []
    for k, es in sorted(g.items(), key=lambda kv: -len(kv[1])):
        row = {'grupa': k, 'n': len(es)}
        for h in HZ:
            v = np.array([e[h] for e in es if e[h] is not None], float)
            row[f'h{h}'] = {'n': int(len(v)), 'srednia_pp': round(float(v.mean()), 2) if len(v) else None, 'mediana_pp': round(float(np.median(v)), 2) if len(v) else None,
                            'trafnosc_pct': round(float((v > 0).mean() * 100), 1) if len(v) else None,
                            't': round(float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))), 2) if len(v) > 2 and v.std(ddof=1) > 0 else None}
        out.append(row)
    return out

if __name__ == '__main__':
    ev = zdarzenia(); t = tabela(ev)
    os.makedirs(os.path.dirname(OUT), exist_ok=True); json.dump({'n_zdarzen': len(ev), 'tabela': t}, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print('zdarzen z kursem:', len(ev))
    print(f"{'kategoria':22s} {'n':>4s} | {'1s sr':>6s} {'5s sr':>6s} {'5s t':>5s} {'20s sr':>6s} {'20s n':>5s}")
    for r in t:
        h1, h5, h20 = r['h1'], r['h5'], r['h20']
        print(f"{str(r['grupa']):22s} {r['n']:4d} | {h1['srednia_pp']!s:>6s} {h5['srednia_pp']!s:>6s} {h5['t']!s:>5s} {h20['srednia_pp']!s:>6s} {h20['n']:5d}")

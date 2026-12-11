"""Wielkosc zakupu insidera jako sila sygnalu (krok 11 planu): dryf po zakupach duzych vs malych wzgledem obrotu spolki.
Dane: archiwum insider_tx (Bankier, rosnie codziennie). Test dopiero od N >= 200 kupnach z kursem; wczesniej zapisuje tylko postep.
Wynik: dane/wyniki/insiderzy_wielkosc.json."""
import os, json, datetime, sqlite3
import numpy as np
import zd_wspolne as W
import badanie_zdarzen as E
MIN_N = 200

def oblicz():
    c = W.db(); firmy = c.execute('select isin, ticker, name, short from companies').fetchall()
    def isin_of(nm):
        n = nm.lower()
        for f in firmy:
            if (f[1] or '').lower() == n: return f[0]
        for f in firmy:
            if n and ((f[3] or '').lower().startswith(n) or (f[2] or '').lower().startswith(n)): return f[0]
    try: tx = c.execute("select spolka, wartosc, pub from insider_tx where kier='kupno' and wartosc>0").fetchall()
    except Exception: tx = []
    ev = []
    for sp, w, pub in tx:
        i = isin_of(sp)
        if i: ev.append((len(ev) + 1, i, pub + ' 18:00', 'zakup', w))
    out = {'czas': datetime.datetime.now().isoformat(timespec='minutes'), 'kupna_w_archiwum': len(tx), 'z_isin': len(ev), 'wymagane': MIN_N, 'status': 'zbieranie danych'}
    if len(ev) >= MIN_N:
        wmap = {g: w for g, _, _, _, w in ev}; P = W.panel(False); rows = E.licz(P, [(g, i, p, gr) for g, i, p, gr, _ in ev], 'GPW', 100)
        for r in rows: r['ratio'] = wmap[r['gid']] / (r['turn'] * 1000) if r['turn'] > 0 else None
        R = [r for r in rows if r['ratio'] is not None]
        if len(R) >= MIN_N:
            med = float(np.median([r['ratio'] for r in R])); res = {}
            for nm, f in (('duze (powyzej mediany udzialu w obrocie)', lambda r: r['ratio'] >= med), ('male', lambda r: r['ratio'] < med)):
                B = [r for r in R if f(r)]; res[nm] = {'n': len(B)}
                for k in ('ar0', 5, 10, 20):
                    v = np.array([r[k] for r in B], float); m = np.isfinite(v); s = W.cl_stats(W.winsor(v[m]), [r['d'] for r, mm in zip(B, m) if mm]) if m.sum() > 20 else None
                    if s: res[nm][str(k)] = {x: round(y, 3) if isinstance(y, float) else y for x, y in s.items()}
            out.update({'status': 'policzone', 'mediana_udzialu_w_obrocie': med, 'wyniki': res})
    json.dump(out, open(os.path.join(W.PROJ, 'dane', 'wyniki', 'insiderzy_wielkosc.json'), 'w'), ensure_ascii=False, indent=1); return out

if __name__ == '__main__': print(oblicz())

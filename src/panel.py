"""Panel danych do analiz: macierze data x spolka (kurs, poziom total return skorygowany o splity i dywidendy, obrot, WIG).
Korekty wykrywamy z kolumny 'zmiana kursu %' GPW (liczona od kursu odniesienia skorygowanego o zdarzenia): jesli kurs odniesienia != wczorajsze zamkniecie,
to byla dywidenda (spadek ref do 25%) albo split/scalenie. Poziom TR: dni zwykle = close/close_prev, dni zdarzen = (close+div)/(ref+div).
Uwaga: spolki wycofane z gieldy nie maja mapowania ISIN (quotes_raw), wiec wyniki z historii maja obciazenie przezywalnosci (survivorship bias)."""
import os, time, sqlite3, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); DB = os.path.join(HERE, '..', 'dane', 'gielda.db'); CACHE = os.path.join(HERE, '..', 'dane', 'panel.npz'); CACHE_NC = os.path.join(HERE, '..', 'dane', 'panel_nc.npz')

def corp_events(dates, close, chg):
    """Zwraca (ret_tr, ev) dla jednej spolki: dzienne stopy zwrotu TR oraz liste zdarzen (idx, typ, wartosc)."""
    n = len(close); r = np.full(n, np.nan); ev = []
    for t in range(1, n):
        c, p, g = close[t], close[t - 1], chg[t]
        if not (c > 0 and p > 0): continue
        if dates is not None and dates[t] - dates[t - 1] > 1: r[t] = c / p; continue   # luka w notowaniach: zwykla zmiana, bez wnioskowania zdarzen
        ref = c / (1 + g / 100) if g == g and g > -99 else p; f = ref / p
        tol = max(0.004, 0.0003 / p)
        if abs(f - 1) <= tol or (0.98 <= f <= 1.02 and abs(g or 0) < 0.005): r[t] = c / p
        elif 0.75 <= f < 1: d = p - ref; r[t] = (c + d) / (ref + d); ev.append((t, 'dyw', d))
        else: r[t] = c / ref; ev.append((t, 'split', f))
    # blyski danych: split i szybki powrot (iloczyn ~1) -> traktuj jako blad notowania, bez zdarzenia
    out = []; skip = set()
    for i, e in enumerate(ev):
        if i in skip: continue
        if e[1] == 'split':
            for j in range(i + 1, min(i + 3, len(ev))):
                if ev[j][1] == 'split' and ev[j][0] - e[0] <= 3 and 0.8 <= e[2] * ev[j][2] <= 1.25:
                    skip.add(j)
                    for t in range(e[0], ev[j][0]): r[t] = 1.0   # dni z bledem notowania: bez zmiany
                    r[ev[j][0]] = close[ev[j][0]] / close[e[0] - 1]   # powrot liczony od ostatniego dobrego kursu
                    e = None; break
        if e is not None: out.append(e)
    return r, out

def build(force=False, nc=False):
    CF = CACHE_NC if nc else CACHE
    if not force and os.path.exists(CF) and time.time() - os.path.getmtime(CF) < 6 * 3600:
        z = np.load(CF, allow_pickle=True)
        return {k: z[k] for k in z.files}
    c = sqlite3.connect(DB, timeout=60)
    rows = c.execute('select isin, date, close, change_pct, turnover_k, open, high, low from quotes where close is not null and isin ' + ('' if nc else 'not ') + 'in (select isin from companies where rynek=\'NC\') order by isin, date').fetchall()
    dates = sorted({r[1] for r in rows}); di = {d: i for i, d in enumerate(dates)}; isins = sorted({r[0] for r in rows}); ii = {s: i for i, s in enumerate(isins)}
    T, N = len(dates), len(isins); close = np.full((T, N), np.nan); tr = np.full((T, N), np.nan); turn = np.full((T, N), np.nan); high = np.full((T, N), np.nan); low = np.full((T, N), np.nan); opn = np.full((T, N), np.nan)
    events = []; cur = None; buf = []
    def flush():
        if not buf: return
        s = buf[0][0]; j = ii[s]; idx = np.array([di[b[1]] for b in buf]); cl = np.array([b[2] for b in buf], float); ch = np.array([b[3] if b[3] is not None else np.nan for b in buf], float)
        r, ev = corp_events(idx, cl, ch)
        if nc:    # NC: kurs odniesienia nie zdradza splitow/scalen; wykrywamy skok o 'okragly' wspolczynnik (>=4 lub <=1/4, tolerancja 1,2%) i neutralizujemy go w TR (9.12.2026)
            have = {e[0] for e in ev}
            for t in range(1, len(cl)):
                if t in have or not (cl[t] > 0 and cl[t - 1] > 0) or idx[t] - idx[t - 1] > 5: continue
                q = cl[t] / cl[t - 1]
                for nn in (4, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 100):
                    if abs(q - nn) < 0.012 * nn or abs(q - 1 / nn) < 0.012 / nn:
                        r[t] = q / (nn if q > 1 else 1.0 / nn); ev.append((t, 'split_nc', q)); break
        lv = np.nancumprod(np.where(np.isnan(r), 1.0, r)); lv = lv / lv[-1] * cl[-1]   # poziom TR zakotwiczony w ostatnim kursie
        close[idx, j] = cl; tr[idx, j] = lv; turn[idx, j] = [b[4] for b in buf]; opn[idx, j] = [b[5] for b in buf]; high[idx, j] = [b[6] for b in buf]; low[idx, j] = [b[7] for b in buf]
        for t, k, v in ev: events.append((s, dates[idx[t]], k, float(v)))
    for r in rows:
        if cur != r[0]: flush(); buf = []; cur = r[0]
        buf.append(r)
    flush()
    # indeksy
    idx_names = ['WIG', 'WIG20', 'MWIG40', 'SWIG80', 'WIG20TR', 'WIG30']; idxm = np.full((T, len(idx_names)), np.nan)
    try:
        for name, d, cl in c.execute('select name, date, close from index_quotes where name in (%s)' % ','.join('?' * len(idx_names)), idx_names):
            if d in di: idxm[di[d], idx_names.index(name)] = cl
    except sqlite3.OperationalError: pass
    out = dict(dates=np.array(dates), isins=np.array(isins), close=close, tr=tr, turn=turn, opn=opn, high=high, low=low, idx=idxm, idx_names=np.array(idx_names), events=np.array(events, dtype=object))
    np.savez(CF, **out); return out

if __name__ == '__main__':
    p = build(True); print('sesji', len(p['dates']), 'spolek', len(p['isins']), 'zdarzen', len(p['events']), p['dates'][0] if len(p['dates']) else '-', p['dates'][-1] if len(p['dates']) else '-')

"""Badanie zdarzen ESPI/EBI, uruchamiane co miesiac (krok 8 planu 9.12.2026; wynik: dane/wyniki/zdarzenia_e1.json, widok #/zdarzenia). Wersja produkcyjna E1: badanie zdarzen ESPI/EBI w wersji WYKONALNEJ (wejscie po zamknieciu sesji reakcji), osobno GPW i NC, z podzialem na plynnosc.
Dzien reakcji r: pierwsza sesja, ktorej zamkniecie (17:00) jest po publikacji. AR0 = reakcja w dniu r (od zamkniecia r-1, NIE do zarobienia bez wczesniejszej pozycji).
Drift h = zwrot TR od zamkniecia r do zamkniecia r+h minus zwrot rynku rownych wag (spolki z obrotem 60s >= 100 tys. zl GPW / 20 tys. NC) w tym samym oknie.
Wartosci winsoryzowane 1/99 pct w obrebie grupy, blad std klastrowany po dacie r, poprawka FDR (BH) na liczbe testow.
Deduplikacja: (spolka, dzien r, grupa). Uzycie: AUDYT_TMP=... python3 e1_zdarzenia.py"""
import os, json, bisect, datetime
import numpy as np
import zd_wspolne as W
from backtest import rolling_mean

HZ = (1, 5, 10, 20)

def grupy_zdarzen(c):
    """Zwraca liste (geru_id, isin, published_at, grupa). Grupy: kategoria/kierunek z klasa + pochodne z wyciag."""
    ins = {gid: json.loads(d).get('rodzaj') for gid, d in c.execute("select geru_id, dane from wyciag where typ='insider'")}
    wyn = {}
    for gid, d in c.execute("select geru_id, dane from wyciag where typ='wyniki'"):
        d = json.loads(d); n, p = d.get('netto'), d.get('netto_poprz')
        if n is not None and p not in (None, 0): wyn[gid] = 'wyniki_netto_lepsze_rr' if n > p else 'wyniki_netto_gorsze_rr'
    out = []
    for gid, isin, pub, cat, dr in c.execute('select r.geru_id, r.isin, r.published_at, k.cat, k.dir from reports r join klasa k using(geru_id) where r.isin is not null and r.published_at is not null'):
        g = f'{cat}{"+" if dr == 1 else "-" if dr == -1 else ""}'
        out.append((gid, isin, pub, g))
        if cat in ('insider', 'insider_kupno', 'insider_sprzedaz'):
            rz = ins.get(gid)
            if cat == 'insider_kupno' or rz == 'zakup': out.append((gid, isin, pub, 'INSIDER_ZAKUP (klasa lub wyciag)'))
            if cat == 'insider_sprzedaz' or rz == 'zbycie': out.append((gid, isin, pub, 'INSIDER_ZBYCIE (klasa lub wyciag)'))
        if gid in wyn: out.append((gid, isin, pub, wyn[gid]))
    # rekomendacje domow maklerskich (data wydania, bez godziny -> reakcja od nastepnej sesji, ostroznie)
    for isin, rodzaj, data in c.execute('select isin, rodzaj, data from rekomendacje where data is not null'):
        g = {'kupuj': 'REKOM_kupuj/akumuluj', 'akumuluj': 'REKOM_kupuj/akumuluj', 'przeważaj': 'REKOM_kupuj/akumuluj', 'sprzedaj': 'REKOM_sprzedaj/redukuj', 'redukuj': 'REKOM_sprzedaj/redukuj', 'trzymaj': 'REKOM_trzymaj/neutralnie', 'neutralnie': 'REKOM_trzymaj/neutralnie'}.get(rodzaj)
        if g: out.append((None, isin, data + ' 18:00', g))
    return out

def licz(P, ev, rynek, min_turn_mkt):
    dates = P['dates_s']; ii = {s: i for i, s in enumerate(P['isins'])}; tr = P['tr']; T = len(dates)
    at = rolling_mean(P['turn'], 60)
    liq = (np.nan_to_num(at) >= min_turn_mkt) & np.isfinite(tr)
    # zwrot rynku rownych wag z r do r+h: srednia z (tr[r+h]/tr[r]-1) po plynnych w r
    def mkt(r, h):
        ok = liq[r] & np.isfinite(tr[r + h]) & (tr[r] > 0)
        return float(np.mean(tr[r + h][ok] / tr[r][ok] - 1)) if ok.sum() > 15 else np.nan
    mcache = {}
    rows = []; seen = set()
    for gid, isin, pub, g in ev:
        j = ii.get(isin)
        if j is None: continue
        day, tm = pub[:10], pub[11:16]
        r = bisect.bisect_right(dates, day) if tm >= '17:00' else bisect.bisect_left(dates, day)
        if r < 61 or r >= T: continue
        k = (isin, r, g)
        if k in seen: continue
        seen.add(k)
        if not (tr[r - 1, j] > 0 and tr[r, j] > 0): continue
        a = at[r - 1, j]; rec = {'gid': gid, 'g': g, 'd': dates[r], 'turn': float(a) if a == a else 0.0}
        if (r, 0) not in mcache:
            ok = liq[r] & (tr[r - 1] > 0) & (tr[r] > 0); mcache[(r, 0)] = float(np.mean(tr[r][ok] / tr[r - 1][ok] - 1)) if ok.sum() > 15 else np.nan
        rec['ar0'] = (tr[r, j] / tr[r - 1, j] - 1 - mcache[(r, 0)]) * 100
        for h in HZ:
            if r + h >= T or not (tr[r + h, j] > 0): rec[h] = np.nan; continue
            if (r, h) not in mcache: mcache[(r, h)] = mkt(r, h)
            rec[h] = (tr[r + h, j] / tr[r, j] - 1 - mcache[(r, h)]) * 100
        rows.append(rec)
    return rows

def tabela(rows, rynek, buckets):
    out = []
    grupy = sorted({r['g'] for r in rows})
    for g in grupy:
        R = [r for r in rows if r['g'] == g]
        if len(R) < 40: continue
        for bn, lo, hi in buckets:
            B = [r for r in R if lo <= r['turn'] < hi]
            if len(B) < 40: continue
            row = {'rynek': rynek, 'grupa': g, 'plynnosc': bn, 'n': len(B)}
            for key in ['ar0'] + list(HZ):
                v = np.array([r[key] for r in B], float); m = np.isfinite(v)
                if m.sum() < 30: continue
                vw = W.winsor(v[m]); s = W.cl_stats(vw, [r['d'] for r, mm in zip(B, m) if mm])
                if s: row[str(key)] = {k: round(x, 3) if isinstance(x, float) else x for k, x in s.items()}
            # stabilnosc: znak sredniej h=10 w dwoch polowach okresu
            v10 = [(r['d'], r[10]) for r in B if np.isfinite(r[10])]
            if len(v10) > 40:
                v10.sort(); half = len(v10) // 2
                row['h10_pol_I'] = round(float(np.mean(W.winsor([x for _, x in v10[:half]]))), 2); row['h10_pol_II'] = round(float(np.mean(W.winsor([x for _, x in v10[half:]]))), 2)
            out.append(row)
    return out

def oblicz():
    c = W.db(); ev = grupy_zdarzen(c); wyn = []
    for nc, rynek, mt, buckets in [(False, 'GPW', 100, [('wszystkie', 0, 1e12), ('obrot<300k', 0, 300), ('300k-2mln', 300, 2000), ('>=2mln', 2000, 1e12)]),
                                   (True, 'NC', 20, [('wszystkie', 0, 1e12), ('obrot<50k', 0, 50), ('>=50k', 50, 1e12)])]:
        P = W.panel(nc); rows = licz(P, ev, rynek, mt); wyn += tabela(rows, rynek, buckets)
    tests = [(i, h) for i, r in enumerate(wyn) for h in ('5', '10') if r['plynnosc'] == 'wszystkie' and h in r]
    ok = W.fdr([wyn[i][h]['p'] for i, h in tests], 0.10)
    for (i, h), o in zip(tests, ok): wyn[i][h]['fdr10'] = bool(o)
    out = {'czas': datetime.datetime.now().isoformat(timespec='minutes'), 'zdarzen_surowych': len(ev), 'testow_fdr': len(tests), 'wyniki': wyn}
    d = os.path.join(W.PROJ, 'dane', 'wyniki'); os.makedirs(d, exist_ok=True)
    prev = os.path.join(d, 'zdarzenia_e1.json')
    if os.path.exists(prev): os.replace(prev, os.path.join(d, 'zdarzenia_e1.poprzedni.json'))
    json.dump(out, open(prev, 'w'), ensure_ascii=False, indent=1); return out

if __name__ == '__main__':
    o = oblicz(); print('zdarzen', o['zdarzen_surowych'], 'wierszy', len(o['wyniki']))

"""Raporty okresowe (krok 10 planu 9.12.2026): faktyczne daty publikacji, test "przed raportem" i dryf po wynikach wg kierunku zysku netto r/r.
Zdarzenia: ESPI/EBI typ 'Polroczny' (raporty okresowe, od 2021) + raporty o tytule 'Raport kwartalny/roczny...'. Kierunek: zysk netto kwartalu (hist typ Q) vs ten sam kwartal rok wczesniej.
Wynik: dane/wyniki/raporty.json (okna: 10 i 5 sesji przed, dzien reakcji, 1/5/20 po) oraz test trafnosci prognozy terminu (data sprzed roku + 365 dni).
Uzycie: python3 badanie_raportow.py"""
import os, re, json, bisect, datetime
import numpy as np
import zd_wspolne as W
from backtest import rolling_mean

PRE = (10, 5); POST = (1, 5, 20)
EX = re.compile(r'harmonogram|termin|schedule|zmian|korekt|lokal|niefinans|zamieszcz|liczb|op[oó]źn|wydłuż|dodatk|uzupełn|przesun|prognoz|szacun|wstępn|rekomend|dywid|zwołan|walne|uchwał|zakup|zbyci|umow|badania', re.I)
PAT = re.compile(r'^\s*(skonsolidowany\s+|jednostkowy\s+)?(raport|report|sprawozdani|consolidated|quarterly|annual)', re.I)

def zdarzenia(c):
    out = {}
    for gid, isin, pub, kind, t in c.execute("select geru_id, isin, published_at, kind, title from reports where isin is not null and published_at is not null and (kind='Półroczny' or (title<>'' and kind<>'Półroczny'))"):
        if kind != 'Półroczny' and not (PAT.search(t or '') and not EX.search(t or '') and re.search(r'kwarta|roczn|półrocz|annual|quarter', t or '', re.I)): continue
        out[gid] = (isin, pub, kind, t or '')
    return out

def kwartal(pub, kind, t):
    """Kwartal, ktorego dotyczy raport (rok/Qn) lub None."""
    y, m = int(pub[:4]), int(pub[5:7]); mm = re.search(r'(I{1,3}|IV)\s+kwarta[łl]\w*\s+(\d{4})', t or '')
    if mm: return f"{mm.group(2)}/Q{ {'I': 1, 'II': 2, 'III': 3, 'IV': 4}[mm.group(1)] }"
    if kind == 'Półroczny' and 8 <= m <= 10: return f'{y}/Q2'
    return None

def kierunek(c, isin, q):
    if not q: return None
    y, n = q.split('/Q'); prev = f'{int(y) - 1}/Q{n}'
    v = {r[0]: r[1] for r in c.execute("select okres, wartosc from hist where isin=? and typ='Q' and pozycja='netto' and okres in (?,?)", (isin, q, prev))}
    if q in v and prev in v and v[prev] is not None and v[q] is not None: return 'netto lepszy r/r' if v[q] > v[prev] else 'netto gorszy r/r'
    return None

def licz(P, c, ev, min_turn_mkt=100):
    dates = P['dates_s']; ii = {s: i for i, s in enumerate(P['isins'])}; tr = P['tr']; T = len(dates); at = rolling_mean(P['turn'], 60)
    liq = (np.nan_to_num(at) >= min_turn_mkt) & np.isfinite(tr); mc = {}
    def mk(a, b):
        if (a, b) not in mc:
            ok = liq[a] & (tr[a] > 0) & np.isfinite(tr[b]); mc[(a, b)] = float(np.mean(tr[b][ok] / tr[a][ok] - 1)) if ok.sum() > 15 else np.nan
        return mc[(a, b)]
    rows = []; seen = set()
    for gid, (isin, pub, kind, t) in ev.items():
        j = ii.get(isin)
        if j is None: continue
        day, tm = pub[:10], pub[11:16]; r = bisect.bisect_right(dates, day) if tm >= '17:00' else bisect.bisect_left(dates, day)
        if r < 61 or r + 1 >= T or (isin, r) in seen or not (tr[r - 1, j] > 0 and tr[r, j] > 0): continue
        seen.add((isin, r)); a = at[r - 1, j]; q = kwartal(pub, kind, t)
        rec = {'d': dates[r], 'isin': isin, 'turn': float(a) if a == a else 0.0, 'kier': kierunek(c, isin, q)}
        for h in PRE:
            rec[f'pre{h}'] = (tr[r - 1, j] / tr[r - 1 - h, j] - 1 - mk(r - 1 - h, r - 1)) * 100 if tr[r - 1 - h, j] > 0 else np.nan
        rec['ar0'] = (tr[r, j] / tr[r - 1, j] - 1 - mk(r - 1, r)) * 100
        for h in POST: rec[f'po{h}'] = (tr[r + h, j] / tr[r, j] - 1 - mk(r, r + h)) * 100 if r + h < T and tr[r + h, j] > 0 else np.nan
        rows.append(rec)
    return rows

def tab(rows):
    out = []; KEYS = [f'pre{h}' for h in PRE] + ['ar0'] + [f'po{h}' for h in POST]
    for g, f in [('wszystkie raporty', lambda r: True), ('netto lepszy r/r', lambda r: r['kier'] == 'netto lepszy r/r'), ('netto gorszy r/r', lambda r: r['kier'] == 'netto gorszy r/r'), ('płynniejsze (obrót >= 1 mln)', lambda r: r['turn'] >= 1000), ('mniej płynne (< 300 tys.)', lambda r: r['turn'] < 300)]:
        R = [r for r in rows if f(r)]
        if len(R) < 40: continue
        row = {'grupa': g, 'n': len(R)}
        for k in KEYS:
            v = np.array([r[k] for r in R], float); m = np.isfinite(v)
            if m.sum() < 30: continue
            s = W.cl_stats(W.winsor(v[m]), [r['d'] for r, mm in zip(R, m) if mm])
            if s: row[k] = {x: round(y, 3) if isinstance(y, float) else y for x, y in s.items()}
        out.append(row)
    return out

def trafnosc_terminu(ev):
    """Prognoza terminu: ta sama spolka, ten sam rodzaj okresu rok wczesniej + 365 dni; blad w dniach."""
    by = {}
    for gid, (isin, pub, kind, t) in ev.items(): by.setdefault((isin, pub[5:7] if kind == 'Półroczny' else 'x'), []).append(datetime.date.fromisoformat(pub[:10]))
    err = []
    for k, ds in by.items():
        ds.sort()
        for a, b in zip(ds, ds[1:]):
            if 330 <= (b - a).days <= 400: err.append(abs((b - a).days - 365))
    e = np.array(err)
    return {'n': len(e), 'mediana_bledu_dni': float(np.median(e)) if len(e) else None, 'w_7_dni_pct': round(float((e <= 7).mean() * 100), 1) if len(e) else None, 'w_3_dni_pct': round(float((e <= 3).mean() * 100), 1) if len(e) else None}

def nadchodzace(c, ev, dni=45):
    """Przewidywane terminy raportow na najblizsze dni: data publikacji sprzed roku + 365 dni (w 83% w granicach 7 dni od faktu)."""
    today = datetime.date.today(); nm = {r[0]: (r[1], r[2]) for r in c.execute('select isin, ticker, short from companies')}; out = []
    for gid, (isin, pub, kind, t) in ev.items():
        d = datetime.date.fromisoformat(pub[:10]) + datetime.timedelta(days=365)
        if today <= d <= today + datetime.timedelta(days=dni): out.append({'isin': isin, 'ticker': nm.get(isin, (None, None))[0], 'nazwa': nm.get(isin, (None, None))[1], 'przewidywana_data': d.isoformat(), 'rodzaj': kind if kind == 'Półroczny' else 'okresowy'})
    return sorted(out, key=lambda x: x['przewidywana_data'])

def oblicz():
    c = W.db(); ev = zdarzenia(c); P = W.panel(False); rows = licz(P, c, ev)
    out = {'czas': datetime.datetime.now().isoformat(timespec='minutes'), 'zdarzen': len(ev), 'z_kursem': len(rows), 'tabela': tab(rows), 'termin_prognoza': trafnosc_terminu(ev), 'nadchodzace': nadchodzace(c, ev),
           'uwaga': 'Zdarzenia: raporty okresowe ESPI/EBI (glownie polroczne od 2021) i raporty z tytulem; kwartalnych i rocznych z pustym tytulem baza nie rozpoznaje.'}
    json.dump(out, open(os.path.join(W.PROJ, 'dane', 'wyniki', 'raporty.json'), 'w'), ensure_ascii=False, indent=1); return out

if __name__ == '__main__':
    o = oblicz(); print(o['zdarzen'], o['z_kursem'], o['termin_prognoza'])
    for r in o['tabela']: print(r['grupa'], r['n'], {k: (v['srednia'], v['t']) for k, v in r.items() if isinstance(v, dict)})

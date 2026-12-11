"""Strona spolki: operacje (dywidendy/splity wykryte z notowan), zdarzenia na wykresie, analiza techniczna (wskazniki, sygnaly, formacje, trendy, stopy zwrotu vs branza).
Etykiety opisowe (wzrostowy/spadkowy/neutralny), bez rekomendacji. Obliczenia z kursow skorygowanych o dywidendy i splity (poziom TR z panel.py)."""
import os, sqlite3, time
import numpy as np
from fastapi import APIRouter, HTTPException
HERE = os.path.dirname(os.path.abspath(__file__)); DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/company')
_P = {'main': None, 'nc': None}

def init(panel, panel_nc): _P['main'] = panel; _P['nc'] = panel_nc

def _q(sql, a=()):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=30); c.row_factory = sqlite3.Row
    try: return c.execute(sql, a).fetchall()
    finally: c.close()

def _panel_of(isin):
    r = _q('select rynek from companies where isin=?', (isin,))
    if not r: raise HTTPException(404, 'brak spolki')
    P = (_P['nc']() if r[0]['rynek'] == 'NC' else _P['main']())
    ii = np.where(P['isins'] == isin)[0]
    if not len(ii): raise HTTPException(404, 'brak notowan')
    return P, int(ii[0])

def adj_factors(isin):
    """{data: wspolczynnik korekty} = TR/close dla kazdej sesji (1.0 gdy brak zdarzen po tej dacie)."""
    P, j = _panel_of(isin); c = P['close'][:, j]; t = P['tr'][:, j]; ok = np.isfinite(c) & np.isfinite(t) & (c > 0)
    return {str(P['dates'][i]): float(t[i] / c[i]) for i in np.where(ok)[0]}

def operacje_list(isin):
    P, j = _panel_of(isin); out = []
    for e in P['events']:
        if e[0] != isin: continue
        d, typ, v = e[1], e[2], float(e[3])
        if typ == 'dyw': out.append({'date': d, 'typ': 'dywidenda', 'wartosc': round(v, 4), 'opis': f'dywidenda ok. {v:.2f} zł na akcję (wykryta z korekty kursu odniesienia)'})
        else:
            r = 1 / v if v else 0
            out.append({'date': d, 'typ': 'split' if v < 1 else 'scalenie', 'wartosc': round(v, 6), 'opis': f'zmiana liczby akcji: współczynnik kursu {v:.4f}' + (f' (podział {r:.2f}:1)' if v < 1 and r else '')})
    return sorted(out, key=lambda x: x['date'], reverse=True)

@router.get('/{isin}/operacje')
def operacje(isin: str):
    ops = operacje_list(isin); P, j = _panel_of(isin); last = float(P['close'][:, j][np.isfinite(P['close'][:, j])][-1]) if np.isfinite(P['close'][:, j]).any() else None
    by = {}
    for o in ops:
        if o['typ'] == 'dywidenda': by.setdefault(o['date'][:4], 0.0); by[o['date'][:4]] += o['wartosc']
    return {'operacje': ops, 'dywidendy_rocznie': [{'rok': k, 'suma': round(v, 2), 'stopa_pct': round(v / last * 100, 2) if last else None} for k, v in sorted(by.items(), reverse=True)],
            'uwaga': 'Operacje wykrywamy z korekt kursu odniesienia w notowaniach GPW (okres od ok. 2017); kwoty są przybliżone, nie z uchwał spółek.'}

@router.get('/{isin}/zdarzenia')
def zdarzenia(isin: str, od: str = '2000-01-01'):
    ev = [{'date': o['date'], 'k': 'D' if o['typ'] == 'dywidenda' else 'S', 'txt': o['opis']} for o in operacje_list(isin) if o['date'] >= od]
    cat = {'raport_okresowy': 'R', 'insider_kupno': 'IK', 'insider_sprzedaz': 'IS', 'insider': 'I'}
    rows = _q("select substr(r.published_at,1,10) d, k.cat cat, r.title t from reports r join klasa k using(geru_id) where r.isin=? and k.cat in ('raport_okresowy','insider_kupno','insider_sprzedaz','insider') and substr(r.published_at,1,10)>=? order by r.published_at", (isin, od))
    for r in rows: ev.append({'date': r['d'], 'k': cat[r['cat']], 'txt': (r['t'] or '')[:90]})
    return sorted(ev, key=lambda x: x['date'])

# ---------- wskazniki ----------
def _ema(a, n):
    k = 2 / (n + 1); out = np.full(len(a), np.nan); p = np.nan
    for i, v in enumerate(a):
        if not np.isfinite(v): out[i] = p; continue
        p = v if not np.isfinite(p) else v * k + p * (1 - k); out[i] = p
    return out
def _sma(a, n):
    out = np.full(len(a), np.nan)
    if len(a) >= n: cs = np.cumsum(np.insert(a, 0, 0.0)); out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out
def _sma_nan(a, n):
    """SMA odporna na NaN: wynik tylko z pelnych okien (brak = puste)"""
    a = np.asarray(a, float); out = np.full(len(a), np.nan)
    if len(a) >= n:
        ok = np.isfinite(a); cs = np.cumsum(np.insert(np.where(ok, a, 0.0), 0, 0.0)); cn = np.cumsum(np.insert(ok.astype(int), 0, 0))
        w = (cs[n:] - cs[:-n]) / n; full = (cn[n:] - cn[:-n]) == n; out[n - 1:] = np.where(full, w, np.nan)
    return out
def _roll(a, n, fn):
    out = np.full(len(a), np.nan)
    for i in range(n - 1, len(a)): out[i] = fn(a[i - n + 1:i + 1])
    return out
def _rsi(c, n=14):
    d = np.diff(c, prepend=np.nan); g = np.where(d > 0, d, 0.0); l = np.where(d < 0, -d, 0.0); out = np.full(len(c), np.nan)
    if len(c) <= n: return out
    ag, al = g[1:n + 1].mean(), l[1:n + 1].mean(); out[n] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, len(c)):
        ag = (ag * (n - 1) + g[i]) / n; al = (al * (n - 1) + l[i]) / n; out[i] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    return out

def serie(isin):
    P, j = _panel_of(isin); c0 = P['close'][:, j]; t = P['tr'][:, j]; ok = np.isfinite(c0) & np.isfinite(t) & (c0 > 0)
    idx = np.where(ok)[0]; f = t[idx] / c0[idx]
    cl = t[idx]; op = np.where(np.isfinite(P['opn'][idx, j]), P['opn'][idx, j], c0[idx]) * f
    hi = np.where(np.isfinite(P['high'][idx, j]), P['high'][idx, j], c0[idx]) * f; lo = np.where(np.isfinite(P['low'][idx, j]), P['low'][idx, j], c0[idx]) * f
    return [str(x) for x in P['dates'][idx]], op, hi, lo, cl, P['turn'][idx, j], P, j

def _wskazniki(op, hi, lo, c, tn):
    n = len(c); I = {}
    I['rsi'] = _rsi(c, 14)
    ll = _roll(lo, 14, np.min); hh = _roll(hi, 14, np.max); k = np.where(hh - ll > 0, 100 * (c - ll) / (hh - ll), np.nan); I['sts_k'] = _sma_nan(k, 3); I['sts_d'] = _sma_nan(I['sts_k'], 3)
    I['sts_k'][:15] = np.nan; I['sts_d'][:17] = np.nan
    e12, e26 = _ema(c, 12), _ema(c, 26); ml = e12 - e26; ml[:25] = np.nan; I['macd'] = ml; I['sig'] = _ema(ml, 9)
    e1 = _ema(np.log(c), 14); e2 = _ema(e1, 14); e3 = _ema(e2, 14); tr = np.full(n, np.nan); tr[1:] = (e3[1:] - e3[:-1]) * 100; tr[:45] = np.nan; I['trix'] = tr; I['trix_s'] = _ema(tr, 9)
    h10 = _roll(hi, 10, np.max); l10 = _roll(lo, 10, np.min); I['wr'] = np.where(h10 - l10 > 0, -100 * (h10 - c) / (h10 - l10), np.nan)
    I['roc'] = np.full(n, np.nan); I['roc'][12:] = (c[12:] / c[:-12] - 1) * 100
    fi = np.full(n, np.nan); v = np.nan_to_num(tn); fi[1:] = (c[1:] - c[:-1]) * v[1:]; I['fi'] = _ema(fi, 13)
    I['sma15'], I['sma30'], I['sma50'], I['sma200'] = _sma(c, 15), _sma(c, 30), _sma(c, 50), _sma(c, 200)
    return I

def _ver(I, c):
    last = lambda a: float(a[-1]) if len(a) and np.isfinite(a[-1]) else None
    out = []
    r = last(I['rsi']); out.append(('RSI(14)', r, None if r is None else ('wzrostowy' if r < 30 else 'spadkowy' if r > 70 else 'neutralny'), 'poniżej 30 wyprzedanie, powyżej 70 wykupienie'))
    k, d = last(I['sts_k']), last(I['sts_d']); out.append(('STS(14,3)', k, None if k is None else ('wzrostowy' if k < 20 else 'spadkowy' if k > 80 else ('wzrostowy' if d is not None and k > d else 'spadkowy' if d is not None else 'neutralny')), '%K poniżej 20 / powyżej 80, między nimi kierunek względem %D'))
    m, s = last(I['macd']), last(I['sig']); out.append(('MACD(12,26,9)', m, None if m is None or s is None else ('wzrostowy' if m > s else 'spadkowy'), 'MACD względem linii sygnału'))
    t, ts = last(I['trix']), last(I['trix_s']); out.append(('TRIX(14,9)', t, None if t is None or ts is None else ('wzrostowy' if t > ts else 'spadkowy'), 'TRIX względem linii sygnału'))
    w = last(I['wr']); out.append(('Williams %R(10)', w, None if w is None else ('wzrostowy' if w < -80 else 'spadkowy' if w > -20 else 'neutralny'), 'poniżej -80 wyprzedanie, powyżej -20 wykupienie'))
    ro = last(I['roc']); out.append(('ROC(12)', ro, None if ro is None else ('wzrostowy' if ro > 0 else 'spadkowy'), 'zmiana ceny w 12 sesjach powyżej / poniżej zera'))
    c1, s50 = float(c[-1]), last(I['sma50']); out.append(('Kurs vs SMA50', s50, None if s50 is None else ('wzrostowy' if c1 > s50 else 'spadkowy'), 'kurs powyżej / poniżej średniej 50 sesji'))
    return out

def _cross(a, b, dates, name_up, name_dn, out, lim=40):
    for i in range(max(1, len(a) - lim), len(a)):
        if not (np.isfinite(a[i]) and np.isfinite(b[i] if hasattr(b, '__len__') else b) and np.isfinite(a[i - 1])): continue
        bi = b[i] if hasattr(b, '__len__') else b; bp = b[i - 1] if hasattr(b, '__len__') else b
        if not np.isfinite(bp): continue
        if a[i - 1] <= bp and a[i] > bi: out.append({'date': dates[i], 'sygnal': name_up, 'kier': 'wzrostowy'})
        elif a[i - 1] >= bp and a[i] < bi: out.append({'date': dates[i], 'sygnal': name_dn, 'kier': 'spadkowy'})

def _sygnaly(dates, I, c, hi, lo):
    o = []; n = len(c)
    _cross(I['sma15'], I['sma30'], dates, 'SMA15 > SMA30', 'SMA15 < SMA30', o, 120)
    _cross(I['macd'], I['sig'], dates, 'MACD > sygnał', 'MACD < sygnał', o, 120)
    _cross(I['sts_k'], I['sts_d'], dates, 'STS %K > %D', 'STS %K < %D', o, 120)
    _cross(I['trix'], I['trix_s'], dates, 'TRIX > sygnał', 'TRIX < sygnał', o, 120)
    _cross(I['wr'], -80.0, dates, 'Williams %R > -80', 'Williams %R < -80', o, 120)
    _cross(I['rsi'], 30.0, dates, 'RSI > 30', 'RSI < 30', o, 120); _cross(I['rsi'], 70.0, dates, 'RSI > 70', 'RSI < 70', o, 120)
    _cross(I['fi'], 0.0, dates, 'FI > 0', 'FI < 0', o, 120); _cross(c, I['sma200'], dates, 'Kurs > SMA200', 'Kurs < SMA200', o, 120)
    for i in range(max(55, n - 120), n):
        if hi[i] >= hi[i - 54:i + 1].max() and hi[i] > hi[i - 54:i].max(): o.append({'date': dates[i], 'sygnal': '> MAX 55 sesji', 'kier': 'wzrostowy'})
        if lo[i] <= lo[i - 54:i + 1].min() and lo[i] < lo[i - 54:i].min(): o.append({'date': dates[i], 'sygnal': '< MIN 55 sesji', 'kier': 'spadkowy'})
    o.sort(key=lambda x: x['date'], reverse=True); return o[:14]

def _formacje(dates, op, hi, lo, c):
    n = len(c); out = []
    for i in range(max(6, n - 250), n):
        rng = hi[i] - lo[i]
        if rng <= 0: continue
        body = abs(c[i] - op[i]); up = c[i] > op[i]; trend = c[i - 1] / c[i - 6] - 1
        up_sh = hi[i] - max(c[i], op[i]); lo_sh = min(c[i], op[i]) - lo[i]
        if body <= .1 * rng and rng / c[i] > .004: out.append((dates[i], 'Doji' + (' (po spadku)' if trend < -.02 else ' (po wzroście)' if trend > .02 else ''), 'wzrostowy' if trend < -.02 else 'spadkowy' if trend > .02 else 'neutralny'))
        elif lo_sh >= 2 * body and up_sh <= .3 * body + 1e-9 and body > 0:
            if trend < -.02: out.append((dates[i], 'Młot', 'wzrostowy'))
            elif trend > .02: out.append((dates[i], 'Wisielec', 'spadkowy'))
        elif up_sh >= 2 * body and lo_sh <= .3 * body + 1e-9 and body > 0:
            if trend > .02: out.append((dates[i], 'Spadająca gwiazda', 'spadkowy'))
            elif trend < -.02: out.append((dates[i], 'Odwrócony młot', 'wzrostowy'))
        pu = c[i - 1] > op[i - 1]; pb = abs(c[i - 1] - op[i - 1])
        if pb > 0 and body > 0:
            if (not pu) and up and c[i] >= op[i - 1] and op[i] <= c[i - 1] and body > pb: out.append((dates[i], 'Objęcie hossy', 'wzrostowy'))
            if pu and (not up) and op[i] >= c[i - 1] and c[i] <= op[i - 1] and body > pb: out.append((dates[i], 'Objęcie bessy', 'spadkowy'))
            if (not pu) and up and op[i] > c[i - 1] and c[i] < op[i - 1] and body < pb * .6 and trend < 0: out.append((dates[i], 'Harami wzrostowe', 'wzrostowy'))
            if pu and (not up) and op[i] < c[i - 1] and c[i] > op[i - 1] and body < pb * .6 and trend > 0: out.append((dates[i], 'Harami spadkowe', 'spadkowy'))
    out.sort(key=lambda x: x[0], reverse=True); return [{'date': d, 'formacja': n_, 'kier': k} for d, n_, k in out[:10]]

def _trend(c, sesji):
    if len(c) < sesji * .8: return None
    y = np.log(c[-sesji:]); x = np.arange(len(y)); b, a = np.polyfit(x, y, 1); fit = a + b * x; ss = ((y - fit) ** 2).sum(); tot = ((y - y.mean()) ** 2).sum(); r2 = 1 - ss / tot if tot > 0 else 0
    ch = (np.exp(b * (len(y) - 1)) - 1) * 100
    lab = 'trend boczny' if abs(ch) < 8 or r2 < .25 else (('mocny trend ' if abs(ch) > 40 and r2 > .55 else 'trend ') + ('wzrostowy' if ch > 0 else 'spadkowy'))
    return {'okres_mies': round(sesji / 21), 'trend': lab, 'zmiana_dopasowana_pct': round(float(ch), 1), 'r2': round(float(r2), 2)}

@router.get('/{isin}/at')
def analiza(isin: str):
    dates, op, hi, lo, c, tn, P, j = serie(isin)
    if len(c) < 60: return {'ok': False, 'powod': 'za mało notowań (min. 60 sesji)'}
    I = _wskazniki(op, hi, lo, c, tn); ver = _ver(I, c)
    w = [v[2] for v in ver if v[2]]; up = w.count('wzrostowy'); dn = w.count('spadkowy'); tot = max(1, len(w))
    zb = 'przewaga sygnałów wzrostowych' if up / tot >= .7 else 'przewaga sygnałów spadkowych' if dn / tot >= .7 else 'wzrostowe' if up > dn else 'spadkowe' if dn > up else 'mieszane'
    zb = {'wzrostowe': 'sygnały lekko wzrostowe', 'spadkowe': 'sygnały lekko spadkowe', 'mieszane': 'sygnały mieszane'}.get(zb, zb)
    # stopy zwrotu vs branza (TR, mediana spolek z tej samej branzy w tym samym panelu)
    sec = _q('select sector from companies where isin=?', (isin,))[0]['sector']
    mem = [r['isin'] for r in _q('select isin from companies where sector=? and isin!=?', (sec, isin))] if sec else []
    ii = {s: i for i, s in enumerate(P['isins'])}; T = len(P['dates']); tr = P['tr']; rets = []
    t_last = T - 1
    def ret_col(col, ses):
        """stopa zwrotu w sesjach kalendarza panelu; ostatni i bazowy kurs nie starsze niz 5 sesji od punktu odniesienia (inaczej brak)"""
        if t_last - ses < 0: return None
        a, b = col[t_last], col[t_last - ses]
        if not (np.isfinite(a) and np.isfinite(b) and b > 0):
            fa = np.where(np.isfinite(col[:t_last + 1]))[0]
            if not len(fa) or fa[-1] < t_last - 5: return None
            a = col[fa[-1]]; fb = np.where(np.isfinite(col[:t_last - ses + 1]))[0]
            if not len(fb) or fb[-1] < t_last - ses - 5: return None
            b = col[fb[-1]]
        return (a / b - 1) * 100 if b > 0 else None
    for mth, ses in ((1, 21), (3, 63), (6, 126), (12, 252), (24, 504), (36, 756)):
        if isin in ii: s = ret_col(tr[:, ii[isin]], ses)
        else: s = None if len(c) <= ses else (c[-1] / c[-1 - ses] - 1) * 100
        if s is None: rets.append({'okres_mies': mth, 'spolka': None, 'branza': None}); continue
        vals = [v for v in (ret_col(tr[:, ii[m_]], ses) for m_ in mem if m_ in ii) if v is not None]
        rets.append({'okres_mies': mth, 'spolka': round(float(s), 2), 'branza': round(float(np.median(vals)), 2) if len(vals) >= 3 else None})
    return {'ok': True, 'data': dates[-1], 'kurs_skorygowany': round(float(c[-1]), 2), 'branza': sec, 'liczba_spolek_branzy': len(mem),
            'werdykt': zb, 'wskazniki': [{'nazwa': a, 'wartosc': None if v is None else round(v, 2), 'sygnal': s_, 'opis': o} for a, v, s_, o in ver], 'wzrostowych': up, 'spadkowych': dn,
            'sygnaly': _sygnaly(dates, I, c, hi, lo), 'formacje': _formacje(dates, op, hi, lo, c), 'trendy': [t for t in (_trend(c, s) for s in (63, 126, 252, 504, 756)) if t], 'stopy_zwrotu': rets,
            'uwaga': 'Opis wskaźników technicznych policzonych z kursów skorygowanych o dywidendy i splity; nie jest rekomendacją inwestycyjną.'}

# ---------- analiza finansowa, akcjonariat, prognozy (dane z BiznesRadaru, tabele hist2/akcjonariat/prognozy) ----------
STRONY = {'rachunek': 'Rachunek zysków i strat', 'bilans': 'Bilans', 'przeplywy': 'Przepływy pieniężne', 'w_rynkowe': 'Wskaźniki wartości rynkowej', 'w_rentownosc': 'Rentowność', 'w_przeplywy': 'Wskaźniki przepływów', 'w_zadluzenie': 'Zadłużenie', 'w_aktywnosc': 'Aktywność'}

@router.get('/{isin}/analiza')
def analiza_fin(isin: str, strona: str = 'rachunek', typ: str = 'Q', n: int = 8):
    if strona not in STRONY: raise HTTPException(400, 'zla strona')
    typ = 'R' if strona.startswith('w_') else (typ if typ in ('Q', 'Y') else 'Q')
    try: per = [r['okres'] for r in _q('select distinct okres from hist2 where isin=? and strona=? and typ=? order by okres desc limit ?', (isin, strona, typ, max(2, min(n, 20))))]
    except sqlite3.OperationalError: return {'ok': False, 'powod': 'brak danych (tabela jeszcze nie utworzona)'}
    if not per: return {'ok': False, 'powod': 'brak danych dla tej spółki (zbieramy co 30 dni)'}
    rows = _q(f"select klucz, okres, wartosc from hist2 where isin=? and strona=? and typ=? and okres in ({','.join('?' * len(per))})", (isin, strona, typ, *per))
    val = {}
    for r in rows: val.setdefault(r['klucz'], {})[r['okres']] = r['wartosc']
    et = {r['klucz']: r['etykieta'] for r in _q('select klucz, etykieta from hist2_et where strona=? order by rowid', (strona,))}
    order = list(et)
    kl = [k for k in order if k in val] + [k for k in val if '|b' not in k and k not in order]
    wiersze = [{'klucz': k, 'etykieta': et.get(k, k), 'wartosci': [val[k].get(p) for p in per], 'branza': [val.get(k + '|b', {}).get(p) for p in per] if (k + '|b') in val else None} for k in kl if '|b' not in k]
    last = _q('select max(pobrano) m from br_stan where isin=?', (isin,))[0]['m']
    return {'ok': True, 'strona': strona, 'tytul': STRONY[strona], 'typ': typ, 'okresy': per, 'wiersze': wiersze, 'pobrano': last, 'jednostka': 'tys. waluty raportu' if not strona.startswith('w_') else 'wskaźniki (jednostki jak w źródle; szare = mediana branży)'}

@router.get('/{isin}/akcjonariat')
def akcjonariat_api(isin: str):
    try: rows = [dict(r) for r in _q('select grupa, nazwa, udzial, liczba_akcji, udzial_wza, data, pobrano from akcjonariat where isin=? order by grupa, udzial desc', (isin,))]
    except sqlite3.OperationalError: rows = []
    return {'akcjonariusze': rows, 'uwaga': 'Dane o strukturze akcjonariatu z BiznesRadaru; data aktualizacji przy każdym akcjonariuszu (często raz do roku).'}

@router.get('/{isin}/prognozy')
def prognozy_api(isin: str):
    import json
    try: r = _q('select dane, pobrano from prognozy where isin=?', (isin,))
    except sqlite3.OperationalError: r = []
    return {'tabela': json.loads(r[0]['dane']) if r else None, 'pobrano': r[0]['pobrano'] if r else None, 'uwaga': 'Konsensus analityków zebrany przez BiznesRadar (prognozy nie starsze niż 6 mies.); to nie nasza prognoza.'}

@router.get('/{isin}/rekomendacje')
def rekomendacje_api(isin: str):
    import datetime, statistics
    try: rows = [dict(r) for r in _q('select rodzaj, cena_docelowa, kurs_wydania, data, autor, plik from rekomendacje where isin=? order by data desc', (isin,))]
    except sqlite3.OperationalError: rows = []
    last = _q('select close from quotes where isin=? and close is not null order by date desc limit 1', (isin,)); kurs = last[0]['close'] if last else None
    od = (datetime.date.today() - datetime.timedelta(days=365)).isoformat(); rok = [r for r in rows if r['data'] >= od]
    for r in rows: r['potencjal_pct'] = round((r['cena_docelowa'] / kurs - 1) * 100, 1) if kurs and r['cena_docelowa'] else None
    ceny = [r['cena_docelowa'] for r in rok if r['cena_docelowa']]; poz = {}
    for r in rok: poz[r['rodzaj']] = poz.get(r['rodzaj'], 0) + 1
    return {'rekomendacje': rows, 'kurs': kurs, 'ostatnie_12m': {'liczba': len(rok), 'rodzaje': poz, 'mediana_ceny_docelowej': round(statistics.median(ceny), 2) if ceny else None, 'potencjal_mediany_pct': round((statistics.median(ceny) / kurs - 1) * 100, 1) if ceny and kurs else None},
            'uwaga': 'Rekomendacje domów maklerskich zebrane przez BiznesRadar; to opinie ich autorów (rodzaj i cena docelowa wg autora), nie nasze zalecenia. Potencjał liczony względem ostatniego kursu zamknięcia.'}

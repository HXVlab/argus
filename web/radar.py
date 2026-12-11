"""Radar v1: ranking spolek GPW na najblizszy czas (tygodnie-miesiace). Wagi ustalone z gory z raportu ROZWOJ_strategie_2026-12-09.md (sekcja 3c/4), bez dopasowywania do historii.
Skladniki: -zmiennosc 120 s., momentum 12-1, odleglosc od max 52 t., niespodzianka zysku (SUE), zdarzenia ESPI z 20 sesji jako modyfikatory. Log codzienny + ocena po 5/10/20/60 sesjach wzgledem WIG.
To narzedzie edukacyjne, nie rekomendacja inwestycyjna."""
import os, sys, time, json, datetime, math, threading, sqlite3
import numpy as np
from fastapi import APIRouter, HTTPException
import portfel
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
from backtest import factor, zscore
from panel import build

router = APIRouter(prefix='/api/radar')
TZ = portfel.TZ
PROFILE = {   # (min obrot tys. zl/dzien, wagi vol/mom/hi, liczba spolek w rekomendowanym koszyku)
    '10k': dict(nazwa='Młody gracz', obrot=300, w=dict(vol=0.5, mom=1.3, hi=1.3), n=8),
    '100k': dict(nazwa='Pragmatyk', obrot=1000, w=dict(vol=1.0, mom=1.0, hi=1.0), n=10),
    '500k': dict(nazwa='Biznesmen', obrot=3000, w=dict(vol=1.5, mom=1.0, hi=0.7), n=15),
    'nc': dict(nazwa='NewConnect (monitoring, bez kont)', obrot=20, w=dict(vol=1.0, mom=0.0, hi=0.0, lot=1.0), n=15, nc=True),   # NC: momentum nie dziala, liczy sie niska zmiennosc i unikanie loterii (raport 9.12, sekcja 3b)
}
ZDARZENIA = {'dywidenda': (0.5, 'dywidenda'), 'insider_kupno': (0.5, 'zakup przez insidera'), 'emisja_akcji': (-1.0, 'emisja akcji'), 'ryzyko_negatywne': (-1.0, 'komunikat o ryzyku'), 'kapital_rejestracja': (-1.0, 'rejestracja nowych akcji'), 'insider_sprzedaz': (-0.5, 'sprzedaż przez insidera')}

def tabela(c):
    c.executescript('create table if not exists radar_log(data text, profil text, isin text, wynik real, pozycja integer, skladowe text, o5 real, o10 real, o20 real, o60 real, primary key(data, profil, isin));')

def _z(x, ok):
    z = zscore(x[None, :], ok[None, :])[0]; return np.clip(np.nan_to_num(z, nan=0.0), -3, 3)

def _sue(c, isins):
    out = {}
    for isin in isins:
        q = {r['okres']: r['wartosc'] for r in c.execute("select okres, wartosc from hist where isin=? and typ='Q' and pozycja='netto' order by okres", (isin,)) if r['wartosc'] is not None}
        ks = sorted(q); d = []
        for k in ks:
            y, qq = k.split('/'); p = f'{int(y) - 1}/{qq}'
            if p in q: d.append(q[k] - q[p])
        if len(d) >= 6:
            h = np.array(d[-9:-1]); sd = h.std()
            if sd > 0: out[isin] = float(np.clip((d[-1] - h.mean()) / sd, -3, 3))
    return out

def _zdarzenia(c, od):
    out = {}
    for r in c.execute(f"select r.isin, k.cat from reports r join klasa k using(geru_id) where r.published_at>=? and k.cat in ({','.join('?' * len(ZDARZENIA))}) and r.isin is not null", (od,) + tuple(ZDARZENIA)): 
        out.setdefault(r['isin'], []).append(r['cat'])
    return out

def licz(profil='100k'):
    pr = PROFILE[profil]; c = portfel.conn(); P = build(nc=bool(pr.get('nc')))
    if P['tr'].shape[0] == 0: return '', []   # pusta baza: brak notowan
    t = P['tr'].shape[0] - 1; isins = [str(x) for x in P['isins']]; data = str(P['dates'][t])
    turn = factor(P, 'turn', 60)[t]; price = P['close'][t]; vol = factor(P, 'vol', 120)[t]; mom = factor(P, 'mom', 250, 20)[t]; hi = factor(P, 'hi', 250)[t]
    ok = (turn >= pr['obrot']) & (price >= 1.0) & ~np.isnan(vol)
    if not pr.get('nc'): ok &= ~np.isnan(mom) & ~np.isnan(hi)
    if ok.sum() < 12: return data, []
    mom = np.nan_to_num(mom, nan=0.0); hi = np.nan_to_num(hi, nan=1.0)
    L = P['tr']; mx = np.nanmax(np.abs(L[t - 20:t + 1] / L[t - 21:t] - 1), axis=0)   # "loteria": najwiekszy dzienny ruch z 21 sesji
    ok &= ~(vol >= np.nanpercentile(vol[ok], 80)) & ~(mx >= np.nanpercentile(mx[ok], 90))   # bez najbardziej zmiennych kwintyla i loterii
    sue = _sue(c, [isins[j] for j in np.where(ok)[0]]); sv = np.array([sue.get(isins[j], np.nan) for j in range(len(isins))])
    od = (datetime.date.fromisoformat(data) - datetime.timedelta(days=28)).isoformat(); ev = _zdarzenia(c, od)
    zv, zm, zh = _z(-vol, ok), _z(mom, ok), _z(hi, ok); zs = np.nan_to_num(sv, nan=0.0); zl = _z(-mx, ok)
    nm = {r['isin']: dict(r) for r in c.execute('select isin, ticker, name, short, sector from companies')}
    rows = []
    for j in np.where(ok)[0]:
        isin = isins[j]; pv, pm, ph = pr['w']['vol'] * zv[j], pr['w']['mom'] * zm[j], pr['w']['hi'] * zh[j] + pr['w'].get('lot', 0.0) * zl[j]; ps = 0.5 * zs[j]
        pe = sum(ZDARZENIA[x][0] for x in set(ev.get(isin, [])))
        why = []
        if zv[j] > 0.5: why.append(f'zmienność w dolnych {int(100 - 100 * (np.sum(vol[ok] < vol[j]) / ok.sum()))}% rynku' if False else 'niska zmienność')
        if pr['w']['mom'] > 0 and mom[j] > 0.15: why.append(f'momentum 12-1: {mom[j] * 100:+.0f}%')
        if pr['w']['hi'] > 0 and hi[j] > 0.93: why.append(f'{(hi[j] - 1) * 100:.0f}% od maksimum 52 t.')
        if not np.isnan(sv[j]) and sv[j] > 0.7: why.append('zysk netto powyżej trendu (SUE %+.1f)' % sv[j])
        for x in set(ev.get(isin, [])): why.append(ZDARZENIA[x][1] + (' (+)' if ZDARZENIA[x][0] > 0 else ' (-)'))
        if pr.get('nc') and zl[j] > 0.5: why.append('brak skoków dziennych (unika loterii)')
        tr_ = turn[j]; spread = 0.14 if tr_ > 5000 else 0.5 if tr_ > 1000 else 0.71 if tr_ > 100 else 1.83
        info = nm.get(isin, {})
        rows.append({'isin': isin, 'ticker': info.get('ticker'), 'nazwa': (info.get('short') or info.get('name') or isin), 'sektor': info.get('sector'), 'wynik': round(float(pv + pm + ph + ps + pe), 3),
                     'skladowe': {'zmiennosc': round(float(pv), 2), 'momentum': round(float(pm), 2), 'max52t': round(float(ph), 2), 'zysk': round(float(ps), 2), 'zdarzenia': round(float(pe), 2)}, 'uzasadnienie': why, 'obrot_tys': round(float(tr_)), 'koszt_wejscia_pct': round((1.7 if pr.get('nc') else spread / 2) + 0.3, 2), 'kurs': round(float(price[j]), 2)})
    rows.sort(key=lambda r: -r['wynik'])
    for i, r in enumerate(rows, 1): r['pozycja'] = i; r['percentyl'] = round(100 * (1 - (i - 1) / max(1, len(rows))))
    return data, rows

_cache = {}
def licz_cache(profil, ttl=600):
    z = _cache.get(profil)
    if z and time.time() - z[0] < ttl: return z[1], z[2]
    d, rows = licz(profil); _cache[profil] = (time.time(), d, rows); return d, rows

def zapisz(data=None):
    """Log codzienny pelnej listy dla 3 profili (do oceny po fakcie)."""
    c = portfel.conn(); tabela(c); n = 0
    for pf in PROFILE:
        d, rows = licz(pf)
        if c.execute('select 1 from radar_log where data=? and profil=? limit 1', (d, pf)).fetchone(): continue
        c.executemany('insert or ignore into radar_log(data,profil,isin,wynik,pozycja,skladowe) values(?,?,?,?,?,?)', [(d, pf, r['isin'], r['wynik'], r['pozycja'], json.dumps(r['skladowe'])) for r in rows]); n += len(rows)
    c.commit(); return n

def ocen_radar():
    """Po 5/10/20/60 sesjach: zwrot spolki minus zwrot WIG (z zamkniec)."""
    c = portfel.conn(); tabela(c)
    wig = [(r['date'], r['close']) for r in c.execute("select date, close from index_quotes where name='WIG' order by date")]; wd = {d: i for i, (d, _) in enumerate(wig)}
    for d in [r[0] for r in c.execute("select distinct data from radar_log where o60 is null or o20 is null or o10 is null or o5 is null")]:
        if d not in wd: continue
        i0 = wd[d]
        for pf, isin, rid in [(r['profil'], r['isin'], r) for r in c.execute('select * from radar_log where data=?', (d,))]:
            qs = {r['date']: r['close'] for r in c.execute('select date, close from quotes where isin=? and date>=? order by date limit 70', (isin, d))}
            ds = sorted(qs)
            if d not in qs: continue
            upd = {}
            for k, nn in (('o5', 5), ('o10', 10), ('o20', 20), ('o60', 60)):
                if rid[k] is None and len(ds) > nn and i0 + nn < len(wig):
                    upd[k] = round((qs[ds[nn]] / qs[d] - 1) * 100 - (wig[i0 + nn][1] / wig[i0][1] - 1) * 100, 2)
            for k, v in upd.items(): c.execute(f'update radar_log set {k}=? where data=? and profil=? and isin=?', (v, d, pf, isin))
    c.commit()

@router.get('')
def api_radar(profil: str = '100k', n: int = 30):
    if profil not in PROFILE: raise HTTPException(400, 'profil: 10k, 100k lub 500k')
    d, rows = licz(profil); pr = PROFILE[profil]
    nowe = []
    try:
        c = portfel.conn(); tabela(c); prev = c.execute('select max(data) d from radar_log where profil=? and data<?', (profil, d)).fetchone()['d']
        if prev:
            old = {r['isin'] for r in c.execute('select isin from radar_log where profil=? and data=? and pozycja<=?', (profil, prev, n))}; nowe = [r['ticker'] for r in rows[:n] if r['isin'] not in old]
    except Exception: pass
    uw = 'Radar v1: GPW, wagi ustalone z góry. To narzędzie edukacyjne, nie rekomendacja inwestycyjna. Skuteczność jest mierzona po fakcie (karta poniżej).'
    if pr.get('nc'): uw = 'NewConnect: momentum nie działa, ranking premiuje niską zmienność i brak skoków dziennych. Koszt wejścia ok. 2% na stronę zjada większość przewagi, więc to lista do obserwacji i unikania najgorszych, nie do aktywnego handlu. Nie dla kont demo.'
    return {'data': d, 'profil': profil, 'nazwa': pr['nazwa'], 'min_obrot_tys': pr['obrot'], 'ile_w_uniwersum': len(rows), 'lista': rows[:n], 'nowe_w_top': nowe,
            'uwaga': uw}

@router.get('/skutecznosc')
def skutecznosc():
    c = portfel.conn(); tabela(c); out = {}
    for pf in PROFILE:
        g = {}
        for k in ('o5', 'o10', 'o20', 'o60'):
            top = [r[0] for r in c.execute(f'select {k} from radar_log where profil=? and pozycja<=10 and {k} is not null', (pf,))]; all_ = [r[0] for r in c.execute(f'select {k} from radar_log where profil=? and {k} is not null', (pf,))]
            g[k] = {'top10_sr': round(sum(top) / len(top), 2) if top else None, 'n_top': len(top), 'wszyscy_sr': round(sum(all_) / len(all_), 2) if all_ else None, 'trafnosc_top_pct': round(100 * sum(1 for x in top if x > 0) / len(top)) if top else None}
        out[pf] = g
    return {'dni_w_logu': c.execute('select count(distinct data) from radar_log').fetchone()[0], 'profile': out, 'opis': 'wynik = zmiana kursu spółki minus zmiana WIG po N sesjach od dnia rankingu; ocena dopiero po zebraniu historii'}

def _petla():
    while True:
        time.sleep(300)
        try:
            n = datetime.datetime.now(TZ)
            if n.weekday() < 5 and n.strftime('%H:%M') >= '17:20': zapisz()
            ocen_radar()
        except Exception as e: print('radar:', e, flush=True)
threading.Thread(target=_petla, daemon=True).start()

"""API i strona narzedzia do analizy spolek GPW (lokalnie, :8793)."""
import os, re, sqlite3, datetime, collections
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
app = FastAPI(title='Argus')

# --- ochrona (audyt bezp. 11.12): nagłówek Host (DNS rebinding) i CSRF dla zapisów ---
import ipaddress
from starlette.responses import PlainTextResponse
def _host_ok(h):
    h = (h or '').split(':')[0].strip('[]').lower()
    if h in ('localhost', '127.0.0.1', '::1') or h.endswith('.ts.net'): return True
    try: return ipaddress.ip_address(h) in ipaddress.ip_network('100.64.0.0/10')
    except ValueError: return False
@app.middleware('http')
async def _ochrona(request, call_next):
    if not _host_ok(request.headers.get('host')): return PlainTextResponse('zly Host', status_code=403)
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        sf = request.headers.get('sec-fetch-site'); og = request.headers.get('origin')
        if sf and sf not in ('same-origin', 'none'): return PlainTextResponse('CSRF: zadanie z innej strony', status_code=403)
        if og and og.split('://', 1)[-1].lower() != (request.headers.get('host') or '').lower(): return PlainTextResponse('CSRF: zly Origin', status_code=403)
    return await call_next(request)
from portfel import router as portfel_router
app.include_router(portfel_router)
from obserwowane import router as watch_router, start as watch_start
from filtry import router as filtry_router, start as filtry_start
from heatmapa import router as heat_router
app.include_router(heat_router)
from skladniki import router as skl_router, indeksy_isin
app.include_router(skl_router)
from finanse_api import router as fin_router
app.include_router(fin_router)
from makro_nbp import router as makro_router
app.include_router(makro_router)
from insiderzy import router as ins_router
app.include_router(ins_router)
from dlaczego import router as why_router
app.include_router(why_router)
from ai_portfele import router as liga_router
app.include_router(liga_router)
from konta import router as konta_router
app.include_router(konta_router)
from rekom import router as rekom_router
app.include_router(rekom_router)
from analiza_rek import router as ar_router
app.include_router(ar_router)
from radar import router as radar_router
app.include_router(radar_router)
from karta import router as karta_router
app.include_router(karta_router)
from zdarzenia_api import router as zdarzenia_router
app.include_router(zdarzenia_router)
from dywidendy import router as dyw_router
app.include_router(dyw_router)
from kalendarz import router as kal_router
from live import router as live_router
app.include_router(live_router)
from live_cel import router as cel_router
app.include_router(cel_router)
app.include_router(kal_router)
app.include_router(watch_router)
app.include_router(filtry_router)
@app.on_event('startup')
def _watch_startup():
    watch_start(); filtry_start(lambda r: screener(r))
    try:
        import makro_live; makro_live.start()
    except Exception: pass
CAT = [('transakcje', 'Transakcje osób zarządzających', r'transakcj|art\. ?19'), ('dywidenda', 'Dywidenda', r'dywiden'), ('skup', 'Skup akcji własnych', r'skup|nabyci[ea] akcji własnych'),
       ('wyniki', 'Raporty okresowe i wyniki', r'raport (roczny|okresowy|półroczny|kwartalny)|wyniki|przychod|sprawozdani'), ('wladze', 'Zmiany we władzach', r'rezygnac|powołani|odwołani|zarząd|rada nadzorcza'),
       ('walne', 'Walne zgromadzenie', r'walne|zwołani|uchwał'), ('kapital', 'Emisja i kapitał', r'emisj|kapitał|obligacj|podwyższeni'), ('umowy', 'Umowy', r'umow|zamówieni|kontrakt')]
LABELS = {k: n for k, n, _ in CAT}; LABELS['inne'] = 'Inne'
def cat(t):
    for k, _, rx in CAT:
        if re.search(rx, t or '', re.I): return k
    return 'inne'
def q(sql, args=(), one=False):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    try:
        r = c.execute(sql, args); return (r.fetchone() if one else r.fetchall())
    finally: c.close()
def d(r): return dict(r) if r is not None else None

@app.get('/api/search')
def search(qs: str = ''):
    s = qs.strip()
    if len(s) < 1: return []
    like = f'%{s}%'
    rows = q("select isin, name, ticker, sector from companies where name like ? or ticker like ? or isin like ? or short like ? order by case when ticker like ? then 0 else 1 end, name limit 12", (like, like, like, like, s + '%'))
    return [dict(r) for r in rows]

@app.get('/api/company/{isin}')
def company(isin: str):
    c = d(q('select * from companies where isin=?', (isin,), one=True))
    if not c: raise HTTPException(404, 'nie ma takiej spółki')
    snap = d(q('select * from snapshots where isin=? order by taken_at desc limit 1', (isin,), one=True))
    rows = q('select date, close, turnover_k from quotes where isin=? order by date', (isin,))
    trends = {}
    if rows:
        last = rows[-1]['close']; lastd = datetime.date.fromisoformat(rows[-1]['date'])
        def back(days):
            t = (lastd - datetime.timedelta(days=days)).isoformat(); prev = [r for r in rows if r['date'] <= t]
            return round((last / prev[-1]['close'] - 1) * 100, 2) if prev and prev[-1]['close'] else None
        trends = {'1m': back(30), '3m': back(91), '6m': back(182), '12m': back(365), 'ytd': None}
        y = [r for r in rows if r['date'] < f'{lastd.year}-01-01']
        if y and y[-1]['close']: trends['ytd'] = round((last / y[-1]['close'] - 1) * 100, 2)
        t30 = [r['turnover_k'] for r in rows[-30:] if r['turnover_k'] is not None]; t90 = [r['turnover_k'] for r in rows[-90:] if r['turnover_k'] is not None]
        trends['turnover_30d_k'] = round(sum(t30) / len(t30), 1) if t30 else None; trends['turnover_90d_k'] = round(sum(t90) / len(t90), 1) if t90 else None
        trends['sessions'] = len(rows); trends['from'] = rows[0]['date']; trends['to'] = rows[-1]['date']
    reps = q('select published_at, title, kind from reports where isin=? order by published_at desc', (isin,))
    cats = collections.Counter(cat(r['title']) for r in reps); months = collections.Counter(r['published_at'][:7] for r in reps)
    return {'company': c, 'snapshot': snap, 'trends': trends, 'reports_total': len(reps), 'categories': [{'key': k, 'label': LABELS[k], 'count': n} for k, n in cats.most_common()], 'months': sorted(months.items())}

@app.get('/api/company/{isin}/quotes')
def quotes(isin: str, days: int = 400, adj: int = 0):
    since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    rows = [dict(r) for r in q('select q.date, q.open, q.high, q.low, q.close, q.change_pct, q.turnover_k, d.volume, d.trades from quotes q left join daily d on d.isin=q.isin and d.date=q.date where q.isin=? and q.date>=? order by q.date', (isin, since))]
    if adj:
        try:
            import spolka_at
            fa = spolka_at.adj_factors(isin)
            for r in rows:
                f = fa.get(r['date'])
                if f:
                    for k in ('open', 'high', 'low', 'close'):
                        if r[k] is not None: r[k] = round(r[k] * f, 4)
        except Exception: pass
    return rows

@app.get('/api/company/{isin}/reports')
def reports(isin: str, cat_key: str = '', limit: int = 60):
    rows = q('select geru_id, published_at, kind, system, number, title, body from reports where isin=? order by published_at desc limit 400', (isin,))
    out = []
    for r in rows:
        k = cat(r['title'])
        if cat_key and k != cat_key: continue
        out.append({'id': r['geru_id'], 'at': r['published_at'], 'kind': r['kind'], 'system': r['system'], 'number': r['number'], 'title': r['title'], 'cat': k, 'label': LABELS[k], 'url': f"https://www.gpw.pl/komunikat?geru_id={r['geru_id']}", 'summary': (r['body'] or '')[16:260]})
        if len(out) >= limit: break
    return out

@app.get('/api/overview')
def overview():
    lastd = q('select max(date) m from quotes', one=True)['m']
    movers = []; active = []
    if lastd:
        base = "select c.isin, c.name, c.ticker, q.close, q.change_pct, q.turnover_k from quotes q join companies c on c.isin=q.isin where q.date=? "
        movers = [dict(r) for r in q(base + 'and q.turnover_k>200 order by q.change_pct desc limit 8', (lastd,))] + [dict(r) for r in q(base + 'and q.turnover_k>200 order by q.change_pct asc limit 8', (lastd,))]
        active = [dict(r) for r in q(base + 'order by q.turnover_k desc limit 10', (lastd,))]
    recent = [dict(r) for r in q("select r.geru_id, r.published_at, r.issuer, r.isin, r.title from reports r order by r.published_at desc limit 25")]
    for r in recent: r['cat'] = LABELS[cat(r['title'])]
    since = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    cats = collections.Counter(cat(r['title']) for r in q('select title from reports where published_at>=?', (since,)))
    return {'last_session': lastd, 'movers': movers, 'active': active, 'recent': recent, 'categories': [{'label': LABELS[k], 'count': n} for k, n in cats.most_common()],
            'counts': {'companies': q('select count(*) n from companies', one=True)['n'], 'reports': q('select count(*) n from reports', one=True)['n'], 'sessions': q('select count(distinct date) n from quotes', one=True)['n']}}

@app.get('/')
def index(): return FileResponse(os.path.join(HERE, 'static', 'index.html'))
app.mount('/static', StaticFiles(directory=os.path.join(HERE, 'static')), name='static')


# ---- ssródsesyjne (tiki z intraday.db -> swiece) ----
import sqlite3 as _sq, datetime as _dt
from zoneinfo import ZoneInfo as _Z
_TZ = _Z('Europe/Warsaw')

@app.get('/api/company/{isin}/intraday')
def intraday(isin: str, interval: int = 5, sessions: int = 5):
    interval = interval if interval in (1, 5, 15, 30, 60) else 5
    c = _sq.connect(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'intraday.db'), timeout=30)
    rows = c.execute('select ts, last, vol, trades, turn_k from ticks where isin=? order by ts', (isin,)).fetchall()
    days = sorted({_dt.datetime.fromtimestamp(r[0], _TZ).date() for r in rows})[-max(1, min(sessions, 30)):]
    keep = set(days); out = []; pv = pt = ptn = 0; pday = None; cur = None
    for ts, last, vol, tr, tk in rows:
        if last is None: continue
        t = _dt.datetime.fromtimestamp(ts, _TZ)
        if t.date() not in keep: continue
        if t.date() != pday: pv = pt = ptn = 0; pday = t.date()
        if vol is not None and vol < pv: continue   # cofniety (nieaktualny) stan zrodla: pomijamy tik
        dv, dt_, dtn = max(0, (vol or 0) - pv), max(0, (tr or 0) - pt), max(0.0, (tk or 0) - ptn); pv, pt, ptn = max(pv, vol or 0), max(pt, tr or 0), max(ptn, tk or 0)
        b = t.replace(minute=(t.minute // interval * interval) % 60 if interval < 60 else 0, second=0, microsecond=0)
        if interval == 60: b = t.replace(minute=0, second=0, microsecond=0)
        key = b.strftime('%Y-%m-%d %H:%M')
        if cur and cur['date'] == key:
            cur['high'] = max(cur['high'], last); cur['low'] = min(cur['low'], last); cur['close'] = last; cur['volume'] += dv; cur['trades'] += dt_; cur['turnover_k'] += dtn
        else:
            if cur: out.append(cur)
            cur = {'date': key, 'open': last, 'high': last, 'low': last, 'close': last, 'volume': dv, 'trades': dt_, 'turnover_k': dtn}
    if cur: out.append(cur)
    if not rows or out and out[0]['volume'] == 0 and out[-1]['volume'] == 0:
        try: _idx_vol(isin, interval, keep, out, c)
        except Exception: pass
    return out

def _idx_vol(name, interval, keep, out, c):
    """Wolumen, obrot i liczba transakcji indeksu = suma po skladnikach (przyrosty ich tikow w kubelkach). Wolumen jest sumaryczny dla spolek, nie jest oficjalna wartoscia GPW."""
    from skladniki import skladniki
    mem = skladniki(name)
    if not mem: return
    days_ = {k[:10] for k in [o['date'] for o in out]}
    agg = {}
    for isin_ in mem:
        pv = pt = ptn = 0; pday = None
        for ts, vol, tr, tk in c.execute('select ts, vol, trades, turn_k from ticks where isin=? order by ts', (isin_,)):
            t = _dt.datetime.fromtimestamp(ts, _TZ)
            if t.date() not in keep: continue
            if t.date() != pday: pv = pt = ptn = 0; pday = t.date()
            if vol is not None and vol < pv: continue   # cofniety (nieaktualny) stan zrodla: pomijamy tik
            dv, dt_, dtn = max(0, (vol or 0) - pv), max(0, (tr or 0) - pt), max(0.0, (tk or 0) - ptn); pv, pt, ptn = max(pv, vol or 0), max(pt, tr or 0), max(ptn, tk or 0)
            b = t.replace(minute=(t.minute // interval * interval) % 60 if interval < 60 else 0, second=0, microsecond=0)
            if interval == 60: b = t.replace(minute=0, second=0, microsecond=0)
            k = b.strftime('%Y-%m-%d %H:%M'); x = agg.setdefault(k, [0, 0, 0.0]); x[0] += dv; x[1] += dt_; x[2] += dtn
    for o in out:
        x = agg.get(o['date'])
        if x: o['volume'], o['trades'], o['turnover_k'] = x[0], x[1], round(x[2], 1)


# ---- laboratorium strategii i screener ----
import sys as _sys, json as _json, glob as _glob, threading as _th, time as _time
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
_RD = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'wyniki')
_PANEL = {'p': None, 't': 0}; _PANEL_NC = {'p': None, 't': 0}; _plock = _th.Lock()

def panel():
    with _plock:
        if _PANEL['p'] is None or _time.time() - _PANEL['t'] > 3600:
            from panel import build
            _PANEL['p'] = build(); _PANEL['t'] = _time.time()
        return _PANEL['p']

def panel_nc():
    with _plock:
        if _PANEL_NC['p'] is None or _time.time() - _PANEL_NC['t'] > 3600:
            from panel import build
            _PANEL_NC['p'] = build(nc=True); _PANEL_NC['t'] = _time.time()
        return _PANEL_NC['p']

import spolka_at
spolka_at.init(panel, panel_nc)
app.include_router(spolka_at.router)

@app.get('/api/lab/list')
def lab_list():
    out = []
    for f in sorted(_glob.glob(os.path.join(_RD, '*.json'))):
        if os.path.basename(f).startswith('szukaj_'): continue
        r = _json.load(open(f))
        if not r.get('metrics'): continue
        out.append({k: r.get(k) for k in ('name', 'opis', 'metrics', 'metrics_uczenie', 'metrics_test', 'metrics_po_podatku', 'podzial', 'stworzono', 'spec')})
    return out

@app.get('/api/lab/szukaj')
def lab_szukaj():
    fs = sorted(_glob.glob(os.path.join(_RD, 'szukaj_*.json')))
    return _json.load(open(fs[-1])) if fs else {}

@app.get('/api/lab/result/{name}')
def lab_result(name: str):
    f = os.path.join(_RD, re.sub(r'[^A-Za-z0-9_-]', '', name) + '.json')
    if not os.path.exists(f): raise HTTPException(404, 'brak wyniku')
    return _json.load(open(f))

from fastapi import Body
@app.post('/api/lab/run')
def lab_run(spec: dict = Body(...)):
    from labor import evaluate, save
    spec = dict(spec); spec['name'] = re.sub(r'[^A-Za-z0-9_-]', '', str(spec.get('name', 'wlasna'))) or 'wlasna'
    r = evaluate(spec, panel())
    if 'error' in r: raise HTTPException(400, r['error'])
    save(r); return {'ok': True, 'name': r['name'], 'metrics': r['metrics']}


def sygnaly_komunikatow():
    """Sygnaly z komunikatow ESPI/EBI per ISIN dla screenera: liczby w oknach 7/30/90 dni, skup, umowy, insiderzy (z kategorii klasyfikatora), emisje, nadchodzaca dywidenda (z wyciagu). Tylko fakty z klasyfikacji, bez ocen."""
    import datetime, json as _j
    T = datetime.date.today(); d = lambda n: (T - datetime.timedelta(days=n)).isoformat()
    out = {}
    for r in q("select r.isin isin, coalesce(k.cat,'inne') cat, sum(r.published_at>=?) n7, sum(r.published_at>=?) n14, sum(r.published_at>=?) n30, count(*) n90, max(r.published_at) last from reports r left join klasa k using(geru_id) where r.published_at>=? and r.isin is not null group by r.isin, cat", (d(7), d(14), d(30), d(90))):
        o = out.setdefault(r['isin'], {'kom7': 0, 'kom30': 0, 'skup30': 0, 'umowa14': 0, 'ins_k30': 0, 'ins_s30': 0, 'emisja90': 0, 'ostatni': None, 'ostatni_kat': None})
        o['kom7'] += r['n7'] or 0; o['kom30'] += r['n30'] or 0
        if r['cat'] == 'skup_akcji': o['skup30'] += r['n30'] or 0
        if r['cat'] == 'umowa_znaczaca': o['umowa14'] += r['n14'] or 0
        if r['cat'] in ('insider_kupno',): o['ins_k30'] += r['n30'] or 0
        if r['cat'] in ('insider_sprzedaz',): o['ins_s30'] += r['n30'] or 0
        if r['cat'] == 'emisja_akcji': o['emisja90'] += r['n90'] or 0
        if r['cat'] not in ('termin_raportu', 'korekta_raportu', 'inne') and (not o['ostatni'] or r['last'] > o['ostatni']): o['ostatni'] = r['last']; o['ostatni_kat'] = r['cat']
    for r in q("select r.isin isin, w.dane dane from wyciag w join reports r using(geru_id) where w.typ='dywidenda' and r.published_at>=? and r.isin is not null", (d(240),)):
        try: x = _j.loads(r['dane'] or '{}')
        except Exception: continue
        dd = x.get('dzien_dywidendy')
        if dd and dd >= T.isoformat() and not x.get('od_zaleznej'):
            o = out.setdefault(r['isin'], {'kom7': 0, 'kom30': 0, 'skup30': 0, 'umowa14': 0, 'ins_k30': 0, 'ins_s30': 0, 'emisja90': 0, 'ostatni': None, 'ostatni_kat': None})
            if not o.get('dyw_dzien') or dd < o['dyw_dzien']: o['dyw_dzien'] = dd; o['dyw_kwota'] = x.get('na_akcje')
    for o in out.values():
        o['ostatni'] = o['ostatni'][:10] if o['ostatni'] else None
    return out


def wyniki_rr():
    """Ostatni kwartal vs ten sam kwartal rok wczesniej z tabeli hist (BiznesRadar, kwoty w tys. PLN wg naglowka zrodla - sprawdzone na probce spolek zagranicznych): przychody, zysk netto (dominujacej, jesli jest), marza netto.
    Banki: brak 'przychodow', wiec zastepczo wynik odsetkowy + prowizyjny (bank=1). Swiezosc: wyn_stare=1 gdy kwartal starszy niz ostatni zakonczony kalendarzowo minus 1; wyn_nietyp=1 gdy rok obrotowy przesuniety (kwartal nowszy niz kalendarzowy)."""
    import datetime
    T = datetime.date.today(); qn = (T.month - 1) // 3; ost = (T.year, qn) if qn > 0 else (T.year - 1, 4); lastq = f'{ost[0]}/Q{ost[1]}'
    prevq = f'{ost[0]}/Q{ost[1] - 1}' if ost[1] > 1 else f'{ost[0] - 1}/Q4'
    out = {}; D = {}
    for r in q("select isin, okres, pozycja, wartosc from hist where typ='Q' and pozycja in ('przychody','przychody_banku','wynik_odsetkowy','wynik_prowizyjny','netto','netto_dominujacej') and okres like '____/Q_'"):
        D.setdefault(r['isin'], {}).setdefault(r['okres'], {})[r['pozycja']] = r['wartosc']
    def pick(d, *ks):
        for k in ks:
            if d.get(k) is not None: return d[k]
    def przych(d):
        v = pick(d, 'przychody', 'przychody_banku')
        if v is not None: return v, 0
        if d.get('wynik_odsetkowy') is not None and d.get('wynik_prowizyjny') is not None: return d['wynik_odsetkowy'] + d['wynik_prowizyjny'], 1
        return None, 0
    def g(x, y): return round((x / y - 1) * 100, 1) if x is not None and y is not None and y > 0 else None
    for isin, per in D.items():
        okr = sorted(p for p, d in per.items() if przych(d)[0] is not None or pick(d, 'netto_dominujacej', 'netto') is not None)
        if not okr: continue
        o = okr[-1]; pr = str(int(o[:4]) - 1) + o[4:]; a = per[o]; b = per.get(pr, {})
        (ra, bank), (rb, _) = przych(a), przych(b); na, nb = pick(a, 'netto_dominujacej', 'netto'), pick(b, 'netto_dominujacej', 'netto')
        zn = None
        if na is not None and nb is not None: zn = 'zysk po stracie' if na > 0 and nb <= 0 else 'strata po zysku' if na <= 0 and nb > 0 else 'strata' if na <= 0 else 'zysk'
        nietyp = 1 if o > lastq else 0; stare = 1 if (not nietyp and o < prevq) else 0
        lab = o.replace('/', ' ') + (' (rok obr.)' if nietyp else ' (nieaktualne)' if stare else ' (opóźnione)' if o < lastq else '')
        out[isin] = {'wyn_okres': lab, 'przych_rr': g(ra, rb), 'netto_rr': g(na, nb), 'netto_zn': zn, 'marza_n': round(na / ra * 100, 1) if na is not None and ra and ra > 0 else None, 'bank': bank, 'wyn_stare': stare, 'wyn_nietyp': nietyp}
    return out

@app.get('/api/screener')
def screener(rynek: str = 'GPW'):
    import numpy as np
    from backtest import factor
    P = panel_nc() if rynek == 'NC' else panel(); T = len(P['dates'])
    if T < 30: return {'error': 'za malo danych', 'rows': []}
    t = T - 1; isins = P['isins']; cm = {r['isin']: r for r in q('select isin, ticker, short, sector, pe, pb, div_yield, market_cap_mln from companies')}
    F = {'m1': factor(P, 'mom', 21)[t], 'm3': factor(P, 'mom', 63)[t], 'm6': factor(P, 'mom', 126)[t], 'm12': factor(P, 'mom', 252)[t], 'vol': factor(P, 'vol', 60)[t] * (252 ** .5), 'sma200': factor(P, 'sma', 200)[t], 'hi': factor(P, 'hi', 252)[t], 'rsi': factor(P, 'rsi_w', 14)[t], 'turn': factor(P, 'turn', 60)[t]}
    ins = {r['isin']: r['n'] for r in q("select r.isin, count(*) n from reports r join klasa k using(geru_id) left join wyciag w using(geru_id) where r.published_at>=date('now','-90 day') and r.isin is not null and (k.cat='insider_kupno' or (k.cat='insider' and w.dane like '%\"rodzaj\": \"zakup\"%')) group by r.isin")}
    rep = {(r['isin'], r['k']): r['n'] for r in []}
    SIG = sygnaly_komunikatow(); WRR = wyniki_rr()
    rows = []
    for j, isin in enumerate(isins):
        c = cm.get(isin)
        if not c or not np.isfinite(F['turn'][j]) or np.isnan(P['close'][t, j]): continue
        g = lambda k, m=1.0: None if not np.isfinite(F[k][j]) else round(float(F[k][j]) * m, 2)
        rows.append({'isin': isin, 'ticker': c['ticker'], 'name': c['short'], 'sector': c['sector'], 'close': round(float(P['close'][t, j]), 2), 'm1': g('m1', 100), 'm3': g('m3', 100), 'm6': g('m6', 100), 'm12': g('m12', 100), 'vol': g('vol', 100), 'sma200': g('sma200', 100 / 100) if False else (None if not np.isfinite(F['sma200'][j]) else round((float(F['sma200'][j]) - 1) * 100, 1)),
                     'hi': None if not np.isfinite(F['hi'][j]) else round((float(F['hi'][j]) - 1) * 100, 1), 'rsi': g('rsi'), 'turn': g('turn'), 'pe': c['pe'], 'pb': c['pb'], 'div': c['div_yield'], 'cap': c['market_cap_mln'], 'idx': indeksy_isin(isin), 'insider_kupno_90d': ins.get(isin, 0), **SIG.get(isin, {}), **WRR.get(isin, {})})
    import rating
    for r_ in rows: r_.update(rating.ocen(r_))
    return {'date': str(P['dates'][t]), 'rynek': rynek, 'rows': rows}

@app.get('/api/porownaj')
def porownaj(s: str, od: str = '', do: str = '', tr: int = 1):
    """Serie do porownania: s = lista po przecinku: ISIN albo idx:NAZWA (indeks). tr=1: kurs skorygowany o dywidendy i splity (total return) tam, gdzie jest."""
    import numpy as np
    P = panel(); dates = [str(d) for d in P['dates']]; ii = {x: i for i, x in enumerate(P['isins'])}; out = []
    for tok in [t.strip() for t in s.split(',') if t.strip()][:8]:
        if tok.lower().startswith('idx:'):
            n = tok[4:]; rows = q('select date, close from index_quotes where lower(name)=lower(?) and close is not null order by date', (n,))
            if rows: out.append({'key': tok, 'name': n.upper() if n.lower().startswith('wig') or n.lower().startswith('mwig') else n, 'typ': 'indeks', 'pts': [{'x': r['date'], 'y': r['close']} for r in rows if (not od or r['date'] >= od) and (not do or r['date'] <= do)]})
            continue
        co = d(q('select ticker, short, name from companies where isin=?', (tok,), one=True))
        if not co: continue
        if tr and tok in ii:
            col = P['tr'][:, ii[tok]]; pts = [{'x': dates[t], 'y': float(col[t])} for t in range(len(dates)) if np.isfinite(col[t]) and (not od or dates[t] >= od) and (not do or dates[t] <= do)]
        else:
            pts = [{'x': r['date'], 'y': r['close']} for r in q('select date, close from quotes where isin=? and close is not null order by date', (tok,)) if (not od or r['date'] >= od) and (not do or r['date'] <= do)]
        out.append({'key': tok, 'name': co['ticker'] or tok, 'typ': 'spolka', 'full': co['short'] or co['name'], 'pts': pts})
    if not do:
        for o in out:
            try:
                lp = _live_last(o['key'])
                if lp and o['pts'] and o['pts'][-1]['x'] < lp[0]: o['pts'].append({'x': lp[0], 'y': lp[1], 'live': True})
            except Exception: pass
    return out

def _tick_key(tok):
    return tok[4:].upper() if tok.lower().startswith('idx:') else tok

def _live_last(tok):
    """Ostatni zapisany tik z dzisiejszej sesji (spolka albo indeks) -> (data, kurs) albo None."""
    c = _sq.connect(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'intraday.db'), timeout=30)
    r = c.execute('select ts, last from ticks where isin=? and last is not null order by ts desc limit 1', (_tick_key(tok),)).fetchone()
    if not r: return None
    d = _dt.datetime.fromtimestamp(r[0], _TZ).date()
    return (d.isoformat(), r[1]) if d == _dt.datetime.now(_TZ).date() else None

@app.get('/api/porownaj_live')
def porownaj_live(s: str, sessions: int = 1, interval: int = 5):
    """Serie sroddzienne do porownania (kurs zamkniecia swiec): spolki (ISIN) i indeksy (idx:NAZWA) z dane/intraday.db."""
    out = []
    for tok in [t.strip() for t in s.split(',') if t.strip()][:8]:
        key = _tick_key(tok)
        try: bars = intraday(key, interval, sessions)
        except Exception: bars = []
        if tok.lower().startswith('idx:'): name, full, typ = tok[4:], '', 'indeks'
        else:
            co = d(q('select ticker, short, name from companies where isin=?', (tok,), one=True)) or {}; name, full, typ = co.get('ticker') or tok, co.get('short') or co.get('name') or '', 'spolka'
        out.append({'key': tok, 'name': name, 'full': full, 'typ': typ, 'pts': [{'x': b['date'], 'y': b['close'], 'v': b.get('turnover_k')} for b in bars if b.get('close') is not None]})
    return out

"""Zywy strumien komunikatow dla wizualizacji /static/live.html. Tylko publiczne komunikaty ESPI/EBI; klasyfikacja regulami (jesli komunikat ma wpis w klasa, to z niego, w tym AI)."""
import os, sys, json, time, sqlite3
from fastapi import APIRouter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..', 'src'))
DB = os.path.join(HERE, '..', 'dane', 'gielda.db'); STATUS = os.path.join(HERE, '..', 'dane', 'live_status.json')
router = APIRouter(prefix='/api/live')
import klasyfikuj as K
PL = {'umowa_znaczaca': 'umowa', 'insider': 'insider', 'insider_kupno': 'insider kupuje', 'insider_sprzedaz': 'insider sprzedaje', 'zmiana_udzialu': 'udziały', 'szacunek_wynikow': 'wyniki', 'emisja_akcji': 'emisja akcji', 'wniosek_pozytywny': 'dobra wiadomość', 'rezygnacja_rada': 'rada', 'spor_prawny': 'spór prawny', 'kapital_rejestracja': 'kapitał', 'dywidenda': 'dywidenda', 'skup_akcji': 'skup akcji', 'zmiana_zarzadu': 'zarząd', 'rezygnacja_zarzad': 'zarząd', 'ryzyko_negatywne': 'ryzyko', 'program_strategiczny': 'strategia', 'raport_okresowy': 'raport', 'korekta_raportu': 'korekta', 'wza': 'WZA', 'termin_raportu': 'termin raportu', 'zmiana_statutu': 'statut', 'zmiana_rady': 'rada', 'organizacyjne': 'organizacyjne', 'inne_organizacyjne': 'organizacyjne', 'dobre_praktyki': 'dobre praktyki', 'rating_regulacje': 'rating', 'zdarzenie_finansowe': 'zdarz. finansowe', 'rating_ocena': 'rating', 'inne': 'do przeglądu'}
RX = {c: rx for c, d, rx in K.RX}
def trigger(title, cat, metoda):
    if metoda not in ('regula', 'regula_tresc', 'regula_uzup'): return None
    mm = None; rx = RX.get(cat.replace('insider_kupno', 'insider').replace('insider_sprzedaz', 'insider'))
    if rx and metoda == 'regula': mm = rx.search(title or '')
    if not mm:
        for c, d, r in K.RX:
            mm = r.search(title or '')
            if mm: break
    return mm.group(0).strip()[:22] if mm else None

@router.get('/feed')
def feed(after: int = 0, limit: int = 40):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    base = "select r.geru_id, r.published_at, co.ticker, r.title, k.cat kc, k.dir kd, k.metoda km from reports r left join klasa k using(geru_id) left join companies co on co.isin=r.isin where r.isin is not null"
    if after: rows = c.execute(base + " and r.geru_id>? order by r.geru_id limit ?", (after, limit)).fetchall()
    else: rows = c.execute(base + " order by r.published_at desc limit ?", (limit,)).fetchall()[::-1]
    out = []
    for r in rows:
        if r['kc']: cat, d, m = r['kc'], r['kd'] or 0, r['km']
        else: cat, d, m = K.klasyfikuj(r['title'])
        route = 'REGUŁA' if m in ('regula', 'regula_tresc', 'regula_uzup') else ('PRZEGLĄD' if cat == 'inne' else 'AI')
        import datetime as _dt
        try: tsx = _dt.datetime.strptime(r['published_at'][:19], '%Y-%m-%d %H:%M:%S').timestamp()
        except Exception: tsx = None
        out.append({'id': r['geru_id'], 'dt': r['published_at'][:10], 'ts': tsx, 't': r['published_at'][11:16], 'tk': r['ticker'] or '?', 'ti': (r['title'] or '')[:95], 'cat': PL.get(cat, cat), 'd': d, 'r': route, 'trig': trigger(r['title'], cat, m)})
    try: status = json.load(open(STATUS))
    except Exception: status = {}
    c.close(); return {'events': out, 'status': status, 'now': time.time()}

_MK = {'t': 0, 'v': None}
@router.get('/rynek')
def rynek():
    """Ruchy kursow z danych srodsesyjnych (tik co minute): wzrosty/spadki wzgledem poprzedniego zamkniecia, serie do mini wykresow."""
    import datetime
    if time.time() - _MK['t'] < 20 and _MK['v']: return _MK['v']
    ci = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "intraday.db")}?mode=ro', uri=True); cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    mx = ci.execute("select max(ts) from ticks where isin not like 'MK:%'").fetchone()[0]
    if not mx: return {'up': [], 'down': [], 'cards': [], 'day': None}
    d0 = datetime.datetime.fromtimestamp(mx).replace(hour=0, minute=0, second=0, microsecond=0); t0 = d0.timestamp(); day = d0.date().isoformat(); out = []
    names = {r[0]: (r[1], r[2]) for r in cg.execute('select isin, ticker, coalesce(short, name) from companies')}
    for isin in [r[0] for r in ci.execute('select distinct isin from ticks where ts>=?', (t0,))]:
        rows = ci.execute('select ts, last, turn_k from ticks where isin=? and ts>=? and last>0 order by ts', (isin, t0)).fetchall()
        if len(rows) < 5 or isin not in names: continue
        pc = cg.execute('select close from (select date, close from quotes where isin=? union all select date, close from daily where isin=?) where date<? and close is not null order by date desc limit 1', (isin, isin, day)).fetchone()
        if not pc or not pc[0]: continue
        last = rows[-1][1]; turn = rows[-1][2] or 0; step = max(1, len(rows) // 60); ser = [r[1] for r in rows[::step]] + ([last] if (len(rows) - 1) % step else [])
        out.append({'isin': isin, 'open': rows[0][1], 'hi': max(r[1] for r in rows), 'lo': min(r[1] for r in rows), 'tk': names[isin][0], 'name': names[isin][1], 'last': last, 'prev': pc[0], 'chg': round((last / pc[0] - 1) * 100, 2), 'turn_k': round(turn), 'series': ser})
    liq = [o for o in out if o['turn_k'] >= 150 and abs(o['chg']) < 40]
    up = sorted([o for o in liq if o['chg'] > 0], key=lambda o: -o['chg'])[:6]; down = sorted([o for o in liq if o['chg'] < 0], key=lambda o: o['chg'])[:6]
    cards = []
    up2 = sorted([o for o in liq if o['chg'] > 0], key=lambda o: -o['chg'])[:12]; down2 = sorted([o for o in liq if o['chg'] < 0], key=lambda o: o['chg'])[:12]
    for i in range(12):
        if i < len(up2): cards.append(up2[i])
        if i < len(down2): cards.append(down2[i])
    seen = {o['isin'] for o in cards}; cards += [o for o in sorted(liq, key=lambda o: -o['turn_k']) if o['isin'] not in seen][:8]
    for o in cards + up + down:
        if 'hi52' in o: continue
        r52 = cg.execute("select max(high), min(low) from quotes where isin=? and date>=date(?, '-365 day') and date<?", (o['isin'], day, day)).fetchone()
        o['hi52'] = max(r52[0] or 0, o['hi']); o['lo52'] = min(r52[1] or 1e12, o['lo'])
    v = {'up': up, 'down': down, 'cards': cards, 'day': day, 'n': len(out), 'ts': mx}; _MK.update(t=time.time(), v=v); return v


_SNAP = {'t': 0, 'v': None}
def _snapshot_all():
    """Migawka rynku (cache 20 s): 600 zapytan o poprzednie zamkniecie kosztuje ok. 2,5 s, a wolaja ja mapa, zestawienia i szczegoly."""
    if _SNAP['v'] is not None and time.time() - _SNAP['t'] < 20: return _SNAP['v']
    v = _snapshot_all_raw(); _SNAP.update(t=time.time(), v=v); return v

def _snapshot_all_raw():
    """Wszystkie spolki z danymi srodsesyjnymi: kurs, zmiana od zamkniecia, obrot (wspolne dla /rynek i /mapa)."""
    import datetime
    ci = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "intraday.db")}?mode=ro', uri=True); cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    mx = ci.execute("select max(ts) from ticks where isin not like 'MK:%'").fetchone()[0]
    if not mx: return None, []
    d0 = datetime.datetime.fromtimestamp(mx).replace(hour=0, minute=0, second=0, microsecond=0); day = d0.date().isoformat(); out = []
    meta = {r[0]: r[1:] for r in cg.execute('select isin, ticker, coalesce(short, name), sector, market_cap_mln, rynek from companies')}
    last = {r[0]: r[1:] for r in ci.execute('select isin, last, turn_k from ticks t where ts=(select max(ts) from ticks where isin=t.isin and ts>=?) and ts>=?', (d0.timestamp(), d0.timestamp()))}
    for isin, (lp, turn) in last.items():
        if isin not in meta or not lp or lp <= 0: continue
        pc = cg.execute('select close from (select date, close from quotes where isin=? union all select date, close from daily where isin=?) where date<? and close is not null order by date desc limit 1', (isin, isin, day)).fetchone()
        if not pc or not pc[0]: continue
        out.append({'isin': isin, 'tk': meta[isin][0], 'name': meta[isin][1], 'sector': meta[isin][2], 'cap': meta[isin][3] or 0, 'rynek': meta[isin][4], 'last': lp, 'prev': pc[0], 'chg': round((lp / pc[0] - 1) * 100, 2), 'turn_k': round(turn or 0)})
    return day, out

_MP = {'t': 0, 'v': None}
@router.get('/mapa')
def mapa():
    """Kafelki mapy rynku (kapitalizacja, zmiana dzis, sektor) dla sceny na zywo."""
    if time.time() - _MP['t'] < 25 and _MP['v']: return _MP['v']
    from heatmapa import makro
    day, rows = _snapshot_all(); tiles = []
    for r in rows:
        if not r['isin'].startswith('PL') or r['cap'] <= 0 or abs(r['chg']) > 40 or r['rynek'] == 'NC': continue
        tiles.append({'tk': r['tk'], 'g': makro(r['sector'] or '') if r['sector'] else 'Pozostałe', 'cap': r['cap'], 'chg': r['chg']})
    v = {'day': day, 'tiles': sorted(tiles, key=lambda t: -t['cap'])[:170]}; _MP.update(t=time.time(), v=v); return v

@router.get('/spolka/{tk}')
def spolka(tk: str):
    """Wykres sesji spolki (tik co minute) + komunikaty z tego dnia z kierunkiem: do karty po komunikacie i osi dnia."""
    import datetime
    day, rows = _snapshot_all(); me = next((r for r in rows if r['tk'] == tk and r['rynek'] != 'NC'), None) or next((r for r in rows if r['tk'] == tk), None)
    if not me or not day: return {'ok': False}
    ci = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "intraday.db")}?mode=ro', uri=True); d0 = datetime.datetime.fromisoformat(day)
    pts = ci.execute('select ts, last from ticks where isin=? and ts>=? and last>0 order by ts', (me['isin'], d0.timestamp())).fetchall(); step = max(1, len(pts) // 150); ser = [[p[0], p[1]] for p in pts[::step]]
    if pts and ser[-1][0] != pts[-1][0]: ser.append([pts[-1][0], pts[-1][1]])
    cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); cg.row_factory = sqlite3.Row; comms = []
    for r in cg.execute("select r.geru_id, r.published_at, r.title, k.cat kc, k.dir kd, k.metoda km from reports r left join klasa k using(geru_id) where r.isin=? and r.published_at>=? order by r.published_at", (me['isin'], day)):
        if r['kc']: cat, d = r['kc'], r['kd'] or 0
        else: cat, d, _m = K.klasyfikuj(r['title'])
        try: tsx = datetime.datetime.strptime(r['published_at'][:19], '%Y-%m-%d %H:%M:%S').timestamp()
        except Exception: continue
        comms.append({'ts': tsx, 't': r['published_at'][11:16], 'cat': PL.get(cat, cat), 'd': d, 'ti': (r['title'] or '')[:90]})
    r52 = cg.execute("select max(high), min(low) from quotes where isin=? and date>=date(?, '-365 day') and date<?", (me['isin'], day, day)).fetchone()
    px_ = [p[1] for p in pts] or [me['last']]
    return {'ok': True, 'open': px_[0], 'hi': max(px_), 'lo': min(px_), 'hi52': max(r52[0] or 0, max(px_)), 'lo52': min(r52[1] or 1e12, min(px_)), 'tk': tk, 'name': me['name'], 'day': day, 'prev': me['prev'], 'last': me['last'], 'chg': me['chg'], 'turn_k': me['turn_k'], 'series': ser, 't0': d0.timestamp() + 9 * 3600, 't1': d0.timestamp() + 17 * 3600 + 300, 'comms': comms}

@router.get('/os')
def os_dnia():
    """Spolka z najwieksza liczba komunikatow dzisiaj (z danymi kursowymi): do sceny 'os dnia'."""
    day, rows = _snapshot_all()
    if not day: return {'tk': None}
    have = {r['isin']: r['tk'] for r in rows if r['rynek'] != 'NC'}
    cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    best = cg.execute("select isin, count(*) n from reports where published_at>=? and isin is not null group by isin order by n desc", (day,)).fetchall()
    cand = [(i, n) for i, n in best if i in have and n >= 2]
    return {'tk': have[cand[0][0]] if cand else None, 'list': [have[i] for i, n in cand[:5]]}


_IDX = {'t': 0, 'v': {}}
IDX_ISIN = {'WIG20': 'PL9999999987', 'WIG': 'PL9999999995', 'mWIG40': 'PL9999999912', 'sWIG80': 'PL9999999979'}
def _idx_ticks():
    """Indeksy z naszych tikow minutowych (zapisuje je cron co minute): szybkie, bez zapytania do GPW. Zwraca {} gdy dane za stare w trakcie sesji."""
    import datetime
    try:
        ci = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "intraday.db")}?mode=ro', uri=True, timeout=10); out = {}
        mx = ci.execute('select max(ts) from ticks where isin=?', ('WIG20',)).fetchone()[0]
        if not mx: return {}
        n = datetime.datetime.now(); sess = n.weekday() < 5 and datetime.time(8, 55) <= n.time() <= datetime.time(17, 10)
        if sess and time.time() - mx > 600: return {}
        d0 = datetime.datetime.fromtimestamp(mx).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        for nm in IDX_ISIN:
            pts = ci.execute('select ts, last from ticks where isin=? and ts>=? and last>0 order by ts', (nm.upper(), d0)).fetchall()
            if len(pts) < 5: return {}
            out[nm] = {'last': pts[-1][1], 'ts': pts[-1][0], 'open': pts[0][1], 'hi': max(p[1] for p in pts), 'lo': min(p[1] for p in pts), 'pts': [[p[0], p[1]] for p in pts[::max(1, len(pts) // 160)]] + [[pts[-1][0], pts[-1][1]]]}
        return out
    except Exception: return {}

def _idx_live():
    """Biezace wartosci indeksow z publicznego wykresu GPW (chart-json, tryb CURR, 1 zapytanie na 4 indeksy, cache 25 s; przy bledzie sieci/DNS zostaje ostatnia dobra wartosc do 15 min)."""
    import urllib.request, urllib.parse
    if time.time() - _IDX['t'] < 25: return _IDX['v']
    tv = _idx_ticks()
    if tv: _IDX.update(t=time.time(), v=tv, ok=time.time()); return tv
    req = json.dumps([{'isin': i, 'mode': 'CURR', 'from': '', 'to': ''} for i in IDX_ISIN.values()]); inv = {v: k for k, v in IDX_ISIN.items()}
    for _ in range(3):
        try:
            r = urllib.request.Request('https://www.gpw.pl/chart-json.php?req=' + urllib.parse.quote(req), headers={'User-Agent': 'gielda-research/0.1'})
            data = json.loads(urllib.request.urlopen(r, timeout=6).read()); out = {}
            for d in data:
                pts = d.get('data') or []
                if pts: out[inv[d['isin']]] = {'last': pts[-1]['p'], 'ts': pts[-1]['t'], 'open': next((p['p'] for p in pts if p['t'] >= pts[0]['t'] + 18), pts[0]['p']), 'hi': max(p['p'] for p in pts), 'lo': min(p['p'] for p in pts), 'pts': [[p['t'], p['p']] for p in pts[::max(1, len(pts) // 160)]] + [[pts[-1]['t'], pts[-1]['p']]]}
            if out: _IDX.update(t=time.time(), v=out, ok=time.time()); return out
        except Exception: time.sleep(1.5)
    _IDX['t'] = time.time() - 15
    return _IDX['v'] if time.time() - _IDX.get('ok', 0) < 900 else {}

@router.get('/indeks')
def indeks(nm: str = 'WIG20'):
    """Karta indeksu jak na stronach finansowych: wartosc, zmiana, wykres dnia, otwarcie/max/min/poprz. zamkniecie/zakres 52 tyg."""
    live = _idx_live().get(nm)
    if not live: return {'ok': False}
    cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); day = time.strftime('%Y-%m-%d', time.localtime(live['ts']))
    q = cg.execute('select close from index_quotes where upper(name)=upper(?) and date<? order by date desc limit 1', (nm, day)).fetchone()
    yr = cg.execute("select max(high), min(low) from index_quotes where upper(name)=upper(?) and date>=date(?, '-365 day')", (nm, day)).fetchone()
    if not q: return {'ok': False}
    hi52 = max(yr[0] or 0, live['hi']); lo52 = min(yr[1] or 1e12, live['lo'])
    import datetime
    d0 = datetime.datetime.fromtimestamp(live['ts']).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return {'ok': True, 'name': nm, 'val': live['last'], 'prev': q[0], 'chg': round((live['last'] / q[0] - 1) * 100, 2), 'diff': round(live['last'] - q[0], 2), 'open': live['open'], 'hi': live['hi'], 'lo': live['lo'], 'hi52': hi52, 'lo52': lo52, 'pts': live['pts'], 't0': d0 + 9 * 3600, 't1': d0 + 17 * 3600 + 300, 'ts': live['ts']}

_ZS = {'t': 0, 'v': None}
@router.get('/zestawienia')
def zestawienia():
    """Zestawienia dnia do scen: obrot, zaskoczenia (ruch w odchyleniach), rekordy, szacunek indeksow, podsumowanie. Cache 60 s."""
    import datetime, statistics
    if time.time() - _ZS['t'] < 60 and _ZS['v']: return _ZS['v']
    day, rows = _snapshot_all()
    if not day: return {}
    cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); cut = (datetime.date.fromisoformat(day) - datetime.timedelta(days=380)).isoformat(); H = {}
    for isin, d, cl, ch, tu in cg.execute('select isin, date, close, change_pct, turnover_k from quotes where date>=? and date<? and close is not null order by isin, date', (cut, day)): H.setdefault(isin, []).append((d, cl, ch, tu))
    liq = [r for r in rows if r['turn_k'] >= 100 and abs(r['chg']) < 40 and r['rynek'] != 'NC' and r['isin'] in H]
    obrot, zas, mx, mn, ruch = [], [], [], [], []
    for r in liq:
        h = H[r['isin']]; avg = statistics.mean([x[3] or 0 for x in h[-20:]]) or 0; chs = [x[2] for x in h[-60:] if x[2] is not None]; vol = statistics.pstdev(chs) if len(chs) > 20 else 0
        obrot.append({'tk': r['tk'], 'name': r['name'], 'turn_k': r['turn_k'], 'pct_sr': round(r['turn_k'] / avg * 100) if avg else None, 'chg': r['chg']})
        if vol > .3 and r['turn_k'] >= 150: zas.append({'tk': r['tk'], 'name': r['name'], 'chg': r['chg'], 'z': round(r['chg'] / vol, 1), 'vol': round(vol, 1)})
        yr = h[-250:]; hi = max(x[1] for x in yr); lo = min(x[1] for x in yr)
        if r['last'] > hi: mx.append({'tk': r['tk'], 'name': r['name'], 'last': r['last'], 'prev_hi': hi, 'over': round((r['last'] / hi - 1) * 100, 1), 'chg': r['chg']})
        if r['last'] < lo: mn.append({'tk': r['tk'], 'name': r['name'], 'last': r['last'], 'prev_lo': lo, 'under': round((r['last'] / lo - 1) * 100, 1), 'chg': r['chg']})
        big = max([abs(x[2]) for x in yr if x[2] is not None] or [0])
        if abs(r['chg']) >= 5 and abs(r['chg']) > big: ruch.append({'tk': r['tk'], 'name': r['name'], 'chg': r['chg'], 'poprz': round(big, 1)})
    import skladniki; mem = skladniki.czlonkostwo(); byi = {r['isin']: r for r in rows}; ind = []; live = _idx_live()
    for nm in ('WIG20', 'WIG', 'mWIG40', 'sWIG80'):
        q = cg.execute('select date, close from index_quotes where upper(name)=upper(?) and date<? order by date desc limit 2', (nm, day)).fetchall()
        if nm in live and q and q[0][1]:
            lv = live[nm]['last']; ind.append({'name': nm, 'est': round((lv / q[0][1] - 1) * 100, 2), 'val': lv, 'zrodlo': 'GPW', 'zamk': round((q[0][1] / q[1][1] - 1) * 100, 2) if len(q) == 2 else None}); continue
        ms = [byi[i] for i, ix in mem.items() if nm in ix and i in byi and byi[i]['cap'] > 0 and abs(byi[i]['chg']) < 40]
        if len(ms) < 5: continue
        est = sum(m['chg'] * m['cap'] for m in ms) / sum(m['cap'] for m in ms)
        ind.append({'name': nm, 'est': round(est, 2), 'n': len(ms), 'zrodlo': 'szac', 'zamk': round((q[0][1] / q[1][1] - 1) * 100, 2) if len(q) == 2 else None})
    comms = cg.execute("select count(*) from reports where published_at>=? and isin is not null", (day,)).fetchone()[0]
    cats = cg.execute("select coalesce(k.cat,'inne'), count(*) from reports r left join klasa k using(geru_id) where r.published_at>=? and r.isin is not null group by 1 order by 2 desc limit 5", (day,)).fetchall()
    srt = sorted(liq, key=lambda r: -r['chg'])
    v = {'day': day, 'obrot': sorted(obrot, key=lambda o: -o['turn_k'])[:7], 'zas': sorted(zas, key=lambda o: -abs(o['z']))[:6], 'max': sorted(mx, key=lambda o: -o['over'])[:7], 'min': sorted(mn, key=lambda o: o['under'])[:5], 'ruch': sorted(ruch, key=lambda o: -abs(o['chg']))[:5], 'ind': ind,
         'podsum': {'komunikaty': comms, 'kat': [[PL.get(c, c), n] for c, n in cats], 'wygrani': [{'tk': r['tk'], 'chg': r['chg']} for r in srt[:3]], 'przegrani': [{'tk': r['tk'], 'chg': r['chg']} for r in srt[::-1][:3]], 'obrot': [{'tk': o['tk'], 'turn_k': o['turn_k']} for o in sorted(obrot, key=lambda o: -o['turn_k'])[:3]], 'wzrost': sum(1 for r in liq if r['chg'] > 0), 'spadek': sum(1 for r in liq if r['chg'] < 0), 'n': len(liq)}}
    _ZS.update(t=time.time(), v=v); return v


@router.get('/kurs')
def kurs(isin: str):
    """Jedno zrodlo prawdy o biezacej zmianie kursu (to samo co Argus): ostatni tik dnia wzgledem poprzedniego zamkniecia."""
    import datetime
    ci = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "intraday.db")}?mode=ro', uri=True); cg = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    mx = ci.execute("select max(ts) from ticks where isin not like 'MK:%'").fetchone()[0]
    if not mx: return {'ok': False}
    d0 = datetime.datetime.fromtimestamp(mx).replace(hour=0, minute=0, second=0, microsecond=0); day = d0.date().isoformat()
    r = ci.execute('select ts, last from ticks where isin=? and ts>=? and last>0 order by ts desc limit 1', (isin, d0.timestamp())).fetchone()
    pc = cg.execute('select close from (select date, close from quotes where isin=? union all select date, close from daily where isin=?) where date<? and close is not null order by date desc limit 1', (isin, isin, day)).fetchone()
    if not r or not pc or not pc[0]: return {'ok': False}
    return {'ok': True, 'day': day, 'ts': r[0], 'time': datetime.datetime.fromtimestamp(r[0]).strftime('%H:%M'), 'last': r[1], 'prev': pc[0], 'chg': round((r[1] / pc[0] - 1) * 100, 2)}

"""Konta demo jak w serwisie maklerskim: wartosc, zmiana dnia, pozycje z kursami na zywo, zlecenia (stop loss), protokol zdarzen, wykresy.
Wirtualne srodki. API: GET /api/konta (lista), GET /api/konta/{pid} (szczegoly; odswiezane co kilka sekund w sesji)."""
import re, os, sys, time, datetime, sqlite3, json
from fastapi import APIRouter, HTTPException
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..', 'src'))
import portfel

router = APIRouter(prefix='/api/konta')
IDB = os.path.join(HERE, '..', 'dane', 'intraday.db')
TZ = portfel.TZ


def _demo_ids(c):
    return [r['id'] for r in c.execute("select id from portfolios where name like 'Konto demo%' order by id")]


def _kurs(c, isin):
    """Najswiezszy kurs z trzech zrodel: tik z kolektora, odczyt GPW, zamkniecie sesji. Zwraca (cena, czas, zrodlo)."""
    cand = []
    it = portfel.intra_last(isin)
    if it and it[1]: cand.append((it[0], float(it[1]), 'tik'))
    s = c.execute('select taken_at, last from snapshots where isin=? order by taken_at desc limit 1', (isin,)).fetchone()
    if s and s['last']: cand.append((s['taken_at'], float(s['last']), 'odczyt'))
    q = c.execute('select date, close from quotes where isin=? order by date desc limit 1', (isin,)).fetchone()
    if q and q['close']: cand.append((datetime.datetime.fromisoformat(q['date'] + ' 17:30').timestamp(), float(q['close']), 'zamkniecie'))
    if not cand: return None, None, None
    t, p, src = max(cand, key=lambda x: x[0]); return p, t, src


def _wig_tick(do_ts=None):
    """Wartosc WIG z tikow dnia (kolektor indeksow, notowania opoznione): ostatnia albo ostatnia nie pozniejsza niz do_ts. Zwraca (ts, wartosc) lub None."""
    try:
        c = sqlite3.connect(f'file:{IDB}?mode=ro', uri=True, timeout=10)
        try:
            r = c.execute("select ts, last from ticks where isin='WIG' and ts<=? order by ts desc limit 1", (do_ts,)).fetchone() if do_ts else c.execute("select ts, last from ticks where isin='WIG' order by ts desc limit 1").fetchone()
        finally: c.close()
        return (r[0], r[1]) if r and r[1] else None
    except Exception: return None


def _sesja(c):
    """Dzien biezacej/ostatniej sesji, stan otwarcia i kurs odniesienia (zamkniecie dnia poprzedniego)."""
    now = datetime.datetime.now(TZ); last_q = c.execute('select max(date) d from quotes').fetchone()['d']
    dzis = now.date().isoformat() if portfel.is_session_day(now.date()) and now.time() >= datetime.time(9, 0) else last_q
    return {'otwarta': portfel.market_open(), 'data': dzis, 'czas': now.strftime('%H:%M:%S')}


def _stan_na(c, pid, ts):
    """Gotowka i ilosci na chwile ts (wlacznie), z wplat i transakcji."""
    cash = sum(r['amount'] for r in c.execute('select amount from cash_moves where portfolio_id=? and ts<=?', (pid, ts)))
    hold = {}
    for t in c.execute('select * from trades where portfolio_id=? and ts<=? order by ts', (pid, ts)):
        if t['side'] in ('split',): hold[t['isin']] = hold.get(t['isin'], 0) + t['qty']; continue
        cash += (-1 if t['side'] in ('buy', 'cover') else 1) * t['qty'] * t['price'] - t['fee']
        hold[t['isin']] = hold.get(t['isin'], 0) + (t['qty'] if t['side'] in ('buy', 'cover') else -t['qty'])
    return cash, {k: v for k, v in hold.items() if v}


def _krzywa_dzienna(c, pid, p):
    t0 = datetime.date.fromtimestamp(p['created_at']).isoformat()
    dates = [r['date'] for r in c.execute('select distinct date from quotes where date>=? order by date', (t0,))]
    out = []
    for dt in dates:
        end = datetime.datetime.fromisoformat(dt + 'T23:59:59').timestamp()
        cash, hold = _stan_na(c, pid, end); v = cash
        for isin, q in hold.items():
            r = c.execute('select close from quotes where isin=? and date<=? order by date desc limit 1', (isin, dt)).fetchone(); v += q * (r['close'] if r else 0)
        out.append({'x': dt, 'y': round(v, 2)})
    return out


def _krzywa_sesji(c, pid, data):
    """Wartosc konta minuta po minucie w sesji `data` (z tikow kolektora); puste, gdy konto nie mialo wtedy pozycji."""
    d0 = datetime.datetime.fromisoformat(data + 'T09:00:00').replace(tzinfo=TZ).timestamp(); d1 = d0 + 8 * 3600 + 5 * 60
    now = time.time(); end = min(d1, now)
    cash0, hold0 = _stan_na(c, pid, d0 - 1)
    trades = c.execute('select * from trades where portfolio_id=? and ts>? and ts<=? order by ts', (pid, d0, d1)).fetchall()
    moves = c.execute('select ts, amount from cash_moves where portfolio_id=? and ts>? and ts<=? order by ts', (pid, d0, d1)).fetchall(); mi = 0
    isins = set(hold0) | {t['isin'] for t in trades}
    if not isins: return []
    pr = {}
    prev = {i: (c.execute('select close from quotes where isin=? and date<? order by date desc limit 1', (i, data)).fetchone() or {'close': None})['close'] for i in isins}
    try:
        ic = sqlite3.connect(f'file:{IDB}?mode=ro', uri=True, timeout=10)
        try:
            for isin in isins: pr[isin] = ic.execute('select ts, last from ticks where isin=? and ts>=? and ts<=? and last is not null order by ts', (isin, d0 - 600, d1)).fetchall()
        finally: ic.close()
    except Exception:
        return []
    out = []; step = 60; t = d0
    idx = {i: 0 for i in isins}; lastp = dict(prev)
    cash = cash0; hold = dict(hold0); ti = 0
    while t <= end:
        while mi < len(moves) and moves[mi]['ts'] <= t: cash += moves[mi]['amount']; mi += 1
        while ti < len(trades) and trades[ti]['ts'] <= t:
            tr = trades[ti]; ti += 1
            cash += (-1 if tr['side'] in ('buy', 'cover') else 1) * tr['qty'] * tr['price'] - tr['fee']
            hold[tr['isin']] = hold.get(tr['isin'], 0) + (tr['qty'] if tr['side'] in ('buy', 'cover') else -tr['qty'])
        v = cash
        for isin, q in hold.items():
            if not q: continue
            arr = pr.get(isin, []); k = idx[isin]
            while k < len(arr) and arr[k][0] <= t: lastp[isin] = arr[k][1]; k += 1
            idx[isin] = k; v += q * (lastp.get(isin) or 0)
        if any(hold.values()) or out: out.append({'t': datetime.datetime.fromtimestamp(t, TZ).strftime('%H:%M'), 'y': round(v, 2)})
        t += step
    return out if len(out) > 1 else []


def _szczegoly(c, pid):
    p = c.execute('select * from portfolios where id=?', (pid,)).fetchone()
    if not p: raise HTTPException(404, 'brak konta')
    ses = _sesja(c); d0 = datetime.datetime.fromisoformat(ses['data'] + 'T00:00:00').replace(tzinfo=TZ).timestamp()
    pp, cash, pos, trades = portfel.state(c, pid, sync=False)
    names = {r['isin']: r for r in c.execute('select isin, name, ticker from companies')}
    opis = (c.execute('select opis from ai_portfele where pid=?', (pid,)).fetchone() or {'opis': ''})['opis']
    spec = {}
    try: spec = json.loads((c.execute('select spec from ai_portfele where pid=?', (pid,)).fetchone() or {'spec': '{}'})['spec'])
    except Exception: pass
    # stan na poczatek dnia (do zmiany dziennej)
    cash_s, hold_s = _stan_na(c, pid, d0 - 1); flows = sum(r['amount'] for r in c.execute("select amount from cash_moves where portfolio_id=? and ts>? and kind in ('deposit','withdraw')", (pid, d0)))
    stops = {}
    for o in c.execute("select * from orders where portfolio_id=? and status='open' and type='stop' and side='sell'", (pid,)): stops[o['isin']] = o
    poz = []; mv = 0.0; start_eq = cash_s; day_pl = 0.0
    today_tr = [t for t in trades if t['ts'] > d0 and t['side'] in ('buy', 'sell')]
    for isin, d in pos.items():
        q0 = hold_s.get(isin, 0)
        prevc = (c.execute('select close from quotes where isin=? and date<? order by date desc limit 1', (isin, ses['data'])).fetchone() or {'close': None})['close']
        start_eq += q0 * (prevc or 0)
        if d['qty'] <= 0 and not q0: continue
        price, pts, src = _kurs(c, isin)
        # dzien: ilosc z rana * (kurs - zamkniecie wczoraj) + transakcje dzisiejsze * (kurs - cena transakcji) / sprzedaz * (cena - zamkniecie wczoraj)
        sold0 = sum(t['qty'] for t in today_tr if t['isin'] == isin and t['side'] == 'sell')   # sprzedane sztuki liczymy po cenie sprzedazy, nie drugi raz po kursie
        dz = max(0, q0 - sold0) * ((price or 0) - (prevc or 0)) if prevc and price else 0.0
        for t in today_tr:
            if t['isin'] != isin or not price: continue
            dz += t['qty'] * (price - t['price']) if t['side'] == 'buy' else t['qty'] * (t['price'] - (prevc or t['price']))
        day_pl += dz
        if d['qty'] <= 0: continue
        val = d['qty'] * (price or 0); mv += val; avg = d['cost'] / d['qty']
        st = stops.get(isin)
        poz.append({'isin': isin, 'ticker': names[isin]['ticker'], 'name': (names[isin]['name'] or '').replace(' SPÓŁKA AKCYJNA', '').replace(' S.A.', ''), 'qty': d['qty'], 'avg': round(avg, 4), 'kurs': price, 'kurs_ts': pts, 'zrodlo': src,
                    'zm_dnia_pct': round((price / prevc - 1) * 100, 2) if prevc and price else None, 'dzien_zl': round(dz, 2), 'wartosc': round(val, 2), 'wynik_zl': round(val - d['cost'], 2),
                    'wynik_pct': round((val / d['cost'] - 1) * 100, 2) if d['cost'] else None, 'stop': st['trigger_price'] if st else None,
                    'do_stopa_pct': round((st['trigger_price'] / price - 1) * 100, 2) if st and price else None})
    total = cash + mv
    for x in poz: x['udzial_pct'] = round(x['wartosc'] / total * 100, 1) if total else None
    poz.sort(key=lambda x: -x['wartosc'])
    depo = sum(r['amount'] for r in c.execute("select amount from cash_moves where portfolio_id=? and kind in ('deposit','withdraw')", (pid,)))
    base = start_eq + flows
    daily = _krzywa_dzienna(c, pid, p)
    eq = [x['y'] for x in daily]; pk = 0; mdd = 0.0
    for v in eq + [total]:
        pk = max(pk, v); mdd = min(mdd, v / pk - 1) if pk else mdd
    wig = []; t0d = datetime.date.fromtimestamp(p['created_at']).isoformat()
    w0 = c.execute("select date, close from index_quotes where name='WIG' and date>=? order by date", (t0d,)).fetchall()
    tk0 = _wig_tick(p['created_at']); tk1 = _wig_tick(); live = tk1 and datetime.date.fromtimestamp(tk1[0]).isoformat() == ses['data'] and ses['otwarta']
    wig_base = tk0[1] if tk0 and datetime.date.fromtimestamp(tk0[0]).isoformat() == t0d else (w0[0]['close'] if w0 else None)   # baza: WIG w chwili startu konta (tik), w razie braku zamkniecie
    if wig_base and depo:
        wig = [{'x': r['date'], 'y': round(r['close'] / wig_base * depo, 2)} for r in w0]
        if live and not any(x['x'] == ses['data'] for x in wig): wig.append({'x': ses['data'], 'y': round(tk1[1] / wig_base * depo, 2)})
    wig_now = None
    try:
        wl = tk1[1] if live else c.execute("select close from index_quotes where name='WIG' order by date desc limit 1").fetchone()['close']
        wig_now = round((wl / wig_base - 1) * 100, 2) if wig_base else None
    except Exception: pass
    # zlecenia otwarte
    zl = []
    for o in c.execute("select * from orders where portfolio_id=? and status='open' order by created_at desc", (pid,)):
        zl.append({'id': o['id'], 'ticker': names.get(o['isin'], {'ticker': o['isin']})['ticker'], 'strona': 'Sprzedaż' if o['side'] == 'sell' else 'Kupno', 'typ': {'stop': 'Stop loss', 'trailing': 'Trailing stop', 'take_profit': 'Take profit', 'limit': 'Limit', 'stop_limit': 'Stop-limit', 'market': 'Rynkowe'}.get(o['type'], o['type']),
                   'ilosc': o['qty'], 'cena': o['trigger_price'] or o['limit_price'], 'zrodlo': 'Algorytm' if (o['note'] or '').startswith('Algorytm') or (o['note'] or '').startswith('Stop loss') or (o['note'] or '').startswith('Plan wej') else 'Ręcznie', 'utworzono': datetime.datetime.fromtimestamp(o['created_at'], TZ).strftime('%Y-%m-%d %H:%M'), 'opis': o['note']})
    # protokol zdarzen (transakcje + zlecenia)
    ev = []
    for t in trades:
        if t['side'] == 'split': continue
        ev.append({'ts': t['ts'], 'rodzaj': 'Kupno' if t['side'] == 'buy' else 'Sprzedaż' if t['side'] == 'sell' else t['side'], 'ticker': names.get(t['isin'], {'ticker': t['isin']})['ticker'], 'ilosc': t['qty'], 'cena': t['price'], 'wartosc': round(t['qty'] * t['price'], 2), 'prowizja': round(t['fee'], 2),
                   'opis': t['note'] or ''})
    for o in c.execute("select * from orders where portfolio_id=? order by created_at", (pid,)):
        tk = names.get(o['isin'], {'ticker': o['isin']})['ticker']; typ = {'stop': 'stop loss', 'trailing': 'trailing stop', 'take_profit': 'take profit', 'market': 'rynkowe'}.get(o['type'], o['type'])
        ev.append({'ts': o['created_at'], 'rodzaj': 'Zlecenie złożone', 'ticker': tk, 'ilosc': o['qty'], 'cena': o['trigger_price'] or o['limit_price'], 'opis': f'{typ}: {o["note"] or ""}'.strip()})
        if o['status'] in ('cancelled', 'expired', 'rejected') and o['closed_at']:
            ev.append({'ts': o['closed_at'], 'rodzaj': 'Zlecenie anulowane' if o['status'] != 'rejected' else 'Zlecenie odrzucone', 'ticker': tk, 'ilosc': o['qty'], 'cena': o['trigger_price'] or o['limit_price'], 'opis': f'{typ}: {o["reason"] or ""}'})
        if o['status'] == 'filled' and o['closed_at']:
            ev.append({'ts': o['closed_at'], 'rodzaj': 'Zlecenie wykonane', 'ticker': tk, 'ilosc': o['qty'], 'cena': o['fill_price'], 'opis': f'{typ} wyzwolony'})
    ev.sort(key=lambda e: -e['ts'])
    for e in ev: e['czas'] = datetime.datetime.fromtimestamp(e['ts'], TZ).strftime('%Y-%m-%d %H:%M:%S')
    try:
        import bliznieta; bl = bliznieta.krzywa(c, pid, p, spec, (c.execute('select rebalans_dni from ai_portfele where pid=?', (pid,)).fetchone() or {'rebalans_dni': 21})['rebalans_dni'])
    except Exception as e:
        bl = None
    return {'pid': pid, 'nazwa': p['name'], 'bliznieta': bl, 'budzet': depo, 'opis': opis, 'stop_loss_pct': spec.get('stop_loss_pct'), 'profil': spec.get('profil'), 'strategia_plik': (c.execute('select strategia from ai_portfele where pid=?', (pid,)).fetchone() or {'strategia': None})['strategia'], 'start': datetime.datetime.fromtimestamp(p['created_at'], TZ).strftime('%Y-%m-%d %H:%M'), 'sesja': ses,
            'wartosc': round(total, 2), 'gotowka': round(cash, 2), 'akcje': round(mv, 2), 'dzien_zl': round(total - base, 2) if base else None, 'dzien_pct': round((total / base - 1) * 100, 2) if base else None,
            'wynik_zl': round(total - depo, 2), 'wynik_pct': round((total / depo - 1) * 100, 2) if depo else None, 'wig_od_startu_pct': wig_now, 'max_spadek_pct': round(mdd * 100, 2),
            'prowizje': round(sum(t['fee'] for t in trades if t['side'] != 'split'), 2), 'pozycje': poz, 'zlecenia': zl, 'protokol': ev[:250], 'protokol_pelny': ev, 'krzywa': daily, 'wig': wig, 'krzywa_sesji': _krzywa_sesji(c, pid, ses['data']), 'ts': time.time()}


@router.get('')
def lista():
    c = portfel.conn(); out = []
    for pid in _demo_ids(c):
        d = _szczegoly(c, pid)
        out.append({k: d[k] for k in ('pid', 'nazwa', 'budzet', 'opis', 'sesja', 'wartosc', 'gotowka', 'dzien_zl', 'dzien_pct', 'wynik_zl', 'wynik_pct', 'wig_od_startu_pct', 'stop_loss_pct')} | {'pozycje': len(d['pozycje']), 'zlecenia': len(d['zlecenia']), 'do_decyzji': (c.execute("select count(*) from rekom_sys where pid=? and status='open'", (pid,)).fetchone()[0] if c.execute("select 1 from sqlite_master where name='rekom_sys'").fetchone() else 0)})
    return sorted(out, key=lambda x: x['budzet'])


@router.get('/{pid}')
def szczegoly(pid: int):
    c = portfel.conn()
    if pid not in _demo_ids(c): raise HTTPException(404, 'to nie jest konto demo')
    return _szczegoly(c, pid)


def _petla_stopow():
    """W sesji, po wykonaniu zlecen rynkowych algorytmu, zaklada stopy na cala pozycje (jak 'zlecenia powiazane' u maklera)."""
    import threading
    while True:
        time.sleep(20)
        try:
            if portfel.market_open():
                import ai_portfele
                n = ai_portfele.synchronizuj_stopy()
                if n: print('stopy zsynchronizowane:', n, flush=True)
        except Exception as e: print('stopy:', e, flush=True)

import threading as _t
_t.Thread(target=_petla_stopow, daemon=True).start()


import hashlib, io, csv
from fastapi.responses import Response

def _dziennik(pid):
    """Lancuch skrotow: kazde zdarzenie (transakcja, zlecenie) ma sha256 z poprzedniego skrotu i swojej tresci. Publikacja koncowego skrotu dnia dowodzi, ze historii nie przepisano."""
    d = _szczegoly(portfel.conn(), pid); ev = sorted(d['protokol_pelny'], key=lambda e: e['ts']); h = ''; out = []
    for e in ev:
        h = hashlib.sha256((h + json.dumps([e['czas'], e['rodzaj'], e['ticker'], e['ilosc'], e['cena'], e.get('opis', '')], ensure_ascii=False)).encode()).hexdigest(); out.append((e, h))
    return d, out

@router.get('/{pid}/wyciag.csv')
def wyciag_csv(pid: int):
    d, ch = _dziennik(pid)
    b = io.StringIO(); w = csv.writer(b, delimiter=';'); w.writerow(['czas', 'zdarzenie', 'instrument', 'ilosc', 'cena', 'wartosc', 'prowizja', 'opis', 'skrot_lancucha'])
    for e, h in ch: w.writerow([e['czas'], e['rodzaj'], e['ticker'], e['ilosc'] or '', e['cena'] if e['cena'] is not None else '', e.get('wartosc') or '', e.get('prowizja') or '', e.get('opis', ''), h])
    return Response('\ufeff' + b.getvalue(), media_type='text/csv; charset=utf-8', headers={'Content-Disposition': f'attachment; filename=wyciag-{pid}.csv'})

@router.get('/{pid}/skrot')
def skrot(pid: int):
    d, ch = _dziennik(pid)
    return {'pid': pid, 'zdarzen': len(ch), 'skrot': ch[-1][1] if ch else None, 'czas': time.strftime('%Y-%m-%d %H:%M:%S')}


SKR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'skroty')

def zapisz_skroty(data=None):
    """Raz dziennie po sesji: skrot lancucha zdarzen kazdego konta + skrot calego dnia powiazany z poprzednim dniem. Plik tylko dopisywany; opublikowanie skrotu na zewnatrz (po zgodzie) dowodzi, ze historii nie przepisano."""
    os.makedirs(SKR, exist_ok=True); data = data or datetime.datetime.now(TZ).strftime('%Y-%m-%d'); f = os.path.join(SKR, data + '.json')
    if os.path.exists(f): return json.load(open(f))
    prev = sorted(x for x in os.listdir(SKR) if x.endswith('.json') and x[:10] < data); poprz = json.load(open(os.path.join(SKR, prev[-1])))['skrot_dnia'] if prev else ''
    konta = []
    for a in lista():
        d, ch = _dziennik(a['pid']); konta.append({'pid': a['pid'], 'nazwa': a['nazwa'], 'zdarzen': len(ch), 'skrot': ch[-1][1] if ch else None, 'wartosc': a['wartosc']})
    sk = hashlib.sha256((poprz + json.dumps(konta, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()
    out = {'data': data, 'wygenerowano': time.strftime('%Y-%m-%d %H:%M:%S'), 'poprzedni': poprz, 'konta': konta, 'skrot_dnia': sk}
    json.dump(out, open(f, 'w'), ensure_ascii=False, indent=1); return out

@router.get('/skroty/dzien')
def skroty_dzien(data: str = ''):
    if data and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', data): raise HTTPException(400, 'data RRRR-MM-DD')
    dzis = datetime.datetime.now(TZ).strftime('%Y-%m-%d')
    if data and data != dzis: raise HTTPException(400, 'skrot mozna utworzyc tylko dla dzisiejszej daty (audyt bezp. 11.12)')
    return zapisz_skroty(data or None)

def _petla_skrotu():
    while True:
        time.sleep(120)
        try:
            if datetime.datetime.now(TZ).strftime('%H:%M') >= '17:10' and datetime.datetime.now(TZ).weekday() < 5: zapisz_skroty()
        except Exception as e: print('skroty:', e, flush=True)
import threading as _t2
_t2.Thread(target=_petla_skrotu, daemon=True).start()

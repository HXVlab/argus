"""Wirtualny portfel (symulator): wplaty, kupno/sprzedaz po kursach z bazy, dziennik decyzji, krzywa wartosci."""
import os, sys, time, sqlite3, datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'src'))
DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/portfel')
MAINT = 30.0   # poziom utrzymania zabezpieczenia krotkich pozycji (% wartosci), ponizej wymuszone pokrycie
FEE_PCT, FEE_MIN = 0.39, 5.0   # domyslnie 0,39% min 5 zl (typowa prowizja domu maklerskiego online)

def conn():
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row
    c.executescript('''
    create table if not exists portfolios(id integer primary key, name text, created_at real, fee_pct real, fee_min real);
    create table if not exists cash_moves(id integer primary key, portfolio_id integer, ts real, amount real, kind text, note text);
    create table if not exists orders(id integer primary key, portfolio_id integer, created_at real, isin text, side text, type text, qty integer, limit_price real, trigger_price real, trail_pct real, hwm real, triggered integer default 0, valid text, grp integer, status text, note text, closed_at real, fill_price real, reason text);
    create table if not exists trades(id integer primary key, portfolio_id integer, ts real, isin text, side text, qty integer, price real, fee real, price_src text, note text);
    ''')
    cols = {r[1] for r in c.execute('pragma table_info(portfolios)')}
    if 'borrow_pct' not in cols: c.execute('alter table portfolios add column borrow_pct real default 6.0')
    if 'margin_pct' not in cols: c.execute('alter table portfolios add column margin_pct real default 50.0')
    c.commit()
    return c

def last_price(c, isin, side=None):
    """Kurs: najswiezsze z trzech zrodel (tik z kolektora, odczyt GPW, zamkniecie sesji); kupno po ofercie sprzedazy, sprzedaz po ofercie kupna."""
    s = c.execute('select taken_at, last, bid, ask from snapshots where isin=? order by taken_at desc limit 1', (isin,)).fetchone()
    q = c.execute('select date, close from quotes where isin=? order by date desc limit 1', (isin,)).fetchone()
    it = intra_last(isin)
    cand = []
    if it and it[1]: cand.append((it[0], (it[3] if side == 'buy' else it[1] if side == 'last' else it[2]) or it[1], 'tik ' + datetime.datetime.fromtimestamp(it[0]).strftime('%Y-%m-%d %H:%M')))
    if s and s['last']: cand.append((s['taken_at'], (s['ask'] if side == 'buy' else s['last'] if side == 'last' else s['bid']) or s['last'], 'odczyt GPW ' + datetime.datetime.fromtimestamp(s['taken_at']).strftime('%Y-%m-%d %H:%M')))
    if q and q['close']:
        t = datetime.datetime.fromisoformat(q['date'] + ' 17:30').timestamp()
        cand.append((t, q['close'], 'zamknięcie ' + q['date']))
    if not cand: return None, None
    t, p, src = max(cand, key=lambda x: x[0])
    return float(p), src

def refresh(isin):
    it = intra_last(isin)
    if it and time.time() - it[0] < 120: return   # swiezy tik z kolektora minutowego
    """Odswieza odczyt notowania spolki z GPW (max raz na 60 s)."""
    c = conn(); s = c.execute('select max(taken_at) t from snapshots where isin=?', (isin,)).fetchone()
    if s['t'] and time.time() - s['t'] < 60: return
    try:
        import spolki
        spolki.snap(c, isin)
    except Exception: pass

def state(c, pid, sync=True):
    if sync: sync_corp(c, pid); sync_borrow(c, pid)
    p = c.execute('select * from portfolios where id=?', (pid,)).fetchone()
    if not p: raise HTTPException(404, 'brak portfela')
    cash = sum(r['amount'] for r in c.execute('select amount from cash_moves where portfolio_id=?', (pid,)))
    pos = {}
    trades = c.execute('select * from trades where portfolio_id=? order by ts', (pid,)).fetchall()
    for t in trades:
        d = pos.setdefault(t['isin'], {'qty': 0, 'cost': 0.0, 'short': 0, 'sproc': 0.0})
        if t['side'] == 'split': d['qty'] += t['qty']; continue
        if t['side'] == 'short': d['short'] += t['qty']; d['sproc'] += t['qty'] * t['price']; cash += t['qty'] * t['price'] - t['fee']; continue
        if t['side'] == 'cover':
            avg = d['sproc'] / d['short'] if d['short'] else 0; d['short'] -= t['qty']; d['sproc'] -= avg * t['qty']; cash -= t['qty'] * t['price'] + t['fee']; continue
        cash += (-1 if t['side'] == 'buy' else 1) * t['qty'] * t['price'] - t['fee']
        if t['side'] == 'buy': d['qty'] += t['qty']; d['cost'] += t['qty'] * t['price'] + t['fee']
        else:
            avg = d['cost'] / d['qty'] if d['qty'] else 0; d['qty'] -= t['qty']; d['cost'] -= avg * t['qty']
    return p, cash, pos, trades

def held_at(c, pid, isin, ts):
    q = 0
    for t in c.execute('select side, qty from trades where portfolio_id=? and isin=? and ts<? order by ts', (pid, isin, ts)): q += t['qty'] if t['side'] in ('buy', 'split', 'cover') else -t['qty']   # krotka pozycja = ujemna
    return q

def sync_corp(c, pid):
    """Dywidendy (kasa netto po 19% w dniu ex-dividend) i splity/scalenia (zmiana liczby akcji) dla pozycji portfela, wykryte z notowan (panel.corp_events)."""
    try:
        import numpy as np
        from panel import corp_events
    except Exception: return
    first = c.execute('select isin, min(ts) t from trades where portfolio_id=? and side in (\'buy\',\'sell\',\'short\',\'cover\') group by isin', (pid,)).fetchall()
    for r in first:
        d0 = datetime.date.fromtimestamp(r['t']).isoformat()
        rows = c.execute('select date, close, change_pct from quotes where isin=? and date>=(select coalesce(max(date), \'0\') from quotes where isin=? and date<?) order by date', (r['isin'], r['isin'], d0)).fetchall()
        if len(rows) < 2: continue
        cl = np.array([x['close'] for x in rows], float); ch = np.array([x['change_pct'] if x['change_pct'] is not None else np.nan for x in rows], float)
        _, ev = corp_events(None, cl, ch)
        for t, kind, val in ev:
            day = rows[t]['date']
            if day <= d0: continue
            ts = datetime.datetime.fromisoformat(day + 'T08:00:00').timestamp(); key = f"{kind}:{r['isin']}:{day}"
            if c.execute('select 1 from cash_moves where portfolio_id=? and note=?', (pid, key)).fetchone(): continue
            q = held_at(c, pid, r['isin'], ts)
            if kind == 'dyw':
                c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, ts, round(q * float(val) * 0.81, 2) if q > 0 else round(q * float(val), 2), 'dividend' if q >= 0 else 'short_dividend', key))   # krotka pozycja oddaje pelna dywidende
            elif q > 0:
                delta = int(round(q / float(val))) - q
                c.execute('insert into trades(portfolio_id, ts, isin, side, qty, price, fee, price_src, note) values(?,?,?,?,?,?,?,?,?)', (pid, ts, r['isin'], 'split', delta, 0, 0, 'zdarzenie', 'split/scalenie x%.4f' % (1 / float(val))))
                c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, ts, 0, 'marker', key))
                k = 1 / float(val)    # otwarte zlecenia spolki: ilosc x k, ceny / k (stop sprzed splitu nie moze sprzedac po nowej cenie)
                for o in c.execute("select id, qty, limit_price, trigger_price, hwm from orders where portfolio_id=? and isin=? and status='open'", (pid, r['isin'])).fetchall():
                    c.execute('update orders set qty=?, limit_price=?, trigger_price=?, hwm=? where id=?', (max(1, int(round(o['qty'] * k))), None if o['limit_price'] is None else round(o['limit_price'] / k, 4), None if o['trigger_price'] is None else round(o['trigger_price'] / k, 4), None if o['hwm'] is None else o['hwm'] / k, o['id']))
            else: c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, ts, 0, 'marker', key))
    c.commit()

def sync_borrow(c, pid):
    """Koszt pozyczki akcji pod krotka sprzedaz: stopa roczna (borrow_pct) od wartosci pozycji, naliczana za kazdy dzien kalendarzowy miedzy sesjami."""
    p = c.execute('select borrow_pct from portfolios where id=?', (pid,)).fetchone(); rate = (p['borrow_pct'] if p and p['borrow_pct'] is not None else 6.0) / 100
    for r in c.execute("select isin, min(ts) t from trades where portfolio_id=? and side='short' group by isin", (pid,)).fetchall():
        d0 = datetime.date.fromtimestamp(r['t']).isoformat(); prev = None
        for q in c.execute('select date, close from quotes where isin=? and date>=? order by date', (r['isin'], d0)).fetchall():
            if prev is not None:
                key = f"borrow:{r['isin']}:{q['date']}"
                if not c.execute('select 1 from cash_moves where portfolio_id=? and note=?', (pid, key)).fetchone():
                    ts = datetime.datetime.fromisoformat(prev['date'] + 'T23:59:59').timestamp(); sh = -min(0, held_at(c, pid, r['isin'], ts))
                    days = (datetime.date.fromisoformat(q['date']) - datetime.date.fromisoformat(prev['date'])).days
                    c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, datetime.datetime.fromisoformat(q['date'] + 'T08:00:00').timestamp(), -round(sh * prev['close'] * rate * days / 365, 2), 'borrow' if sh else 'marker', key))
            prev = q
    c.commit()

def tax_report(c, pid):
    """Podatek 19% (PIT-38): FIFO, prowizje w koszcie, netowanie w roku, straty do przeniesienia 5 lat (do 50% straty rocznie). Dywidendy: 19% pobrane u zrodla (juz w gotowce)."""
    lots = {}; real = {}; slots = {}
    for t in c.execute('select * from trades where portfolio_id=? order by ts', (pid,)):
        L = lots.setdefault(t['isin'], [])
        if t['side'] == 'short': slots.setdefault(t['isin'], []).append([t['qty'], (t['qty'] * t['price'] - t['fee']) / t['qty']]); continue
        if t['side'] == 'cover':
            SL = slots.setdefault(t['isin'], []); need = t['qty']; got = 0.0
            while need > 1e-9 and SL:
                take = min(need, SL[0][0]); got += take * SL[0][1]; SL[0][0] -= take; need -= take
                if SL[0][0] <= 1e-9: SL.pop(0)
            y = datetime.datetime.fromtimestamp(t['ts']).year; real[y] = real.get(y, 0.0) + got - (t['qty'] * t['price'] + t['fee']); continue
        if t['side'] == 'buy': L.append([t['qty'], (t['qty'] * t['price'] + t['fee']) / t['qty']])
        elif t['side'] == 'split':
            q = sum(l[0] for l in L); 
            if q: k = (q + t['qty']) / q; [l.__setitem__(0, l[0] * k) or l.__setitem__(1, l[1] / k) for l in L]
        else:
            need = t['qty']; proceeds = t['qty'] * t['price'] - t['fee']; cost = 0.0
            while need > 1e-9 and L:
                take = min(need, L[0][0]); cost += take * L[0][1]; L[0][0] -= take; need -= take
                if L[0][0] <= 1e-9: L.pop(0)
            y = datetime.datetime.fromtimestamp(t['ts']).year; real[y] = real.get(y, 0.0) + proceeds - cost
    out = []; losses = []   # [rok, pozostalo, oryginal]
    for y in sorted(real):
        net = real[y]; ded = 0.0
        if net > 0:
            for l in losses:
                if y - l[0] <= 5 and l[1] > 0:
                    use = min(l[1], 0.5 * l[2], net - ded)
                    if use > 0: l[1] -= use; ded += use
        else: losses.append([y, -net, -net])
        base = max(0.0, net - ded); out.append({'rok': y, 'wynik_zrealizowany': round(net, 2), 'odliczone_straty': round(ded, 2), 'podstawa': round(base, 2), 'podatek': round(base * 0.19, 2)})
    unreal = 0.0
    for isin, L in lots.items():
        q = sum(l[0] for l in L)
        if q > 0:
            px, _ = last_price(c, isin, 'sell'); unreal += q * (px or 0) - sum(l[0] * l[1] for l in L)
    for isin, SL in slots.items():
        q = sum(l[0] for l in SL)
        if q > 0:
            px, _ = last_price(c, isin, 'buy'); unreal += sum(l[0] * l[1] for l in SL) - q * (px or 0)
    due = sum(o['podatek'] for o in out)
    return {'lata': out, 'niezrealizowany_zysk': round(unreal, 2), 'podatek_gdyby_sprzedac_teraz': round(0.19 * max(0.0, unreal), 2), 'podatek_zrealizowany_lacznie': round(due, 2), 'straty_do_przeniesienia': [{'rok': l[0], 'pozostalo': round(l[1], 2)} for l in losses if l[1] > 0.01]}

def view(pid):
    c = conn(); p, cash, pos, trades = state(c, pid)
    names = {r['isin']: r for r in c.execute('select isin, name, ticker from companies')}
    out = []; mv = 0.0
    for isin, d in pos.items():
        if d['qty'] <= 0: continue
        price, src = last_price(c, isin, 'last'); val = d['qty'] * (price or 0); mv += val    # wycena po ostatnim kursie, jak w zakladce Konta (audyt W11)
        out.append({'isin': isin, 'ticker': names[isin]['ticker'], 'name': names[isin]['name'], 'qty': d['qty'], 'avg': round(d['cost'] / d['qty'], 4), 'price': price, 'src': src, 'value': round(val, 2), 'pnl': round(val - d['cost'], 2), 'pnl_pct': round((val / d['cost'] - 1) * 100, 2) if d['cost'] else None})
    shorts = []; smv = 0.0
    for isin, d in pos.items():
        if d['short'] <= 0: continue
        price, src = last_price(c, isin, 'buy'); val = d['short'] * (price or 0); smv += val; avg = d['sproc'] / d['short']
        shorts.append({'isin': isin, 'ticker': names[isin]['ticker'], 'name': names[isin]['name'], 'qty': d['short'], 'avg': round(avg, 4), 'price': price, 'value': round(val, 2), 'pnl': round(d['sproc'] - val, 2), 'pnl_pct': round((avg / price - 1) * 100, 2) if price else None})
    deposits = sum(r['amount'] for r in c.execute("select amount from cash_moves where portfolio_id=? and kind in ('deposit','withdraw')", (pid,)))
    total = cash + mv - smv
    mpct = p['margin_pct'] if p['margin_pct'] is not None else 50.0
    margin = {'short_value': round(smv, 2), 'equity': round(total, 2), 'wymagane': round(smv * mpct / 100, 2), 'utrzymanie': round(smv * MAINT / 100, 2), 'wolne_zabezpieczenie': round(total - smv * mpct / 100, 2), 'borrow_pct': p['borrow_pct'] if p['borrow_pct'] is not None else 6.0, 'margin_pct': mpct, 'koszt_pozyczki': round(-sum(r['amount'] for r in c.execute("select amount from cash_moves where portfolio_id=? and kind='borrow'", (pid,))), 2)}
    log = []
    for t in reversed([x for x in trades if x['side'] != 'split']):
        pr, _ = last_price(c, t['isin'], 'sell')
        log.append({'id': t['id'], 'at': datetime.datetime.fromtimestamp(t['ts']).strftime('%Y-%m-%d %H:%M'), 'ticker': names[t['isin']]['ticker'], 'isin': t['isin'], 'side': t['side'], 'qty': t['qty'], 'price': t['price'], 'fee': round(t['fee'], 2), 'src': t['price_src'], 'note': t['note'],
                    'now': pr, 'since_pct': round((pr / t['price'] - 1) * 100 * (1 if t['side'] in ('buy', 'cover') else -1), 2) if pr else None})
    # krzywa wartosci po sesjach
    curve = []
    if trades or True:
        t0 = datetime.date.fromtimestamp(p['created_at']).isoformat()
        dates = [r['date'] for r in c.execute('select distinct date from quotes where date>=? order by date', (t0,))]
        for dt in dates:
            end = datetime.datetime.fromisoformat(dt + 'T23:59:59').timestamp(); cs = sum(r['amount'] for r in c.execute('select amount from cash_moves where portfolio_id=? and ts<=?', (pid, end))); hold = {}
            for t in trades:
                if t['ts'] > end: break
                if t['side'] != 'split': cs += (-1 if t['side'] in ('buy', 'cover') else 1) * t['qty'] * t['price'] - t['fee']
                hold[t['isin']] = hold.get(t['isin'], 0) + (t['qty'] if t['side'] in ('buy', 'split', 'cover') else -t['qty'])
            v = cs
            for isin, q in hold.items():
                if q:
                    r = c.execute('select close from quotes where isin=? and date<=? order by date desc limit 1', (isin, dt)).fetchone(); v += q * (r['close'] if r else 0)
            curve.append({'x': dt, 'y': round(v, 2)})
    tx = tax_report(c, pid); eq = [x['y'] for x in curve]; mdd = 0.0; pk = 0
    for v in eq: pk = max(pk, v); mdd = min(mdd, v / pk - 1) if pk else mdd
    rr = [eq[i] / eq[i - 1] - 1 for i in range(1, len(eq)) if eq[i - 1]]; sd = (sum((x - sum(rr) / len(rr)) ** 2 for x in rr) / len(rr)) ** .5 if len(rr) > 1 else None
    div_net = sum(r['amount'] for r in c.execute("select amount from cash_moves where portfolio_id=? and kind='dividend'", (pid,)))
    bench = []
    try:
        w0 = c.execute("select date, close from index_quotes where name='WIG' and date>=? order by date", (datetime.date.fromtimestamp(p['created_at']).isoformat(),)).fetchall()
        if w0 and deposits: bench = [{'x': r['date'], 'y': round(r['close'] / w0[0]['close'] * deposits, 2)} for r in w0]
    except Exception: pass
    return {'tax': tx, 'result_after_tax': round(total - deposits - tx['podatek_zrealizowany_lacznie'] - tx['podatek_gdyby_sprzedac_teraz'], 2), 'dividends_net': round(div_net, 2), 'stats': {'max_drawdown_pct': round(mdd * 100, 2), 'daily_vol_pct': None if sd is None else round(sd * 100, 2), 'trades': len([x for x in trades if x['side'] != 'split'])}, 'bench': bench, 'id': pid, 'name': p['name'], 'created': datetime.datetime.fromtimestamp(p['created_at']).strftime('%Y-%m-%d'), 'fee_pct': p['fee_pct'], 'fee_min': p['fee_min'], 'cash': round(cash, 2), 'market_value': round(mv, 2), 'shorts': shorts, 'margin': margin, 'total': round(total, 2), 'deposited': round(deposits, 2),
            'result': round(total - deposits, 2), 'result_pct': round((total / deposits - 1) * 100, 2) if deposits else None, 'orders': [dict(r, ticker=(names.get(r['isin']) or {'ticker': r['isin']})['ticker']) for r in c.execute('select * from orders where portfolio_id=? order by id desc limit 60', (pid,))], 'cash_free': round(cash - reserved(c, pid)[0], 2), 'market_open': market_open(), 'positions': sorted(out, key=lambda x: -x['value']), 'trades': log, 'curve': curve}


import threading
from zoneinfo import ZoneInfo
TZ = ZoneInfo('Europe/Warsaw')
TYPES = {'market': 'Rynkowe (wykonane w sesji po najlepszej cenie)', 'limit': 'Limit', 'stop': 'Stop loss / stop (rynkowe po wyzwoleniu)', 'stop_limit': 'Stop-limit', 'take_profit': 'Take profit', 'trailing': 'Trailing stop', 'oco': 'OCO: stop loss + take profit'}

def _easter(y):
    a = y % 19; b, c = divmod(y, 100); d, e = divmod(b, 4); f = (b + 8) // 25; g = (b - f + 1) // 3; h = (19 * a + b - d - g + 15) % 30; i, k = divmod(c, 4); l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l) // 451
    mo, da = divmod(h + l - 7 * m + 114, 31); return datetime.date(y, mo, da + 1)

def holidays(y):
    e = _easter(y); fixed = [(1, 1), (1, 6), (5, 1), (5, 3), (8, 15), (11, 1), (11, 11), (12, 24), (12, 25), (12, 26), (12, 31)]
    return {datetime.date(y, m, d) for m, d in fixed} | {e - datetime.timedelta(2), e + datetime.timedelta(1), e + datetime.timedelta(60)}

def is_session_day(d): return d.weekday() < 5 and d not in holidays(d.year)

def market_open(now=None):
    n = now or datetime.datetime.now(TZ)
    return is_session_day(n.date()) and datetime.time(9, 0) <= n.time() <= datetime.time(17, 5)

def fee_of(p, value): return max(p['fee_min'], value * p['fee_pct'] / 100)

def reserved(c, pid):
    """Rezerwacje: gotowka pod otwarte zlecenia kupna, akcje pod otwarte zlecenia sprzedazy (grupa OCO liczona raz)."""
    p = c.execute('select * from portfolios where id=?', (pid,)).fetchone(); cash = 0.0; qty = {}; seen = set()
    for o in c.execute("select * from orders where portfolio_id=? and status='open'", (pid,)):
        if o['side'] == 'buy':
            px = o['limit_price'] or o['trigger_price'] or ((snap_prices(c, o['isin'])[2] or 0) * 1.005 if o['type'] == 'market' else 0); v = px * o['qty']; cash += v + fee_of(p, v)
        else:
            key = o['grp'] or -o['id']
            if key in seen: continue
            seen.add(key); qty[o['isin']] = qty.get(o['isin'], 0) + o['qty']
    return cash, qty

def execute(c, pid, isin, side, qty, price, src, note):
    p, cash, pos, _ = state(c, pid); value = price * qty; fee = fee_of(p, value); cur = pos.get(isin, {'qty': 0, 'short': 0})
    if side == 'buy' and cur['short'] > 0: side = 'cover'    # kupno przy otwartym shorcie pokrywa short
    if side == 'cover' and (cur['short'] < qty): return 'za mało akcji do pokrycia shorta'
    if side == 'cover' and value + fee > cash + 1e-9: return 'za mało gotówki'
    if side == 'buy' and value + fee > cash + 1e-9: return 'za mało gotówki'
    if side == 'sell' and cur['qty'] < qty: return 'za mało akcji'
    if side == 'short':
        if cur['qty'] > 0: return 'najpierw sprzedaj posiadane akcje tej spółki'
        mv = sum(d['qty'] * (last_price(c, i, 'sell')[0] or 0) for i, d in pos.items() if d['qty'] > 0); smv = sum(d['short'] * (last_price(c, i, 'buy')[0] or 0) for i, d in pos.items() if d['short'] > 0)
        eq = cash + value - fee + mv - smv - value; req = (smv + value) * (p['margin_pct'] if p['margin_pct'] is not None else 50.0) / 100
        if eq < req: return f'za małe zabezpieczenie: kapitał {eq:.2f} zł, wymagane {req:.2f} zł'
    c.execute('insert into trades(portfolio_id, ts, isin, side, qty, price, fee, price_src, note) values(?,?,?,?,?,?,?,?,?)', (pid, time.time(), isin, side, qty, price, round(fee, 2), src, note[:300]))
    return None

def margin_calls(c):
    """Wymuszone pokrycie shortow, gdy kapital spadnie ponizej poziomu utrzymania (MAINT % wartosci shortow)."""
    n = 0
    for pr in c.execute('select id from portfolios').fetchall():
        pid = pr['id']; p, cash, pos, _ = state(c, pid, sync=False)
        sh = {i: d['short'] for i, d in pos.items() if d['short'] > 0}
        if not sh: continue
        mv = sum(d['qty'] * (last_price(c, i, 'sell')[0] or 0) for i, d in pos.items() if d['qty'] > 0); smv = sum(q * (last_price(c, i, 'buy')[0] or 0) for i, q in sh.items())
        if cash + mv - smv < smv * MAINT / 100:
            for i, q in sh.items():
                px = snap_prices(c, i)[2] or last_price(c, i, 'buy')[0]; e = execute(c, pid, i, 'cover', q, px, 'margin call', 'wymuszone pokrycie: kapitał poniżej poziomu utrzymania'); n += 1 if not e else 0
    c.commit(); return n

IDB = os.path.join(HERE, '..', 'dane', 'intraday.db')
def intra_last(isin):
    """Najnowszy tik z kolektora minutowego: (ts, last, bid, ask) albo None."""
    try:
        ic = sqlite3.connect(IDB, timeout=10)
        try: r = ic.execute('select ts, last, bid, ask from ticks where isin=? order by ts desc limit 1', (isin,)).fetchone()
        finally: ic.close()    # audyt D7: polaczenie nie zostaje otwarte
        return r if r and r[1] else None
    except Exception: return None

def snap_prices(c, isin):
    it = intra_last(isin); s0 = c.execute('select max(taken_at) t from snapshots where isin=?', (isin,)).fetchone()['t']
    if it and (not s0 or it[0] >= s0): return float(it[1]), float(it[2] or it[1]), float(it[3] or it[1])
    s = c.execute('select last, bid, ask from snapshots where isin=? order by taken_at desc limit 1', (isin,)).fetchone()
    if s and s['last']: return float(s['last']), float(s['bid'] or s['last']), float(s['ask'] or s['last'])
    q = c.execute('select close from quotes where isin=? order by date desc limit 1', (isin,)).fetchone()
    return (float(q['close']),) * 3 if q else (None, None, None)

_split_warned_set = set()

def snap_fresh(c, isin):
    """Kurs do WYKONAN: tylko tik z biezacej sesji (dzis, po 9:00, last>0). Zamkniecie z poprzedniego dnia lub stary snapshot nigdy nie wykonuje zlecenia (audyt K1)."""
    it = intra_last(isin)
    if not it or not it[1]: return None
    try: ts = datetime.datetime.fromtimestamp(float(it[0]), TZ)
    except Exception: return None
    if ts.date() != datetime.datetime.now(TZ).date() or ts.time() < datetime.time(9, 0): return None
    pq = c.execute('select close from quotes where isin=? and date<? order by date desc limit 1', (isin, datetime.datetime.now(TZ).date().isoformat())).fetchone()
    if pq and pq['close'] and abs(float(it[1]) / pq['close'] - 1) > 0.35:    # skok > 35% = prawdopodobny split/scalenie jeszcze nie zapisany w notowaniach: nie wykonujemy (audyt W16)
        if isin not in _split_warned_set: _split_warned_set.add(isin); print(f'UWAGA: {isin} kurs {it[1]} vs zamkniecie {pq["close"]}: wykonania wstrzymane do zapisu notowan (split?)', flush=True)
        return None
    return float(it[1]), float(it[2] or it[1]), float(it[3] or it[1])

_ev_lock = threading.Lock()
def evaluate(force=False):
    """Przechodzi po otwartych zleceniach: wygasanie, wyzwalanie, wykonanie. Poza sesja nic nie robi (chyba ze force)."""
    if not (force or market_open()): return 0
    if not force and datetime.datetime.now(TZ).time() > datetime.time(16, 50): return 0   # aukcja zamkniecia 16:50-17:00: bez wykonan po bid/ask (audyt W6)
    with _ev_lock:
        c = conn(); done = 0; now = time.time()
        orders = c.execute("select * from orders where status='open' order by id").fetchall()
        for isin in {o['isin'] for o in orders}: refresh(isin)
        try: done += margin_calls(c)
        except Exception as e: print('margin_calls:', e, flush=True)
        for o in orders:
            cur = c.execute('select status from orders where id=?', (o['id'],)).fetchone()
            if cur['status'] != 'open': continue
            if o['valid'] == 'day' and datetime.datetime.fromtimestamp(o['created_at'], TZ).date() < datetime.datetime.now(TZ).date():
                c.execute("update orders set status='expired', closed_at=?, reason='wygasło po sesji' where id=?", (now, o['id'])); continue
            fr = snap_fresh(c, o['isin'])
            if fr is None: continue      # brak dzisiejszego notowania: zlecenie czeka
            last, bid, ask = fr
            t, side = o['type'], o['side']; fill = None; trig = o['triggered']
            if t == 'trailing':
                hwm = max(o['hwm'] or last, last)
                if hwm != o['hwm']: c.execute('update orders set hwm=? where id=?', (hwm, o['id']))
                if last <= hwm * (1 - o['trail_pct'] / 100): fill = bid
            elif t == 'stop':
                if (side == 'sell' and last <= o['trigger_price']) or (side == 'buy' and last >= o['trigger_price']): fill = bid if side == 'sell' else ask
            elif t == 'stop_limit':
                if not trig and ((side == 'sell' and last <= o['trigger_price']) or (side == 'buy' and last >= o['trigger_price'])):
                    trig = 1; c.execute('update orders set triggered=1 where id=?', (o['id'],))
                if trig and ((side == 'sell' and bid >= o['limit_price']) or (side == 'buy' and ask <= o['limit_price'])): fill = bid if side == 'sell' else ask
            elif t == 'market':   # rynkowe: wykonuje sie w sesji po najlepszej ofercie (kupno po ask, sprzedaz po bid)
                fill = ask if side == 'buy' else bid
            else:  # limit / take_profit
                if side == 'buy' and ask <= o['limit_price']: fill = ask
                if side == 'sell' and bid >= o['limit_price']: fill = bid
            if fill is None: continue
            err = execute_order(c, o, fill)
            if err: c.execute("update orders set status='rejected', closed_at=?, reason=? where id=?", (now, err, o['id']))
            else:
                c.execute("update orders set status='filled', closed_at=?, fill_price=? where id=?", (time.time(), fill, o['id']))
                if o['grp']: c.execute("update orders set status='cancelled', closed_at=?, reason='drugie zlecenie z pary OCO zostało wykonane' where grp=? and id!=? and status='open'", (now, o['grp'], o['id']))
                done += 1
            c.commit()
        c.commit()
        return done

def execute_order(c, o, price):
    # w chwili wykonania zwalniamy rezerwacje tego zlecenia, wiec sprawdzamy stan portfela jak dla zwyklej transakcji
    note = f"[{TYPES[o['type']].split(' (')[0].split(':')[0]}] {o['note'] or ''}".strip()
    return execute(c, o['portfolio_id'], o['isin'], o['side'], o['qty'], price, 'zlecenie #%d' % o['id'], note)

def _loop():
    while True:
        try: evaluate()
        except Exception as e: print('evaluate:', e, flush=True)
        time.sleep(30)
threading.Thread(target=_loop, daemon=True).start()

class Order(BaseModel):
    isin: str; side: str; type: str; qty: int
    limit_price: float | None = None; trigger_price: float | None = None; trail_pct: float | None = None
    stop_price: float | None = None  # dla OCO: poziom stop loss (limit_price = take profit)
    valid: str = 'gtc'; note: str = ''


def _nie_demo(pid):
    """Konta demo zmieniaja sie tylko przez zlecenia w sesji (bilet/rekomendacje/algorytm); natychmiastowe transakcje, wplaty, reset i usuniecie sa zablokowane (wiarygodnosc, audyt)."""
    c = conn(); r = c.execute('select name from portfolios where id=?', (pid,)).fetchone()
    if r and (r['name'] or '').startswith('Konto demo'): raise HTTPException(403, 'konto demo zmienia się tylko przez zlecenia składane w sesji')
class New(BaseModel):
    name: str = 'Portfel testowy'; cash: float = 10000; fee_pct: float = FEE_PCT; fee_min: float = FEE_MIN
class Trade(BaseModel):
    isin: str; side: str; qty: int; note: str = ''
class Money(BaseModel):
    amount: float; note: str = ''

@router.get('')
def list_all():
    c = conn(); return [{'id': r['id'], 'name': r['name']} for r in c.execute('select id, name from portfolios order by id')]

@router.post('')
def create(n: New):
    if n.cash <= 0 or n.cash > 1e9: raise HTTPException(400, 'kwota poza zakresem')
    c = conn(); cur = c.execute('insert into portfolios(name, created_at, fee_pct, fee_min) values(?,?,?,?)', (n.name[:60], time.time(), n.fee_pct, n.fee_min))
    c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (cur.lastrowid, time.time(), n.cash, 'deposit', 'wpłata początkowa')); c.commit(); return view(cur.lastrowid)

@router.get('/{pid}')
def get(pid: int):
    c = conn(); p, cash, pos, tr = state(c, pid)
    for isin, d in pos.items():
        if d['qty'] > 0: refresh(isin)
    return view(pid)

@router.post('/{pid}/trade')
def trade(pid: int, t: Trade):
    _nie_demo(pid)
    if t.side not in ('buy', 'sell', 'short', 'cover') or t.qty <= 0 or t.qty > 1e8: raise HTTPException(400, 'nieprawidłowe zlecenie')
    c = conn(); p, cash, pos, _ = state(c, pid)
    if not c.execute('select 1 from companies where isin=?', (t.isin,)).fetchone(): raise HTTPException(404, 'nie ma takiej spółki')
    refresh(t.isin); price, src = last_price(c, t.isin, 'buy' if t.side in ('buy', 'cover') else 'sell')
    if not price: raise HTTPException(400, 'brak kursu dla tej spółki')
    value = price * t.qty; fee = max(p['fee_min'], value * p['fee_pct'] / 100)
    rc, rq = reserved(c, pid); cur = pos.get(t.isin, {'qty': 0, 'short': 0})
    if t.side == 'buy' and cur['short'] > 0: raise HTTPException(400, 'masz otwarty short tej spółki: użyj „Pokryj short”')
    if t.side == 'cover' and cur['short'] < t.qty: raise HTTPException(400, f'za mało akcji w shorcie: {cur["short"]}')
    if t.side == 'cover' and value + fee > cash - rc + 1e-9: raise HTTPException(400, f'za mało wolnej gotówki: potrzeba {value + fee:.2f} zł')
    if t.side == 'short':
        if t.isin and cur['qty'] > 0: raise HTTPException(400, 'najpierw sprzedaj posiadane akcje tej spółki')
        e = execute(c, pid, t.isin, 'short', t.qty, price, src, t.note)
        if e: raise HTTPException(400, e)
        c.commit(); return view(pid)
    if t.side == 'buy' and value + fee > cash - rc + 1e-9: raise HTTPException(400, f'za mało wolnej gotówki: potrzeba {value + fee:.2f} zł, wolne {cash - rc:.2f} zł')
    if t.side == 'sell' and cur['qty'] - rq.get(t.isin, 0) < t.qty: raise HTTPException(400, 'za mało wolnych akcji (część jest zarezerwowana w zleceniach)')
    c.execute('insert into trades(portfolio_id, ts, isin, side, qty, price, fee, price_src, note) values(?,?,?,?,?,?,?,?,?)', (pid, time.time(), t.isin, t.side, t.qty, price, round(fee, 2), src, t.note[:300])); c.commit()
    return view(pid)

@router.post('/{pid}/cash')
def cash_move(pid: int, m: Money):
    _nie_demo(pid)
    c = conn(); p, cash, _, _ = state(c, pid)
    if m.amount == 0 or abs(m.amount) > 1e9: raise HTTPException(400, 'nieprawidłowa kwota')
    if m.amount < 0 and -m.amount > cash: raise HTTPException(400, 'za mało gotówki do wypłaty')
    c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, time.time(), m.amount, 'deposit' if m.amount > 0 else 'withdraw', m.note[:100])); c.commit(); return view(pid)

@router.get('/{pid}/quote/{isin}')
def quote(pid: int, isin: str, side: str = 'buy'):
    refresh(isin); c = conn(); price, src = last_price(c, isin, side); return {'price': price, 'src': src}

@router.get('/{pid}/orders')
def orders(pid: int):
    c = conn(); return [dict(r) for r in c.execute('select * from orders where portfolio_id=? order by id desc limit 100', (pid,))]

@router.post('/{pid}/order')
def place(pid: int, o: Order):
    c = conn(); p, cash, pos, _ = state(c, pid)
    if o.type not in TYPES: raise HTTPException(400, 'nieznany typ zlecenia')
    if o.side not in ('buy', 'sell') or o.qty <= 0 or o.qty > 1e8: raise HTTPException(400, 'nieprawidłowe zlecenie')
    if o.valid not in ('day', 'gtc'): raise HTTPException(400, 'ważność: day lub gtc')
    if not c.execute('select 1 from companies where isin=?', (o.isin,)).fetchone(): raise HTTPException(404, 'nie ma takiej spółki')
    last, bid, ask = snap_prices(c, o.isin)
    if last is None: raise HTTPException(400, 'brak kursu dla tej spółki')
    t = o.type
    if t in ('oco', 'take_profit', 'trailing', 'stop') and o.side == 'buy' and t != 'stop': raise HTTPException(400, 'ten typ zlecenia jest tylko dla sprzedaży')
    def need(v, name):
        if not v or v <= 0: raise HTTPException(400, f'podaj {name}')
    if t == 'limit': need(o.limit_price, 'cenę limitu')
    if t == 'take_profit':
        need(o.limit_price, 'cenę take profit')
        if o.limit_price <= last: raise HTTPException(400, f'take profit musi być powyżej kursu ({last:.2f})')
    if t == 'stop':
        need(o.trigger_price, 'cenę wyzwolenia')
        if o.side == 'sell' and o.trigger_price >= last: raise HTTPException(400, f'stop loss musi być poniżej kursu ({last:.2f})')
        if o.side == 'buy' and o.trigger_price <= last: raise HTTPException(400, f'stop kupna musi być powyżej kursu ({last:.2f})')
    if t == 'stop_limit':
        need(o.trigger_price, 'cenę wyzwolenia'); need(o.limit_price, 'cenę limitu')
        if o.side == 'sell' and o.trigger_price >= last: raise HTTPException(400, f'wyzwolenie musi być poniżej kursu ({last:.2f})')
        if o.side == 'buy' and o.trigger_price <= last: raise HTTPException(400, f'wyzwolenie musi być powyżej kursu ({last:.2f})')
    if t == 'trailing':
        if not o.trail_pct or not (0.1 <= o.trail_pct <= 50): raise HTTPException(400, 'odstęp trailing stop: 0,1–50%')
    if t == 'oco':
        need(o.limit_price, 'cenę take profit'); need(o.stop_price, 'cenę stop loss')
        if o.limit_price <= last or o.stop_price >= last: raise HTTPException(400, f'take profit musi być powyżej kursu, a stop loss poniżej ({last:.2f})')
    # rezerwacje
    rc, rq = reserved(c, pid); free_cash = cash - rc; free_qty = pos.get(o.isin, {'qty': 0})['qty'] - rq.get(o.isin, 0)
    if o.side == 'buy':
        px = o.limit_price or o.trigger_price or ask; v = px * o.qty; need_c = v + fee_of(p, v)
        if need_c > free_cash + 1e-9: raise HTTPException(400, f'za mało wolnej gotówki: potrzeba {need_c:.2f} zł, wolne {free_cash:.2f} zł')
    elif o.qty > free_qty and t in ('market', 'limit', 'take_profit'):    # akcje zablokowane pod stopem: tak jak u maklera zdejmujemy stop, a po wykonaniu system zalozy go na reszte
        c.execute("update orders set status='cancelled', closed_at=?, reason='zdjety przy sprzedazy pozycji' where portfolio_id=? and isin=? and status='open' and type in ('stop','trailing')", (time.time(), pid, o.isin)); c.commit()
        rc, rq = reserved(c, pid); free_qty = pos.get(o.isin, {'qty': 0})['qty'] - rq.get(o.isin, 0)
        if o.qty > free_qty: raise HTTPException(400, f'za mało wolnych akcji: wolne {free_qty}')
    elif o.qty > free_qty: raise HTTPException(400, f'za mało wolnych akcji: wolne {free_qty} (reszta zarezerwowana w innych zleceniach)')
    now = time.time(); cols = 'portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note'
    def ins(typ, lim, trig, grp):
        return c.execute(f'insert into orders({cols}) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (pid, now, o.isin, o.side, typ, o.qty, lim, trig, o.trail_pct, last if typ == 'trailing' else None, o.valid, grp, 'open', o.note[:300])).lastrowid
    if t == 'oco':
        a = ins('take_profit', o.limit_price, None, None); c.execute('update orders set grp=? where id=?', (a, a)); b = ins('stop', None, o.stop_price, a)
    else: ins(t, o.limit_price, o.trigger_price, None)
    c.commit(); return view(pid)   # wykonanie przez petle silnika (co 30 s), bez blokowania zapytania

@router.post('/{pid}/order/{oid}/cancel')
def cancel(pid: int, oid: int):
    c = conn(); r = c.execute("update orders set status='cancelled', closed_at=?, reason='anulowane przez użytkownika' where id=? and portfolio_id=? and status='open'", (time.time(), oid, pid)); c.commit()
    if not r.rowcount: raise HTTPException(404, 'brak otwartego zlecenia')
    try: c.execute("update plany set status='anulowany', closed_at=? where order_id=? and status='aktywny'", (time.time(), oid)); c.commit()
    except Exception: pass
    return view(pid)

@router.post('/evaluate')
def evaluate_now(force: bool = False):
    # force z HTTP ignorowany (audyt bezp. 11.12): wykonania poza sesja tylko z kodu wewnetrznego
    return {'filled': evaluate(False)}


@router.get('/{pid}/podatek')
def podatek(pid: int):
    c = conn(); state(c, pid); return tax_report(c, pid)

@router.post('/{pid}/reset')
def reset(pid: int, n: New):
    _nie_demo(pid)
    c = conn(); state(c, pid, sync=False)
    for t in ('trades', 'orders', 'cash_moves'): c.execute(f'delete from {t} where portfolio_id=?', (pid,))
    c.execute('update portfolios set created_at=?, name=?, fee_pct=?, fee_min=? where id=?', (time.time(), n.name[:60], n.fee_pct, n.fee_min, pid))
    c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, time.time(), n.cash, 'deposit', 'wpłata początkowa')); c.commit(); return view(pid)

@router.delete('/{pid}')
def delete(pid: int):
    _nie_demo(pid)
    c = conn(); state(c, pid, sync=False)
    for t in ('trades', 'orders', 'cash_moves'): c.execute(f'delete from {t} where portfolio_id=?', (pid,))
    c.execute('delete from portfolios where id=?', (pid,)); c.commit(); return {'ok': True}

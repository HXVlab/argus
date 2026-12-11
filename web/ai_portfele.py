"""Portfele AI: strategie z laboratorium prowadzone na zywo w wirtualnym portfelu (te same prowizje i silnik co portfele usera).
Rebalans co N sesji wg specyfikacji strategii. Uruchamiane po sesji (cron) lub recznie: python3 ai_portfele.py [--teraz]"""
import os, sys, json, time, math, datetime, copy
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..', 'src'))
import numpy as np
import portfel
from panel import build
from backtest import factor, zscore, DEFAULT
from fastapi import APIRouter
router = APIRouter(prefix='/api')
KAPITAL = 100000.0
STRATEGIE = [('mom_lowvol', 'AI: Momentum + niska zmienność'), ('blisko_maksimum', 'AI: Blisko maksimum 52 tyg.'), ('mom6', 'AI: Momentum 6M'), ('lowvol', 'AI: Niska zmienność')]
# konta demo z roznym budzetem (start 8.12.2026), kazde z inna strategia dopasowana do budzetu i plynnosci
DEMO = [('demo_10k', 'Konto demo 10 tys.', 10000.0), ('demo_100k', 'Konto demo 100 tys.', 100000.0), ('demo_500k', 'Konto demo 500 tys.', 500000.0), ('demo_10k_b', 'Konto demo 10 tys. B', 10000.0), ('demo_100k_b', 'Konto demo 100 tys. B', 100000.0), ('demo_500k_b', 'Konto demo 500 tys. B', 500000.0)]

def tabela(c):
    c.execute('create table if not exists ai_portfele(pid integer primary key, strategia text, spec text, rebalans_dni integer, ostatni_rebalans text, opis text)'); c.commit()

def wybierz(spec, P, kapital=None):
    """Top-N spolek i wagi na OSTATNIA sesje wg specyfikacji (ta sama logika co backtest.run)."""
    if spec.get('zrodlo') == 'radar':    # spolki wybiera Radar (ranking wg profilu), wagi rowne z limitem
        import radar
        d_, rows = radar.licz(spec.get('radar_profil', '100k')); n = int(spec.get('top_n', 10))
        if kapital:    # audyt W9: pomijamy spolki, ktorych jedna akcja kosztuje wiecej niz najmniejsza transza (inaczej konto ma mniej pozycji niz zaklada strategia)
            wmin = min((spec.get('wejscie') or {}).get('wagi') or [1.0]); limit = kapital / n * wmin * 0.95
            rows = [r for r in rows if r.get('kurs') and r['kurs'] <= limit]
        rows = rows[:n]
        return [(r['isin'], 1.0 / len(rows), r['wynik'], r['pozycja']) for r in rows] if rows else []
    sp = copy.deepcopy(DEFAULT); sp.update({k: v for k, v in spec.items() if k != 'universe'}); sp['universe'] = {**DEFAULT['universe'], **spec.get('universe', {})}
    u = sp['universe']; L = P['tr']; T, N = L.shape; t = T - 1
    elig = (factor(P, 'turn', u['avg_days']) >= u['min_turnover_k']) & (P['close'] >= u['min_price']) & ~np.isnan(L)
    elig = elig & (factor(P, 'turn', 10) >= u['min_turnover_k'] * 0.5)    # aktywny obrot takze w ostatnich 10 sesjach (audyt K3: spolka bez obrotu od miesiecy)
    score = np.zeros((T, N)); ok = elig.copy()
    for s in sp['signals']:
        z = zscore(factor(P, s['factor'], s['lb'], s.get('skip', 0)), elig) * s.get('dir', 1) * s.get('w', 1); score = score + np.nan_to_num(z, nan=-9); ok &= ~np.isnan(factor(P, s['factor'], s['lb'], s.get('skip', 0)))
    for fl in sp['filters']:
        v = factor(P, fl['factor'], fl['lb'], fl.get('skip', 0)); ok &= (v > fl['value']) if fl.get('op', '>') == '>' else (v < fl['value'])
    sc = np.where(ok[t], score[t], -np.inf); order = [j for j in np.argsort(-sc) if np.isfinite(sc[j])][:sp['top_n']]
    if not order: return []
    if sp.get('weighting') == 'inv_vol':
        iv = np.array([1.0 / max(1e-4, float(factor(P, 'vol', 60)[t, j])) for j in order]); w = iv / iv.sum()
        for _ in range(10 if len(order) * 0.12 > 1.0 else 0):    # limit wagi 12%: nadwyzke rozdzielamy proporcjonalnie na pozostale (audyt D5)
            ex = np.clip(w - 0.12, 0, None)
            if ex.sum() < 1e-9: break
            w = np.minimum(w, 0.12); room = w < 0.12; w = w + ex.sum() * (w * room) / max(1e-12, (w * room).sum())
    else: w = np.ones(len(order)) / len(order)
    return [(str(P['isins'][j]), float(w[k]), float(sc[j]), k + 1) for k, j in enumerate(order)]


def anuluj_stopy(c, pid, powod):
    """Przed rebalansem zdejmujemy stopy (akcje pod stopem sa zarezerwowane i nie mozna ich sprzedac)."""
    c.execute("update orders set status='cancelled', closed_at=?, reason=? where portfolio_id=? and status='open' and type='stop'", (time.time(), powod, pid)); c.commit()

def ustaw_stopy(c, pid, pct, nazwa):
    """Po rebalansie: stop loss (zlecenie 'stop' sprzedazy) na cala pozycje, pct od sredniego kosztu nabycia. Dziala w sesji (silnik portfela co 30 s)."""
    if not pct: return 0
    p, cash, pos, _ = portfel.state(c, pid); n = 0
    for isin, d in pos.items():
        if d['qty'] <= 0: continue
        import rekom as _rk; trig = _rk.do_ticka(c, isin, d['cost'] / d['qty'] * (1 - pct / 100))
        c.execute("insert into orders(portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (pid, time.time(), isin, 'sell', 'stop', d['qty'], None, trig, None, None, 'gtc', None, 'open', f'Stop loss {pct:g}% od średniego kosztu nabycia')); n += 1
    c.commit(); return n

def zlecenie_rynkowe(c, pid, isin, side, qty, note):
    """Zlecenie rynkowe czekajace na sesje: silnik portfela wykona je w trakcie sesji po najlepszej ofercie (kupno po ask, sprzedaz po bid), jak u maklera."""
    c.execute("insert into orders(portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (pid, time.time(), isin, side, 'market', int(qty), None, None, None, None, 'gtc', None, 'open', note[:300]))


def rebalans(pid, spec, nazwa):
    """Planuje rebalans: sprzedaz pozycji spoza celu i zakupy nowych jako zlecenia rynkowe (wykonane na najblizszej sesji). Zwraca liste zleceń."""
    c = portfel.conn(); P = build(force=True)
    _p, _cash, _pos, _ = portfel.state(c, pid, sync=False); kap = _cash + sum(d['qty'] * (portfel.last_price(c, i, 'last')[0] or 0) for i, d in _pos.items() if d['qty'] > 0)
    cele = wybierz(spec, P, kap if nazwa.startswith('Konto demo') else None)
    if not cele: return 'brak kandydatow'
    if nazwa.startswith('Konto demo'):    # konta demo: plan wejscia z limitami i transzami, bez zakupu po rynku; decyzje o wyjsciu przez rekomendacje
        import rekom
        c.execute("update orders set status='cancelled', closed_at=?, reason='nowy plan' where portfolio_id=? and status='open' and type in ('limit','market') and side='buy'", (time.time(), pid))
        c.execute("update plany set status='zastapiony', closed_at=? where pid=? and status='aktywny'", (time.time(), pid)) if c.execute("select 1 from sqlite_master where name='plany'").fetchone() else None
        we = spec.get('wejscie', {}); return rekom.zaplanuj(c, pid, [(i, w) for i, w, _, _ in cele], dni_transz=we.get('dni_transz', (0, 3)), dni=we.get('dni', 7), wagi=we.get('wagi'), tol=we.get('tolerancja', 0.0))
    anuluj_stopy(c, pid, 'rebalans: stopy zakladane od nowa po wykonaniu zlecen')
    c.execute("update orders set status='cancelled', closed_at=?, reason='nowy rebalans' where portfolio_id=? and status='open' and type='market'", (time.time(), pid))
    p, cash, pos, _ = portfel.state(c, pid)
    px = {}
    for isin in set([x[0] for x in cele]) | {i for i, d in pos.items() if d['qty'] > 0}:
        px[isin] = portfel.snap_prices(c, isin)[1:]     # (bid, ask)
    equity = cash + sum(d['qty'] * (px[i][0] or 0) for i, d in pos.items() if d['qty'] > 0 and i in px)
    cel = {i: w for i, w, _, _ in cele}; info = {i: (s, r) for i, _, s, r in cele}; log = []
    for isin, d in list(pos.items()):    # najpierw sprzedaze (zwalniaja gotowke), potem zakupy; silnik wykonuje zlecenia w kolejnosci zlozenia
        if d['qty'] <= 0 or not px.get(isin, (None,))[0]: continue
        target = int(cel.get(isin, 0) * equity / px[isin][0]) if isin in cel else 0
        if d['qty'] > target * 1.1 or isin not in cel:
            q = d['qty'] - target
            if q > 0: zlecenie_rynkowe(c, pid, isin, 'sell', q, f'Algorytm {nazwa}: rebalans, {"pozycja poza top" if isin not in cel else "nadwyżka"}'); log.append((isin, 'sell', q))
    for isin, w in sorted(cel.items(), key=lambda kv: info[kv[0]][1]):
        ask = px[isin][1]
        if not ask: continue
        have = pos.get(isin, {'qty': 0})['qty']; want = int(0.985 * w * equity / ask); q = want - have   # 1,5% zapasu na ruch ceny i prowizje
        if q > 0 and q * ask > 0.05 * w * equity: zlecenie_rynkowe(c, pid, isin, 'buy', q, f'Algorytm {nazwa}: rebalans, miejsce {info[isin][1]}, score {info[isin][0]:.2f}'); log.append((isin, 'buy', q))
    c.commit(); return log


def synchronizuj_stopy():
    """Dla kont z stop_loss_pct: kazda otwarta pozycja ma stop na cala ilosc (po wykonaniu zlecen zakladamy lub poprawiamy). Wywolywane w sesji co kilkanascie sekund."""
    c = portfel.conn(); tabela(c); n = 0
    for r in c.execute('select * from ai_portfele').fetchall():
        try: spec = json.loads(r['spec'])
        except Exception: continue
        pct = spec.get('stop_loss_pct')
        if not pct: continue
        pid = r['pid']; nazwa = c.execute('select name from portfolios where id=?', (pid,)).fetchone()['name']
        p, cash, pos, _ = portfel.state(c, pid, sync=False)
        have = {}
        for o in c.execute("select * from orders where portfolio_id=? and status='open' and type='stop' and side='sell'", (pid,)): have[o['isin']] = have.get(o['isin'], 0) + o['qty']
        sprzedaz = {}   # otwarte sprzedaze rynkowe (np. decyzja klienta wg rekomendacji): stop NIE jest odtwarzany, bo rezerwowalby akcje i blokowal sprzedaz
        for o in c.execute("select isin, qty from orders where portfolio_id=? and status='open' and type='market' and side='sell'", (pid,)): sprzedaz[o['isin']] = sprzedaz.get(o['isin'], 0) + o['qty']
        for isin, d in pos.items():
            if d['qty'] <= 0 or have.get(isin) == d['qty'] or sprzedaz.get(isin, 0) >= d['qty']: continue
            c.execute("update orders set status='cancelled', closed_at=?, reason='zmiana ilosci pozycji' where portfolio_id=? and isin=? and status='open' and type='stop'", (time.time(), pid, isin))
            trig = round(d['cost'] / d['qty'] * (1 - pct / 100), 2 if d['cost'] / d['qty'] >= 1 else 3)
            c.execute("insert into orders(portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (pid, time.time(), isin, 'sell', 'stop', d['qty'], None, trig, None, None, 'gtc', None, 'open', f'Stop loss {pct:g}% od średniego kosztu nabycia')); n += 1
    c.commit(); return n


def uruchom(teraz=False):
    c = portfel.conn(); tabela(c); P = build(force=True); d = str(P['dates'][-1]); out = []
    import labor
    for nazwa_s, nazwa, kap in [(a, b, KAPITAL) for a, b in STRATEGIE] + DEMO:
        r = c.execute('select * from ai_portfele where strategia=?', (nazwa_s,)).fetchone()
        spec = json.load(open(os.path.join(HERE, '..', 'strategie', nazwa_s + '.json')))
        if r is None:
            cur = c.execute('insert into portfolios(name, created_at, fee_pct, fee_min) values(?,?,?,?)', (nazwa, time.time(), portfel.FEE_PCT, portfel.FEE_MIN)); pid = cur.lastrowid
            c.execute('insert into cash_moves(portfolio_id, ts, amount, kind, note) values(?,?,?,?,?)', (pid, time.time(), kap, 'deposit', 'kapital poczatkowy portfela AI'))
            c.execute('insert into ai_portfele values(?,?,?,?,?,?)', (pid, nazwa_s, json.dumps(spec), int(spec.get('rebalance_days', 21)), None, spec.get('opis', ''))); c.commit(); r = c.execute('select * from ai_portfele where strategia=?', (nazwa_s,)).fetchone()
        due = r['ostatni_rebalans'] is None or teraz or (datetime.date.fromisoformat(d) - datetime.date.fromisoformat(r['ostatni_rebalans'])).days >= r['rebalans_dni'] * 7 / 5
        if due:
            res = rebalans(r['pid'], spec, nazwa); c.execute('update ai_portfele set ostatni_rebalans=? where pid=?', (d, r['pid'])); c.commit(); out.append((nazwa, d, res if isinstance(res, str) else (res if isinstance(res, int) else len(res))))
        else: out.append((nazwa, 'nie dzis', r['ostatni_rebalans']))
    return out

@router.get('/liga')
def liga():
    c = portfel.conn(); tabela(c); ai = {r['pid']: r for r in c.execute('select * from ai_portfele')}; out = []
    for p in c.execute('select id, name from portfolios order by id'):
        v = portfel.view(p['id']); curve = v.get('curve') or []
        if not curve: curve = [{'x': (datetime.date.today() - datetime.timedelta(days=1)).isoformat(), 'y': v.get('deposited')}, {'x': time.strftime('%Y-%m-%d'), 'y': v.get('total')}]
        out.append({'pid': p['id'], 'name': p['name'], 'ai': p['id'] in ai, 'strategia': ai[p['id']]['strategia'] if p['id'] in ai else None, 'opis': ai[p['id']]['opis'] if p['id'] in ai else '', 'rebalans_dni': ai[p['id']]['rebalans_dni'] if p['id'] in ai else None, 'ostatni_rebalans': ai[p['id']]['ostatni_rebalans'] if p['id'] in ai else None,
                    'total': v.get('total'), 'result_pct': v.get('result_pct'), 'result': v.get('result'), 'stats': v.get('stats'), 'pozycje': len([x for x in v.get('positions', []) if x['qty']]), 'sklad': [{'ticker': x['ticker'], 'isin': x['isin'], 'value': x['value'], 'pnl_pct': x['pnl_pct']} for x in sorted(v.get('positions', []), key=lambda x: -x['value']) if x['qty']], 'wplaty': v.get('deposited'), 'curve': curve, 'bench': v.get('bench')})
    return out

if __name__ == '__main__':
    for r in uruchom('--teraz' in sys.argv): print(r)

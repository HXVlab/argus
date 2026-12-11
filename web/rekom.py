"""Plany wejscia + rekom_sys systemu + ocena po fakcie. Uzytkownik decyduje, system proponuje, wszystko z prawdziwymi godzinami."""
import os
import re, time, datetime, json, threading, math
from fastapi import APIRouter, HTTPException
import portfel

router = APIRouter(prefix='/api/rekom')
from zoneinfo import ZoneInfo
TZ = ZoneInfo('Europe/Warsaw')

def tabele(c):
    c.executescript('''
    create table if not exists plany(id integer primary key, pid integer, isin text, created_at real, kwota real, poziom real, transza integer, valid_until text, status text, order_id integer, powod text, closed_at real);
    create table if not exists rekom_sys(id integer primary key, pid integer, isin text, created_at real, akcja text, regula text, tresc text, qty integer, cena_wtedy real, status text, decided_at real, decyzja text, order_id integer, o5 real, o10 real, o20 real, kluczowa text);
    ''')

def _dodaj_kolumny(c):
    cols = [x[1] for x in c.execute('pragma table_info(plany)')]
    if 'aktywacja' not in cols: c.execute('alter table plany add column aktywacja text')

def _plus_sesji(n, od=None):
    d = od or datetime.date.today(); k = 0
    while k < n:
        d += datetime.timedelta(days=1)
        if portfel.is_session_day(d): k += 1
    return d

def _now(): return time.time()
def _ts(x): return datetime.datetime.fromtimestamp(x, TZ).strftime('%Y-%m-%d %H:%M:%S') if x else None

def tick(c, isin):
    """Krok notowania wywnioskowany z ostatnich 60 sesji (najwiekszy krok, ktorego wielokrotnosciami sa wszystkie ceny)."""
    v = [x for r in c.execute('select close, high, low, open from quotes where isin=? order by date desc limit 60', (isin,)) for x in (r['close'], r['high'], r['low'], r['open']) if x]
    for t in (1, 0.5, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001, 0.0005, 0.0001):
        if v and all(abs(x / t - round(x / t)) < 1e-6 * max(1, x / t) for x in v): return t
    return 0.01

def do_ticka(c, isin, cena, w_dol=True):
    t = tick(c, isin); k = math.floor(cena / t + 1e-9) if w_dol else math.ceil(cena / t - 1e-9); return round(k * t, 4)

def zaplanuj(c, pid, cele, dni_transz=(0, 3), dni=7, wagi=None, tol=0.0, dip=None):
    """cele: [(isin, waga)]. Wejscie budowane w czasie jak u prawdziwego inwestora: pierwsza transza od razu (limit tuz nad kursem, tolerancja `tol`), kolejne po `dni_transz` sesjach
    po ZRODLOWYM kursie z tamtego dnia (plan 'oczekuje', zlecenie zakladane przy aktywacji). Posiadane akcje pomniejszaja cel. Audyt 9.12: limity gleboko ponizej kursu obnizaja wynik, wiec transze sa w czasie, nie w dol."""
    dni_transz = tuple(dni_transz); wagi = list(wagi) if wagi and len(wagi) == len(dni_transz) else [1 / len(dni_transz)] * len(dni_transz)
    tabele(c); _dodaj_kolumny(c); p, cash, pos, _ = portfel.state(c, pid)
    equity = cash + sum(d['qty'] * (portfel.snap_prices(c, i)[1] or 0) for i, d in pos.items() if d['qty'] > 0)
    until = _plus_sesji(dni).isoformat(); n = 0
    for isin, w in cele:
        last = portfel.snap_prices(c, isin)[0]
        if not last: continue
        held = pos.get(isin, {'qty': 0})['qty'] * (portfel.snap_prices(c, isin)[1] or last); cel_kw = max(0.0, w * equity * 0.97 - held)
        for k, off in enumerate(dni_transz, 1):
            kw = cel_kw * wagi[k - 1]
            if off > 0:
                c.execute('insert into plany(pid,isin,created_at,kwota,poziom,transza,valid_until,status,order_id,powod,aktywacja) values(?,?,?,?,?,?,?,?,?,?,?)', (pid, isin, _now(), kw, None, k, until, 'oczekuje', None, f'strategia konta, transza w czasie (+{off} sesji)', _plus_sesji(off).isoformat())); n += 1; continue
            lvl = do_ticka(c, isin, last * (1 + tol)); qty = int(kw / lvl)
            if qty < 1 and lvl <= cel_kw: qty = 1; kw = lvl     # spolka drozsza niz transza: 1 szt. gdy miesci sie w celu
            if qty < 1: continue
            _zloz_limit(c, pid, isin, qty, lvl, f'Plan wejścia, transza {k}/{len(dni_transz)}: kup po {lvl:g} lub taniej, ważny do {until}')
            oid = c.execute('select last_insert_rowid()').fetchone()[0]
            c.execute('insert into plany(pid,isin,created_at,kwota,poziom,transza,valid_until,status,order_id,powod) values(?,?,?,?,?,?,?,?,?,?)', (pid, isin, _now(), kw, lvl, k, until, 'aktywny', oid, 'strategia konta')); n += 1
    c.commit(); return n

def _zloz_limit(c, pid, isin, qty, lvl, note):
    c.execute("insert into orders(portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (pid, _now(), isin, 'buy', 'limit', int(qty), lvl, None, None, None, 'gtc', None, 'open', note))

def aktywuj_plany(c):
    """Transze w czasie: w sesji, gdy nadszedl dzien aktywacji, zakladamy limit tuz nad SWIEZYM kursem (tak jak inwestor, ktory dobiera po kilku dniach)."""
    n = 0; today = datetime.date.today().isoformat()
    if not portfel.market_open(): return 0
    for pl in c.execute("select * from plany where status='oczekuje' and aktywacja<=?", (today,)).fetchall():
        fr = portfel.snap_fresh(c, pl['isin'])
        if not fr: continue
        sp = c.execute('select spec from ai_portfele where pid=?', (pl['pid'],)).fetchone(); tol = (json.loads(sp['spec']).get('wejscie', {}).get('tolerancja', 0.0)) if sp else 0.0; dni = (json.loads(sp['spec']).get('wejscie', {}).get('dni', 7)) if sp else 7
        lvl = do_ticka(c, pl['isin'], fr[0] * (1 + tol)); qty = int(pl['kwota'] / lvl)
        if qty < 1: c.execute("update plany set status='pominiety', closed_at=? where id=?", (_now(), pl['id'])); continue
        until = _plus_sesji(dni).isoformat()
        _zloz_limit(c, pl['pid'], pl['isin'], qty, lvl, f'Plan wejścia, transza {pl["transza"]} (w czasie): kup po {lvl:g} lub taniej, ważny do {until}')
        oid = c.execute('select last_insert_rowid()').fetchone()[0]
        c.execute("update plany set status='aktywny', order_id=?, poziom=?, valid_until=? where id=?", (oid, lvl, until, pl['id'])); n += 1
    c.commit(); return n

def przeplanuj(c, pid, dni_transz, wagi, dni):
    """Zamienia istniejace gleboko-limitowe transze 2+ na transze w czasie (zachowuje kwoty)."""
    n = 0
    for pl in c.execute("select * from plany where pid=? and status='aktywny' and transza>=2", (pid,)).fetchall():
        if pl['transza'] > len(dni_transz): continue
        c.execute("update orders set status='cancelled', closed_at=?, reason='zmiana planu: transze w czasie' where id=? and status='open'", (_now(), pl['order_id']))
        c.execute("update plany set status='zastapiony', closed_at=? where id=?", (_now(), pl['id']))
        off = dni_transz[pl['transza'] - 1]
        c.execute('insert into plany(pid,isin,created_at,kwota,poziom,transza,valid_until,status,order_id,powod,aktywacja) values(?,?,?,?,?,?,?,?,?,?,?)', (pid, pl['isin'], _now(), pl['kwota'], None, pl['transza'], _plus_sesji(dni + off).isoformat(), 'oczekuje', None, f'zmiana planu: transza w czasie (+{off} sesji)', _plus_sesji(off).isoformat())); n += 1
    c.commit(); return n

def _rec(c, pid, isin, akcja, regula, tresc, qty, cena):
    if c.execute("select 1 from rekom_sys where pid=? and isin=? and regula=? and status='open'", (pid, isin, regula)).fetchone(): return 0
    if c.execute("select 1 from rekom_sys where pid=? and isin=? and regula=? and created_at>?", (pid, isin, regula, _now() - 86400 * 2)).fetchone(): return 0
    # decyzja klienta w ciagu 7 dni wycisza ta sama regule (bez powtarzania po decyzji "przyjmuje do wiadomosci")
    if c.execute("select 1 from rekom_sys where pid=? and isin=? and regula=? and status!='open' and decided_at>?", (pid, isin, regula, _now() - 86400 * 7)).fetchone(): return 0
    # czeka sprzedaz rynkowa tej pozycji (wyjscie w toku): bez nowych ostrzezen
    if akcja != 'plan' and c.execute("select 1 from orders where portfolio_id=? and isin=? and status='open' and type='market' and side='sell'", (pid, isin)).fetchone(): return 0
    c.execute('insert into rekom_sys(pid,isin,created_at,akcja,regula,tresc,qty,cena_wtedy,status) values(?,?,?,?,?,?,?,?,?)', (pid, isin, _now(), akcja, regula, tresc, qty, cena, 'open'))
    try:
        import obserwowane
        nm = (c.execute('select name from portfolios where id=?', (pid,)).fetchone() or {'name': ''})['name']
        t = f'REKOMENDACJA ({nm}): {tresc}'
        c.execute('insert into powiadomienia(ts, isin, rodzaj, tekst, geru_id) values(?,?,?,?,?)', (time.strftime('%Y-%m-%d %H:%M:%S'), isin, 'rekomendacja', t, None)); 
        if c.execute("select 1 from rekom_sys where isin=? and regula=? and pid!=? and created_at>?", (isin, regula, pid, _now() - 86400)).fetchone(): return 1    # ta sama wiadomosc dla innego konta: jeden mail
        import poczta; ok, info = poczta.wyslij('Argus: rekomendacja do decyzji', t + '\n\nDecyzja: ' + os.environ.get('ARGUS_URL', 'http://localhost:8793') + '/#/konta/' + str(pid)); print('mail rekomendacji:', ok, info, flush=True)
    except Exception as e: print('powiadom:', e, flush=True)
    return 1

def skanuj():
    """Reguly: realizacja zysku, ostrzezenie przed stopem, wygasniecie planu, kupno doszlo do poziomu to robi silnik (limit)."""
    c = portfel.conn(); tabele(c); _dodaj_kolumny(c); n = 0; today = datetime.date.today().isoformat()
    try:   # otwarte ostrzezenia/sprzedaze dla pozycji, ktorych juz nie ma: wygaszamy
        for rr in c.execute("select id, pid, isin from rekom_sys where status='open' and akcja in ('warn','sell','sell_half')").fetchall():
            q = c.execute("select coalesce(sum(case when side='buy' then qty else -qty end),0) q from trades where portfolio_id=? and isin=?", (rr['pid'], rr['isin'])).fetchone()['q']
            if q <= 0: c.execute("update rekom_sys set status='wygasla', decided_at=? where id=?", (_now(), rr['id']))
        c.commit()
    except Exception as e: print('wygaszanie rekomendacji:', e, flush=True)
    try: aktywuj_plany(c)
    except Exception as e: print('aktywuj_plany:', e, flush=True)
    for r in c.execute("select pid, spec from ai_portfele where strategia like 'demo_%'").fetchall():
        pid = r['pid']; spec = json.loads(r['spec']); cel = spec.get('cel_zysku_pct', 20); pct = spec.get('stop_loss_pct')
        p, cash, pos, _ = portfel.state(c, pid, sync=False)
        for isin, d in pos.items():
            if d['qty'] <= 0: continue
            last = portfel.snap_prices(c, isin)[0]
            if not last: continue
            avg = d['cost'] / d['qty']; z = (last / avg - 1) * 100
            nm = (c.execute('select ticker, name from companies where isin=?', (isin,)).fetchone() or {'ticker': isin})
            tk = nm['ticker'] if nm['ticker'] else isin
            if z >= cel: n += _rec(c, pid, isin, 'sell_half', 'zysk_cel', f'{tk}: zysk {z:+.1f}% przekroczył cel {cel}%. Zasada: zyski wysoko, ale pilnuj go. Proponuję sprzedać połowę pozycji, a resztę zostawić ze stopem (system założy go na pozostałą ilość).', d['qty'] // 2, last)
            if pct and z <= -(pct * 0.6): n += _rec(c, pid, isin, 'warn', 'blisko_stopa', f'{tk}: strata {z:.1f}%, stop loss {pct:g}% coraz bliżej. Rozważ wyjście wcześniej, jeśli w spółce są złe wiadomości.', 0, last)
        try:
            import analiza_rek as ar
            mk = ar.makro(c)
            if mk['rezim'] == 'ryzyko': n += _rec(c, pid, '', 'warn', 'makro_ryzyko', 'Rynek: ' + '; '.join(mk['opis']) + '. Rozważ ograniczenie nowych zakupów i podniesienie stopów.', 0, None)
            for isin, d in pos.items():
                if d['qty'] <= 0: continue
                o = ar.ocena(c, isin); last = portfel.snap_prices(c, isin)[0]; tk = (c.execute('select ticker from companies where isin=?', (isin,)).fetchone() or {'ticker': isin})['ticker'] or isin
                if o['termin_raportu'] and o['fundamentalna']['score'] <= -1:
                    n += _rec(c, pid, isin, 'sell_half', 'raport_ryzyko', f'{tk}: raport zapowiedziany na {o["termin_raportu"]}, a poprzednie kwartały były słabe ({"; ".join(o["fundamentalna"]["opis"][:2])}). Proponuję zmniejszyć pozycję o połowę przed publikacją.', d['qty'] // 2, last)
                if o['techniczna']['score'] <= -2 and o['fundamentalna']['score'] <= -1:
                    n += _rec(c, pid, isin, 'sell', 'slaba_analiza', f'{tk}: słaba technika ({"; ".join(o["techniczna"]["opis"][:2])}) i słabe fundamenty ({"; ".join(o["fundamentalna"]["opis"][:2])}). Proponuję wyjść z całej pozycji.', d['qty'], last)
            for pl in c.execute("select * from plany where pid=? and status='aktywny' and transza=1", (pid,)).fetchall():
                o = ar.ocena(c, pl['isin'])
                if o['techniczna']['score'] <= -2 and o['fundamentalna']['score'] <= -1:
                    n += _rec(c, pid, pl['isin'], 'plan', f"plan_slaby_{pl['id']}", f'Plan wejścia po {pl["poziom"]}: analiza się pogorszyła ({"; ".join(o["techniczna"]["opis"][:2])}; {"; ".join(o["fundamentalna"]["opis"][:1])}). Proponuję anulować plan.', 0, portfel.snap_prices(c, pl['isin'])[0])
        except Exception as e: print('rekom analiza:', e, flush=True)
        try:
            ujemne = ('emisja_akcji', 'ryzyko_negatywne', 'kapital_rejestracja')    # tylko kategorie z dowodem w danych (raport 9.12): emisja, ryzyko, rejestracja akcji
            od = (datetime.datetime.now() - datetime.timedelta(days=2)).strftime('%Y-%m-%d')
            izy = {i: 'poz' for i, d in pos.items() if d['qty'] > 0}
            for pl in c.execute("select distinct isin from plany where pid=? and status='aktywny'", (pid,)): izy.setdefault(pl['isin'], 'plan')
            for isin, rodzaj in izy.items():
                tk = (c.execute('select ticker from companies where isin=?', (isin,)).fetchone() or {'ticker': isin})['ticker'] or isin
                for e in c.execute(f"select r.geru_id, r.title, k.cat from reports r join klasa k using(geru_id) where r.isin=? and r.published_at>=? and k.cat in ({','.join('?' * len(ujemne))})", (isin, od) + ujemne).fetchall():
                    txt = f'{tk}: nowy komunikat ESPI ({e["cat"].replace("_", " ")}): {e["title"][:140]}. ' + ('Rozważ zmniejszenie lub wyjście z pozycji.' if rodzaj == 'poz' else 'Rozważ anulowanie planu wejścia.')
                    n += _rec(c, pid, isin, 'warn' if rodzaj == 'poz' else 'plan', f'espi_{e["geru_id"]}', txt, 0, portfel.snap_prices(c, isin)[0])
        except Exception as ex: print('rekom espi:', ex, flush=True)
        try:
            for isin, rodzaj in izy.items():
                if rodzaj != 'poz': continue
                tk = (c.execute('select ticker from companies where isin=?', (isin,)).fetchone() or {'ticker': isin})['ticker'] or isin
                tu = c.execute('select avg(turnover_k) t from (select turnover_k from quotes where isin=? order by date desc limit 20)', (isin,)).fetchone()['t'] or 0
                if tu >= 1000:
                    for e in c.execute("select r.geru_id, r.title from reports r join klasa k using(geru_id) where r.isin=? and r.published_at>=? and k.cat='insider_sprzedaz'", (isin, od)).fetchall():
                        n += _rec(c, pid, isin, 'warn', f'espi_{e["geru_id"]}', f'{tk}: sprzedaż akcji przez osobę zarządzającą w płynnej spółce ({e["title"][:100]}). Sygnał ostrzegawczy, nie powód do automatycznego wyjścia.', 0, portfel.snap_prices(c, isin)[0])
                for e in c.execute("select r.geru_id from reports r join klasa k using(geru_id) where r.isin=? and r.published_at>=? and k.cat='wniosek_pozytywny'", (isin, od)).fetchall():
                    ch = c.execute('select max(change_pct) m from (select change_pct from quotes where isin=? order by date desc limit 3)', (isin,)).fetchone()['m'] or 0
                    if ch > 5: n += _rec(c, pid, isin, 'warn', f'espi_{e["geru_id"]}', f'{tk}: pozytywny komunikat po skoku kursu (+{ch:.0f}%). Dane z lat 2018-2026: po takim skoku średnio następuje cofnięcie (około -2% w 10 sesji). Rozważ realizację części zysku.', 0, portfel.snap_prices(c, isin)[0])
        except Exception as ex: print('rekom espi2:', ex, flush=True)
        try:    # Radar: wypadnięcie z rankingu i nowe mocne pozycje
            import radar
            sp_ = json.loads(r['spec']); prof = sp_.get('radar_profil'); ntop = int(sp_.get('top_n', 10))
            if prof:
                d_, rows = radar.licz_cache(prof); rank = {x['isin']: x['pozycja'] for x in rows}; tickers = {x['isin']: x['ticker'] for x in rows}
                for isin, d in pos.items():
                    if d['qty'] <= 0: continue
                    tk = (c.execute('select ticker from companies where isin=?', (isin,)).fetchone() or {'ticker': isin})['ticker'] or isin
                    if isin not in rank: n += _rec(c, pid, isin, 'warn', 'radar_wypadl', f'{tk}: spółka nie mieści się już w uniwersum Radaru profilu (filtr płynności, zmienności lub "loterii"). Rozważ zmniejszenie pozycji.', 0, portfel.snap_prices(c, isin)[0])
                    elif rank[isin] > 3 * ntop: n += _rec(c, pid, isin, 'warn', 'radar_wypadl', f'{tk}: spółka spadła na miejsce {rank[isin]} z {len(rows)} w Radarze (przy koszyku {ntop} spółek). Rozważ zmniejszenie pozycji.', 0, portfel.snap_prices(c, isin)[0])
                aktywne = {x['isin'] for x in c.execute("select isin from plany where pid=? and status in ('aktywny','oczekuje')", (pid,))}
                for x in rows[:3]:
                    if pos.get(x['isin'], {'qty': 0})['qty'] > 0 or x['isin'] in aktywne: continue
                    n += _rec(c, pid, x['isin'], 'buy', 'radar_nowa', f'{x["ticker"]}: miejsce {x["pozycja"]} w Radarze profilu ({"; ".join(x["uzasadnienie"][:3])}). Nie ma jej w portfelu. "Wykonaj" założy plan wejścia w transzach.', 0, x['kurs'])
        except Exception as ex: print('rekom radar:', ex, flush=True)
        for pl in c.execute("select * from plany where pid=? and status='aktywny' and valid_until<?", (pid, today)).fetchall():
            c.execute("update orders set status='cancelled', closed_at=?, reason='plan wygasł' where id=? and status='open'", (_now(), pl['order_id']))
            c.execute("update plany set status='wygasl', closed_at=? where id=?", (_now(), pl['id']))
            n += _rec(c, pid, pl['isin'], 'plan', f"wygasl_{pl['id']}", f'Plan wejścia po {pl["poziom"]} wygasł bez wykonania. Cena nie dotarła do poziomu: zmień poziom, kup po rynku lub zrezygnuj.', 0, portfel.snap_prices(c, pl['isin'])[0])
        for pl in c.execute("select p.id, o.status from plany p join orders o on o.id=p.order_id where p.pid=? and p.status='aktywny' and o.status='filled'", (pid,)).fetchall():
            c.execute("update plany set status='wykonany', closed_at=? where id=?", (_now(), pl['id']))
    c.commit(); return n

def ocen():
    """Po fakcie: zmiana kursu 5/10/20 sesji po rekomendacji MINUS zmiana WIG w tym samym okresie (wynik nadwyzkowy; dla sprzedazy/ostrzezen: spadek wzgledem rynku = trafna)."""
    c = portfel.conn(); tabele(c)
    for r in c.execute('select * from rekom_sys where cena_wtedy>0 and (o5 is null or o10 is null or o20 is null)').fetchall():
        d0 = datetime.datetime.fromtimestamp(r['created_at'], TZ).date().isoformat()
        qs = [x['close'] for x in c.execute('select close from quotes where isin=? and date>? order by date', (r['isin'], d0)).fetchall()]
        w0 = c.execute("select close from index_quotes where name='WIG' and date<=? order by date desc limit 1", (d0,)).fetchone()
        ws = [x['close'] for x in c.execute("select close from index_quotes where name='WIG' and date>? order by date", (d0,)).fetchall()]
        upd = {}
        for k, nn in (('o5', 5), ('o10', 10), ('o20', 20)):
            if r[k] is None and len(qs) >= nn:
                rel = (qs[nn - 1] / r['cena_wtedy'] - 1) * 100
                if w0 and len(ws) >= nn: rel -= (ws[nn - 1] / w0['close'] - 1) * 100
                upd[k] = round(rel, 2)
        for k, v in upd.items(): c.execute(f'update rekom_sys set {k}=? where id=?', (v, r['id']))
    c.commit()

def trafnosc():
    c = portfel.conn(); tabele(c); out = {}
    for r in c.execute("select regula, akcja, o5, o10, o20, status from rekom_sys where o10 is not null").fetchall():
        reg = re.sub(r'_\d+$', '', r['regula'])
        g = out.setdefault(reg, {'ile': 0, 'trafne': 0, 'sr_10': 0.0})
        slusznie = (r['o10'] <= 0) if r['akcja'] in ('sell', 'sell_half', 'warn', 'plan') else (r['o10'] >= 0)
        g['ile'] += 1; g['trafne'] += int(slusznie); g['sr_10'] += r['o10']
    for g in out.values(): g['sr_10'] = round(g['sr_10'] / g['ile'], 2); g['trafnosc_pct'] = round(100 * g['trafne'] / g['ile'])
    return out

@router.get('/{pid}')
def lista(pid: int):
    c = portfel.conn(); tabele(c); nm = {r['isin']: r['ticker'] or r['isin'] for r in c.execute('select isin, ticker from companies')}
    rec = [dict(r) | {'ticker': nm.get(r['isin']), 'czas': _ts(r['created_at']), 'czas_decyzji': _ts(r['decided_at'])} for r in c.execute('select * from rekom_sys where pid=? order by created_at desc limit 100', (pid,))]
    pl = [dict(r) | {'ticker': nm.get(r['isin']), 'czas': _ts(r['created_at'])} for r in c.execute('select * from plany where pid=? order by created_at desc limit 100', (pid,))]
    an = {}
    try:
        import analiza_rek as ar
        p, cash, pos, _ = portfel.state(c, pid, sync=False)
        for isin in {i for i, d in pos.items() if d['qty'] > 0} | {x['isin'] for x in pl if x['status'] == 'aktywny'}:
            o = ar.ocena(c, isin); an[isin] = {'tech': o['techniczna']['score'], 'fund': o['fundamentalna']['score'], 'raport': o['termin_raportu'], 'opis': o['techniczna']['opis'][:3] + o['fundamentalna']['opis'][:3]}
    except Exception as e: print('analiza lista:', e, flush=True)
    return {'rekom_sys': rec, 'plany': pl, 'trafnosc': trafnosc(), 'analiza': an}

@router.post('/{rid}/decyzja')
def decyzja(rid: int, d: dict):
    c = portfel.conn(); tabele(c); r = c.execute('select * from rekom_sys where id=?', (rid,)).fetchone()
    if not r or r['status'] != 'open': raise HTTPException(404, 'brak otwartej rekomendacji')
    oid = None; dec = d.get('decyzja')
    def rynek(side, qty, note):
        c.execute("insert into orders(portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (r['pid'], _now(), r['isin'], side, 'market', qty, None, None, None, None, 'gtc', None, 'open', note)); return c.execute('select last_insert_rowid()').fetchone()[0]
    def anuluj_plan():
        for pl in c.execute("select * from plany where pid=? and isin=? and status='aktywny'", (r['pid'], r['isin'])).fetchall():
            c.execute("update orders set status='cancelled', closed_at=?, reason=? where id=? and status='open'", (_now(), f'decyzja klienta wg rekomendacji #{rid}', pl['order_id'])); c.execute("update plany set status='anulowany', closed_at=? where id=?", (_now(), pl['id']))
    if dec == 'wykonaj':
        if r['akcja'] in ('sell', 'sell_half') and r['qty'] > 0:
            c.execute("update orders set status='cancelled', closed_at=?, reason=? where portfolio_id=? and isin=? and status='open' and type='stop'", (_now(), f'sprzedaż wg rekomendacji #{rid}: stop zakładany od nowa po wykonaniu', r['pid'], r['isin']))
            if r['akcja'] == 'sell': anuluj_plan()    # wyjscie z calej pozycji: koniec planu wejscia
            oid = rynek('sell', r['qty'], f'Decyzja klienta wg rekomendacji #{rid}')
        elif r['akcja'] == 'plan' and not r['regula'].startswith('wygasl_'): anuluj_plan()
        elif r['regula'] == 'radar_nowa':
            sp = c.execute('select spec from ai_portfele where pid=?', (r['pid'],)).fetchone(); spj = json.loads(sp['spec']); we = spj.get('wejscie', {})
            zaplanuj(c, r['pid'], [(r['isin'], 1.0 / int(spj.get('top_n', 10)))], dni_transz=we.get('dni_transz', (0, 3)), dni=we.get('dni', 7), wagi=we.get('wagi'), tol=we.get('tolerancja', 0.0))
        st = 'wykonana'
    elif dec == 'rynek' and r['regula'].startswith('wygasl_'):
        pl = c.execute('select * from plany where id=?', (int(r['regula'].split('_')[1]),)).fetchone(); q = max(1, int(pl['kwota'] / (r['cena_wtedy'] or pl['poziom']) * 0.98))
        oid = rynek('buy', q, f'Decyzja klienta wg rekomendacji #{rid}: kupno po rynku, plan wygasł'); st = 'wykonana'
    elif dec == 'zmien' and r['regula'].startswith('wygasl_'):
        pl = c.execute('select * from plany where id=?', (int(r['regula'].split('_')[1]),)).fetchone(); lvl = round(float(d.get('cena') or 0), 2)
        if lvl <= 0: raise HTTPException(400, 'podaj nowy poziom')
        until = (datetime.date.today() + datetime.timedelta(days=14)).isoformat(); q = max(1, int(pl['kwota'] / lvl))
        c.execute("insert into orders(portfolio_id, created_at, isin, side, type, qty, limit_price, trigger_price, trail_pct, hwm, valid, grp, status, note) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (r['pid'], _now(), r['isin'], 'buy', 'limit', q, lvl, None, None, None, 'gtc', None, 'open', f'Plan zmieniony przez klienta: kup po {lvl} lub taniej, ważny do {until}')); oid = c.execute('select last_insert_rowid()').fetchone()[0]
        c.execute('insert into plany(pid,isin,created_at,kwota,poziom,transza,valid_until,status,order_id,powod) values(?,?,?,?,?,?,?,?,?,?)', (r['pid'], r['isin'], _now(), pl['kwota'], lvl, pl['transza'], until, 'aktywny', oid, f'zmiana planu #{pl["id"]} (rekomendacja #{rid})')); st = 'wykonana'
    elif dec == 'odrzuc': st = 'odrzucona'
    else: raise HTTPException(400, 'decyzja: wykonaj, odrzuc, rynek lub zmien')
    c.execute('update rekom_sys set status=?, decided_at=?, decyzja=?, order_id=? where id=?', (st, _now(), dec, oid, rid)); c.commit(); return {'ok': True, 'zlecenie': oid}

def _petla():
    while True:
        time.sleep(60)
        try:
            skanuj(); ocen()
        except Exception as e: print('rekom:', e, flush=True)
threading.Thread(target=_petla, daemon=True).start()

"""Ulubione / obserwowane spolki: dodawanie z dowolnego miejsca (gielda, screener, strona spolki)."""
import os, sqlite3, time, threading
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/watch')
IDB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'intraday.db')

def conn():
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row
    c.execute('create table if not exists alerty(id integer primary key autoincrement, isin text, typ text, wartosc real, aktywny integer default 1, utworzono text, odpalono text)')
    c.execute('create table if not exists powiadomienia(id integer primary key autoincrement, ts text, isin text, rodzaj text, tekst text, geru_id integer, przeczytane integer default 0)')
    c.execute('create table if not exists stan(k text primary key, v text)')
    c.execute('create table if not exists watch(isin text primary key, note text default "", added_at text, price_added real, tag text default "")')
    return c

class Body(BaseModel):
    note: str = ''
    tag: str = ''

def last(c, isin):
    r = c.execute('select date, close, change_pct from quotes where isin=? and close is not null order by date desc limit 1', (isin,)).fetchone()
    return r

@router.get('/ids')
def ids():
    c = conn(); return [r[0] for r in c.execute('select isin from watch')]

@router.get('')
def lista():
    c = conn(); out = []
    for w in c.execute('select * from watch order by added_at desc').fetchall():
        co = c.execute('select name, ticker, sector from companies where isin=?', (w['isin'],)).fetchone()
        l = last(c, w['isin']); price = l['close'] if l else None
        def back(n):
            r = c.execute('select close from quotes where isin=? and close is not null order by date desc limit 1 offset ?', (w['isin'], n)).fetchone()
            return round((price / r[0] - 1) * 100, 2) if r and price else None
        t = c.execute('select avg(turnover_k) from (select turnover_k from quotes where isin=? order by date desc limit 30)', (w['isin'],)).fetchone()[0]
        out.append({'isin': w['isin'], 'name': co['name'] if co else w['isin'], 'ticker': co['ticker'] if co else '', 'sector': co['sector'] if co else '', 'note': w['note'], 'tag': w['tag'], 'added_at': w['added_at'], 'price_added': w['price_added'],
                    'close': price, 'date': l['date'] if l else None, 'change_pct': l['change_pct'] if l else None, 'since_add_pct': round((price / w['price_added'] - 1) * 100, 2) if price and w['price_added'] else None,
                    'm1': back(21), 'm3': back(63), 'm12': back(252), 'turn30_k': round(t, 0) if t else None})
    return out

# ---------------- alerty ----------------
TYPY = {'kurs_ge': 'kurs >= ', 'kurs_le': 'kurs <= ', 'zmiana_dnia': 'zmiana dnia (moduł) >= %'}
SKIP_CAT = {'dobre_praktyki', 'termin_raportu', 'inne_organizacyjne', 'organizacyjne'}

class Alert(BaseModel):
    isin: str
    typ: str
    wartosc: float

def aktualny(c, isin):
    """(kurs, zmiana_dnia_pct): swiezy tik z sesji albo ostatnie zamkniecie."""
    cur = c.execute('select close, change_pct from quotes where isin=? and close is not null order by date desc limit 1', (isin,)).fetchone()
    kurs, zm = (cur['close'], cur['change_pct']) if cur else (None, None)
    try:
        ic = sqlite3.connect(IDB, timeout=5); t = ic.execute('select last, ts from ticks where isin=? order by ts desc limit 1', (isin,)).fetchone(); ic.close()
        if t and t[0] and t[1][:10] == time.strftime('%Y-%m-%d'):
            prev = c.execute('select close from quotes where isin=? and date<? and close is not null order by date desc limit 1', (isin, time.strftime('%Y-%m-%d'))).fetchone()
            kurs = t[0]; zm = round((t[0] / prev[0] - 1) * 100, 2) if prev else zm
    except Exception: pass
    return kurs, zm

def powiadom(c, isin, rodzaj, tekst, geru_id=None):
    _kolejka.append(tekst)
    c.execute('insert into powiadomienia(ts, isin, rodzaj, tekst, geru_id) values(?,?,?,?,?)', (time.strftime('%Y-%m-%d %H:%M:%S'), isin, rodzaj, tekst, geru_id))

_kolejka = []

def sprawdz():
    c = conn(); n = 0; _kolejka.clear()
    nazwa = lambda i: (c.execute('select ticker from companies where isin=?', (i,)).fetchone() or [i])[0]
    # 1) alerty cenowe (jednorazowe)
    for a in c.execute('select * from alerty where aktywny=1').fetchall():
        kurs, zm = aktualny(c, a['isin'])
        if kurs is None: continue
        hit = (a['typ'] == 'kurs_ge' and kurs >= a['wartosc']) or (a['typ'] == 'kurs_le' and kurs <= a['wartosc']) or (a['typ'] == 'zmiana_dnia' and zm is not None and abs(zm) >= a['wartosc'])
        if hit:
            powiadom(c, a['isin'], 'kurs', f"{nazwa(a['isin'])}: {TYPY.get(a['typ'], a['typ'])}{a['wartosc']:g} spelnione (kurs {kurs:g}, zmiana dnia {zm if zm is not None else 'n/d'}%)")
            c.execute('update alerty set aktywny=0, odpalono=? where id=?', (time.strftime('%Y-%m-%d %H:%M'), a['id'])); n += 1
    # 2) nowe komunikaty obserwowanych spolek (po czasie pobrania, bo numeracja geru_id GPW i NewConnect jest rozdzielna); stare dociagniete wstecz nie alarmuja
    st = c.execute('select v from stan where k="komunikat_ts"').fetchone(); t0 = time.time()
    if st is None: c.execute('insert into stan values("komunikat_ts", ?)', (str(t0),)); c.commit(); return n
    last = float(st[0])
    for r in c.execute("select r.geru_id, r.isin, r.title, k.cat, k.dir from reports r join watch w on w.isin=r.isin left join klasa k on k.geru_id=r.geru_id where r.fetched_at>? and r.published_at>=date('now','-2 day') order by r.published_at", (last,)).fetchall():
        cat = r['cat'] or ''
        if cat in SKIP_CAT: continue
        kier = {1: ' [dobra]', -1: ' [zla]'}.get(r['dir'] or 0, '')
        powiadom(c, r['isin'], 'komunikat', f"{nazwa(r['isin'])}: {r['title']} ({cat or 'niesklasyfikowany'}{kier})", r['geru_id']); n += 1
    c.execute('update stan set v=? where k="komunikat_ts"', (str(t0),)); c.commit()
    wyslij_kolejke(c)
    return n

def wyslij_kolejke(c):
    from poczta import cfg, wyslij
    k = cfg()
    if not _kolejka or not k['wlacz'] or k['tryb'] != 'natychmiast': return
    ok, info = wyslij('Argus: %d nowych powiadomień' % len(_kolejka) if len(_kolejka) > 1 else 'Argus: ' + _kolejka[0][:70], '\n\n'.join(_kolejka) + '\n\n' + os.environ.get('ARGUS_URL', 'http://localhost:8793') + '/#/w')
    print('poczta', ok, info)

def digest():
    """Raz dziennie po sesji (tryb 'dzienny'): zbiorczy mail z powiadomieniami z ostatniej doby."""
    from poczta import cfg, wyslij
    k = cfg(); c = conn()
    if not k['wlacz'] or k['tryb'] != 'dzienny' or time.strftime('%H:%M') < '17:50': return
    dzis = time.strftime('%Y-%m-%d')
    if (c.execute('select v from stan where k="digest"').fetchone() or [''])[0] == dzis: return
    p = [r[0] for r in c.execute('select tekst from powiadomienia where ts>=? order by id', (dzis,))]
    if p: wyslij('Argus: podsumowanie dnia (%d)' % len(p), '\n\n'.join(p) + '\n\n' + os.environ.get('ARGUS_URL', 'http://localhost:8793') + '/#/w')
    c.execute('insert or replace into stan values("digest", ?)', (dzis,)); c.commit()

def _petla():
    while True:
        try: sprawdz(); digest()
        except Exception as e: print('alerty blad', e)
        time.sleep(60)

def start():
    threading.Thread(target=_petla, daemon=True).start()

@router.get('/alerty')
def alerty_lista():
    c = conn(); return [dict(r) | {'ticker': (c.execute('select ticker from companies where isin=?', (r['isin'],)).fetchone() or [''])[0], 'opis': TYPY.get(r['typ'], r['typ'])} for r in c.execute('select * from alerty order by id desc')]

@router.post('/alert')
def alert_dodaj(a: Alert):
    if a.typ not in TYPY: raise HTTPException(400, 'zly typ')
    c = conn(); c.execute('insert into alerty(isin, typ, wartosc, utworzono) values(?,?,?,?)', (a.isin, a.typ, a.wartosc, time.strftime('%Y-%m-%d %H:%M'))); c.commit(); return {'ok': True}

@router.delete('/alert/{aid}')
def alert_usun(aid: int):
    c = conn(); c.execute('delete from alerty where id=?', (aid,)); c.commit(); return {'ok': True}

@router.get('/powiadomienia')
def powiadomienia(limit: int = 100):
    c = conn(); return [dict(r) | {'ticker': (c.execute('select ticker from companies where isin=?', (r['isin'],)).fetchone() or [''])[0]} for r in c.execute('select * from powiadomienia order by id desc limit ?', (limit,))]

@router.get('/licznik')
def licznik():
    c = conn(); return {'nieprzeczytane': c.execute('select count(*) from powiadomienia where przeczytane=0').fetchone()[0]}

@router.post('/przeczytane')
def przeczytane():
    c = conn(); c.execute('update powiadomienia set przeczytane=1'); c.commit(); return {'ok': True}


@router.post('/{isin}')
def dodaj(isin: str, b: Body = Body()):
    c = conn()
    if not c.execute('select 1 from companies where isin=?', (isin,)).fetchone(): raise HTTPException(404, 'nie ma takiej spolki')
    l = last(c, isin)
    c.execute('insert into watch(isin, note, tag, added_at, price_added) values(?,?,?,?,?) on conflict(isin) do update set note=excluded.note, tag=excluded.tag', (isin, b.note, b.tag, time.strftime('%Y-%m-%d %H:%M'), l['close'] if l else None))
    c.commit(); return {'ok': True}

@router.put('/{isin}')
def zmien(isin: str, b: Body):
    c = conn(); c.execute('update watch set note=?, tag=? where isin=?', (b.note, b.tag, isin)); c.commit(); return {'ok': True}

@router.delete('/{isin}')
def usun(isin: str):
    c = conn(); c.execute('delete from watch where isin=?', (isin,)); c.commit(); return {'ok': True}



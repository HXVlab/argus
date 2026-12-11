"""Zapisane zestawy ze Screenera z alertem 'nowa spolka w zestawie'. Definicje presetow odzwierciedlaja te z app.js (screener).
Ocena co ~10 min (w sesji i po): wiersze Screenera -> dopasowania -> nowe wzgledem zapamietanych -> powiadomienie (dzwonek + e-mail wg ustawien).
Pierwsze uruchomienie zestawu tylko zapamietuje obecne dopasowania (bez lawiny alertow). Alerty opieraja sie na klasyfikacji komunikatow i tabelach rok do roku, nie na liczbach parsowanych z tresci."""
import os, sqlite3, time, json, threading
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/filtry')
IX = ['WIG20', 'WIG30', 'mWIG40', 'sWIG80', 'WIG140', 'WIGdiv']
def _g(r, k, d=None): v = r.get(k); return d if v is None else v
def _idx(n): return lambda r: any(str(x).lower() == n.lower() for x in (r.get('idx') or []))
PRESETY = {**{n: _idx(n) for n in IX},
  'Momentum': lambda r: r.get('m6') is not None and r['m6'] > 15 and _g(r, 'sma200', 0) > 0,
  'Wartość': lambda r: _g(r, 'pe', 0) > 0 and r['pe'] < 12 and r.get('pb') is not None and r['pb'] < 1.3,
  'Dywidendowe': lambda r: _g(r, 'div', 0) > 5,
  'Niska zmienność': lambda r: r.get('vol') is not None and r['vol'] < 25 and _g(r, 'turn', 0) > 300,
  'Wyprzedane': lambda r: r.get('rsi') is not None and r['rsi'] < 30,
  'Insiderzy kupują': lambda r: _g(r, 'insider_kupno_90d', 0) > 0,
  'Skup akcji (30 dni)': lambda r: _g(r, 'skup30', 0) > 0,
  'Dywidenda nadchodzi': lambda r: bool(r.get('dyw_dzien')),
  'Świeże umowy (14 dni)': lambda r: _g(r, 'umowa14', 0) > 0,
  'Insiderzy kupują (30 dni)': lambda r: _g(r, 'ins_k30', 0) > 0 and not _g(r, 'ins_s30', 0),
  'Dużo komunikatów (7 dni)': lambda r: _g(r, 'kom7', 0) >= 4,
  'Nowa emisja akcji (90 dni)': lambda r: _g(r, 'emisja90', 0) > 0,
  'Przychody i zysk rosną (r/r)': lambda r: not r.get('wyn_stare') and _g(r, 'przych_rr', 0) > 5 and _g(r, 'netto_rr', 0) > 5 and r.get('netto_zn') == 'zysk',
  'Zysk po stracie (r/r)': lambda r: not r.get('wyn_stare') and r.get('netto_zn') == 'zysk po stracie',
  'Wyniki słabną (r/r)': lambda r: not r.get('wyn_stare') and r.get('przych_rr') is not None and r['przych_rr'] < 0 and (_g(r, 'netto_rr', 0) < 0 or r.get('netto_zn') == 'strata po zysku'),
  'Wysoka ocena (65+)': lambda r: r.get('rat') is not None and r['rat'] >= 65,
  'Niska ocena (poniżej 35)': lambda r: r.get('rat') is not None and r['rat'] < 35,
  'Blisko maksimum': lambda r: r.get('hi') is not None and r['hi'] > -3}

def conn():
    c = sqlite3.connect(DB, timeout=60); c.row_factory = sqlite3.Row
    c.execute('create table if not exists filtry(id integer primary key autoincrement, preset text, rynek text default "GPW", alert integer default 1, znane text, utworzono text, ostatnia_ocena text)')
    return c

class F(BaseModel):
    preset: str
    rynek: str = 'GPW'

@router.get('')
def lista():
    c = conn(); out = []
    for r in c.execute('select * from filtry order by id desc'):
        z = json.loads(r['znane']) if r['znane'] else None
        out.append({'id': r['id'], 'preset': r['preset'], 'rynek': r['rynek'], 'alert': r['alert'], 'dopasowan': len(z) if z is not None else None, 'ostatnia_ocena': r['ostatnia_ocena']})
    return out

@router.post('')
def dodaj(f: F):
    if f.preset not in PRESETY or f.rynek not in ('GPW', 'NC'): raise HTTPException(400, 'nieznany zestaw')
    c = conn()
    if c.execute('select 1 from filtry where preset=? and rynek=?', (f.preset, f.rynek)).fetchone(): return {'ok': True, 'istnieje': True}
    c.execute('insert into filtry(preset, rynek, utworzono) values(?,?,?)', (f.preset, f.rynek, time.strftime('%Y-%m-%d %H:%M'))); c.commit(); return {'ok': True}

@router.delete('/{fid}')
def usun(fid: int):
    c = conn(); c.execute('delete from filtry where id=?', (fid,)); c.commit(); return {'ok': True}

def ocen(screener_fn):
    from obserwowane import powiadom, wyslij_kolejke, conn as wconn, _kolejka
    c = conn(); fl = c.execute('select * from filtry where alert=1').fetchall()
    if not fl: return 0
    wc = wconn(); _kolejka.clear(); n = 0; cache = {}
    for f in fl:
        try:
            if f['rynek'] not in cache: cache[f['rynek']] = screener_fn(f['rynek'])['rows']
            rows = cache[f['rynek']]
        except Exception as e: print('filtry blad', e); continue
        fn = PRESETY.get(f['preset'])
        if not fn: continue
        dop = {r['isin']: r for r in rows if _safe(fn, r)}
        stare = set(json.loads(f['znane'])) if f['znane'] else None
        if stare is not None:
            nowe = [i for i in dop if i not in stare]
            for i in nowe[:8]:
                r = dop[i]; powiadom(wc, i, 'zestaw', f"{r['ticker']} weszła do zestawu \"{f['preset']}\"{' (NewConnect)' if f['rynek'] == 'NC' else ''}"); n += 1
            if len(nowe) > 8: powiadom(wc, '', 'zestaw', f"Zestaw \"{f['preset']}\": jeszcze {len(nowe) - 8} nowych spółek, zobacz Screener"); n += 1
        wc.commit()
        c.execute('update filtry set znane=?, ostatnia_ocena=? where id=?', (json.dumps(sorted(dop)), time.strftime('%Y-%m-%d %H:%M'), f['id'])); c.commit()
    wc.commit(); wyslij_kolejke(wc); return n

def _safe(fn, r):
    try: return bool(fn(r))
    except Exception: return False

def start(screener_fn):
    def petla():
        time.sleep(90)
        while True:
            try: ocen(screener_fn)
            except Exception as e: print('filtry petla blad', e)
            time.sleep(600)
    threading.Thread(target=petla, daemon=True).start()

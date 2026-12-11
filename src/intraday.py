"""Zbieranie notowan śróddziennych: jedno zapytanie do GPW co minute w sesji zwraca wszystkie akcje Glownego Rynku (kurs, oferty, wolumen i obrot narastajaco, liczba transakcji).
Zapis tylko gdy cos sie zmienilo (kurs, oferty, wolumen). Baza: dane/intraday.db. Uruchamiane z crona co minute pn-pt 9-17; poza sesja konczy sie bez pracy (chyba ze --force)."""
import re, sys, os, time, sqlite3, datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import get
from sesja_xls import num
URL = 'https://www.gpw.pl/ajaxindex.php?action=GPWQuotations&start=showTable&tab=all&lang=PL&type=&full=1&format=html'
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'intraday.db')

def conn():
    c = sqlite3.connect(DB, timeout=30); c.execute('pragma journal_mode=wal')
    c.execute('create table if not exists ticks(ts integer, isin text, last real, bid real, ask real, vol integer, trades integer, turn_k real)')
    c.execute('create index if not exists ix_t on ticks(isin, ts)'); c.execute('create table if not exists state(isin text primary key, last real, bid real, ask real, vol integer)'); return c

def open_now(n=None):
    n = n or datetime.datetime.now(ZoneInfo('Europe/Warsaw'))
    return n.weekday() < 5 and datetime.time(8, 55) <= n.time() <= datetime.time(17, 10)

def fetch():
    r = get(URL, tries=2, ajax=True); t = r if isinstance(r, str) else r.decode('utf8', 'ignore'); out = []
    for row in re.findall(r'<tr.*?</tr>', t, re.S):
        c = [re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', x.replace('&nbsp;', ''))).strip() for x in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)]
        if len(c) >= 22 and re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', c[3]):
            out.append((c[3], num(c[12]), num(c[-9]), num(c[-8]), int(num(c[-3]) or 0), int(num(c[-4]) or 0), num(c[-2])))
    return out

def fetch_nc():
    """NewConnect z newconnect.pl (ten sam odczyt co nc.py): kurs, wolumen i obrot narastajaco, liczba transakcji; bez ofert (bid/ask puste)."""
    import nc
    day, rows = nc.live_rows(); out = []
    for r in rows:
        v = [nc.nn(x) for x in r]
        if v[12] is None: continue
        out.append((r[2], v[12], None, None, int(v[17] or 0), int(v[16] or 0), v[18]))
    return out

IDX_ISIN = {"WIG.MS-FIN": "PL9999999003", "SWIG80DVP": "PL9999999011", "MWIG40DVP": "PL9999999029", "WIG20DVP": "PL9999999037", "SWIG80TR": "PL9999999060", "MWIG40TR": "PL9999999078", "WIG-MOTO": "PL9999999243", "WIG-LEKI": "PL9999999250", "WIG-ODZIEZ": "PL9999999268", "WIG30TR": "PL9999999367", "WIG30": "PL9999999375", "WIG20TR": "PL9999999425", "WIG-CEE": "PL9999999433", "WIG-UKRAIN": "PL9999999458", "WIG-GORNIC": "PL9999999466", "TBSP.INDEX": "PL9999999474", "WIGDIV": "PL9999999482", "WIG-ENERG": "PL9999999516", "NCINDEX": "PL9999999565", "WIG-POLAND": "PL9999999599", "WIG-NRCHOM": "PL9999999706", "WIG-PALIWA": "PL9999999722", "WIG-MEDIA": "PL9999999755", "WIG-INFO": "PL9999999771", "WIG-CHEMIA": "PL9999999847", "WIG-SPOZYW": "PL9999999888", "WIG-BUDOW": "PL9999999896", "WIG-BANKI": "PL9999999904", "MWIG40": "PL9999999912", "SWIG80": "PL9999999979", "WIG20": "PL9999999987", "WIG": "PL9999999995"}  # 8.12: numery potwierdzone dokladnym dopasowaniem zamkniec dziennych (chart-json RANGE) do index_quotes
def _chart_json(isins, tries=3):
    """chart-json GPW z ponowieniami (DNS bywa chwilowo niedostepny, duze odpowiedzi bywaja urwane); gdy paczka zawodzi, pobiera ISIN-y pojedynczo."""
    import json, urllib.request, urllib.parse
    def one(lst):
        req = json.dumps([{'isin': x, 'mode': 'CURR', 'from': '', 'to': ''} for x in lst])
        for k in range(tries):
            try: return json.loads(urllib.request.urlopen(urllib.request.Request('https://www.gpw.pl/chart-json.php?req=' + urllib.parse.quote(req), headers={'User-Agent': 'gielda-research/0.1'}), timeout=20).read())
            except Exception: time.sleep(1.5 + k)
        return None
    d = one(isins)
    if d is not None or len(isins) == 1: return d
    out = []
    for x in isins:
        r = one([x])
        if r: out += r
    return out or None

def fetch_idx(c):
    """Indeksy z chart-json GPW (tryb CURR: punkty calego dnia), po 6 na zapytanie; dopisuje tylko punkty nowsze niz zapisane."""
    import json, urllib.request, urllib.parse
    inv = {v: k for k, v in IDX_ISIN.items()}; ks = list(IDX_ISIN.values()); n = 0
    for i in range(0, len(ks), 6):
        req = json.dumps([{'isin': x, 'mode': 'CURR', 'from': '', 'to': ''} for x in ks[i:i + 6]])
        r = urllib.request.Request('https://www.gpw.pl/chart-json.php?req=' + urllib.parse.quote(req), headers={'User-Agent': 'gielda-research/0.1'})
        data = _chart_json(ks[i:i + 6])
        if data is None: print('IDX blad (po ponowieniach)'); continue
        for d in data:
            nm = inv.get(d.get('isin')); pts = d.get('data') or []
            if not nm or not pts: continue
            mx = c.execute('select coalesce(max(ts),0) from ticks where isin=?', (nm,)).fetchone()[0]
            new = [(int(p['t']), nm, p['p'], None, None, 0, 0, None) for p in pts if int(p['t']) > mx]
            c.executemany('insert into ticks values(?,?,?,?,?,?,?,?)', new); n += len(new)
        c.commit()
    return n

def fetch_missing(c, seen):
    """Spolki GPW spoza glownej listy kursow (np. notowane w jednolitym): punkty dnia z chart-json GPW (CURR), po 6 ISIN; tylko punkty nowsze niz zapisane."""
    import json, urllib.request, urllib.parse, sqlite3
    g = sqlite3.connect(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db'), timeout=30)
    try: isins = [r[0] for r in g.execute("select isin from companies where rynek='GPW'") if r[0] not in seen and re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', r[0])]
    finally: g.close()
    n = 0
    for i in range(0, len(isins), 6):
        req = json.dumps([{'isin': x, 'mode': 'CURR', 'from': '', 'to': ''} for x in isins[i:i + 6]])
        data = _chart_json(isins[i:i + 6])
        if data is None: print('MISS blad (po ponowieniach)'); continue
        for d in data:
            isin = d.get('isin'); pts = d.get('data') or []
            if not isin or not pts: continue
            mx = c.execute('select coalesce(max(ts),0) from ticks where isin=?', (isin,)).fetchone()[0]
            new = [(p['t'], isin, p['c'], None, None, None, None, None) for p in pts if p.get('t') and p.get('c') and p['t'] > mx]
            if new: c.executemany('insert into ticks values(?,?,?,?,?,?,?,?)', new); n += len(new)
    c.commit(); return n

def run(force=False):
    if not force and not open_now(): return 0
    rows = fetch()
    if len(rows) < 200: print('za malo wierszy', len(rows)); return 0
    try: rows += fetch_nc()
    except Exception as e: print('NC blad', str(e)[:80])
    c = conn(); ts = int(time.time()); prev = {}
    for r in c.execute('select isin, last, bid, ask, vol from state'): prev[r[0]] = tuple(r[1:])
    new = [(ts,) + r for r in rows if prev.get(r[0]) != (r[1], r[2], r[3], r[4])]
    c.executemany('insert into ticks values(?,?,?,?,?,?,?,?)', new); c.executemany('insert or replace into state values(?,?,?,?,?)', [(r[1], r[2], r[3], r[4], r[5]) for r in new]); c.commit()
    try: fetch_missing(c, {r[0] for r in rows})
    except Exception as e: print('MISS blad', str(e)[:80])
    try: fetch_idx(c)
    except Exception as e: print('IDX blad', str(e)[:80])
    return len(new)

if __name__ == '__main__':
    print(datetime.datetime.now().strftime('%H:%M:%S'), 'zapisano', run('--force' in sys.argv))

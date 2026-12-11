"""NewConnect (rynek NC): lista spolek, historia notowan z wolumenem (chart-json.php strony newconnect.pl), dzienny odczyt z wolumenem i liczba transakcji.
Zrodla publiczne, robots.txt zezwala; tempo 1,5 s/zapytanie, jedno zapytanie naraz.
CLI: python3 nc.py spolki | historia [limit] | dzien"""
import sys, json, datetime, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
from common import *

def db():
    c = sqlite3.connect(DB, timeout=180); c.execute('pragma busy_timeout=180000'); return c

NC = 'https://newconnect.pl/'
LIVE = NC + 'ajaxindex.php?action=NCExternalDataFrontController&start=showTable&tab=all&lang=PL&type=ALL&full=1&system_type=&format=html'
WAW = ZoneInfo('Europe/Warsaw')

def nget(url, tries=4):
    for i in range(tries):
        try:
            h = {'User-Agent': UA, 'Referer': NC, 'X-Requested-With': 'XMLHttpRequest'}
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r: return r.read().decode('utf-8', 'ignore')
        except Exception:
            time.sleep(3 * (i + 1))
    raise RuntimeError('fetch failed: ' + url[:120])

def prep(c):
    cols = {r[1] for r in c.execute('pragma table_info(companies)')}
    if 'rynek' not in cols: c.execute("alter table companies add column rynek text default 'GPW'")
    cols = {r[1] for r in c.execute('pragma table_info(quotes)')}
    if 'volume' not in cols: c.execute('alter table quotes add column volume real')
    c.commit()

def live_rows():
    t = nget(LIVE); d = re.search(r'(\d\d)-(\d\d)-(\d{4}), dane', t); day = f'{d.group(3)}-{d.group(2)}-{d.group(1)}' if d else datetime.date.today().isoformat(); out = []
    for r in re.findall(r'<tr[^>]*>(.*?)</tr>', t, re.S):
        cells = [re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', x))).strip() for x in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)]
        if len(cells) >= 19 and cells[1] != 'Nazwa' and re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', cells[2]): out.append(cells)
    return day, out

def nn(x):
    x = (x or '').replace('\xa0', '').replace(' ', '')
    if x in ('', '-'): return None
    try: return float(x.replace(',', '.'))
    except ValueError: return None

def spolki():
    c = db(); prep(c); day, rows = live_rows(); n = 0
    for r in rows:
        isin, name, tick, seg = r[2], r[1], r[3], r[5]
        c.execute("insert into companies(isin, name, ticker, short, segment, rynek, updated_at) values(?,?,?,?,?,'NC',?) on conflict(isin) do update set name=excluded.name, ticker=excluded.ticker, segment=excluded.segment, rynek='NC'",
                  (isin, name, tick, name.split(' /')[0].title(), 'NC ' + seg.replace('NC ', ''), time.time())); n += 1
    c.commit(); print('NC: spolek', n, 'data', day); return n

def historia(limit=1000):
    c = db(); prep(c); isins = [r[0] for r in c.execute("select isin from companies where rynek='NC' and isin not in (select distinct isin from quotes) order by isin")][:limit]; print('do pobrania historii:', len(isins), flush=True); tot = 0
    for k, isin in enumerate(isins):
        req = json.dumps([{'isin': isin, 'mode': 'ARCH', 'from': None, 'to': None, 'cache': None}], separators=(',', ':'))
        try: data = json.loads(nget(NC + 'chart-json.php?req=' + urllib.parse.quote(req) + '&t=' + str(int(time.time()))).strip())[0].get('data') or []
        except Exception as e: print(isin, 'blad', e, flush=True); time.sleep(PAUSE); continue
        prev = None; n = 0
        for p in data:
            day = datetime.datetime.fromtimestamp(p['t'], WAW).date().isoformat()
            if not p.get('o') and not p.get('v'): prev = p['c'] or prev; continue    # dzien bez obrotu (kurs przeniesiony), pomijamy
            ch = round((p['c'] / prev - 1) * 100, 2) if prev else None; prev = p['c']
            c.execute('insert or replace into quotes(isin,date,open,high,low,close,change_pct,turnover_k,volume) values(?,?,?,?,?,?,?,?,?)', (isin, day, p['o'], p['h'], p['l'], p['c'], ch, round(p['c'] * (p['v'] or 0) / 1000, 2), p['v'])); n += 1
        c.commit(); tot += n; print(k + 1, len(isins), isin, n, flush=True); time.sleep(PAUSE)
    print('razem', tot)

def dzien():
    c = db(); prep(c); day, rows = live_rows(); n = 0
    for r in rows:
        v = [nn(x) for x in r]
        if v[12] is None and v[17] is None: continue
        c.execute('insert or replace into daily(date,isin,ticker,open,high,low,close,change_pct,bid,ask,volume,trades,turnover_k,last_time) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (day, r[2], r[3], v[9], v[11], v[10], v[12], v[14], None, None, v[17], v[16], v[18], r[6])); n += 1
        if v[12] is not None and v[17]: c.execute('insert or replace into quotes(isin,date,open,high,low,close,change_pct,turnover_k,volume) values(?,?,?,?,?,?,?,?,?)', (r[2], day, v[9], v[11], v[10], v[12], v[14], v[18], v[17]))
    c.commit(); print('NC dzien', day, n)

def karty(limit=1000):
    """Karty spolek NC z gpw.pl (te same zakladki co dla GPW): sektor, liczba akcji, kapitalizacja, wskazniki, adres. Segment i nazwe z listy NC zachowujemy."""
    import spolki
    c = db(); prep(c); rows = c.execute("select isin, short, segment from companies where rynek='NC' and shares is null and (sector is null) order by isin").fetchall()[:limit]; print('NC kart do pobrania:', len(rows), flush=True); ok = 0
    for k, (isin, short, seg) in enumerate(rows):
        try:
            spolki.card(c, isin)
            c.execute('update companies set short=?, segment=?, rynek=\'NC\' where isin=?', (short, seg, isin)); c.commit()
            r = c.execute('select sector, shares, market_cap_mln from companies where isin=?', (isin,)).fetchone(); ok += 1; print(k + 1, len(rows), isin, r, flush=True)
        except Exception as e: print(isin, 'blad', e, flush=True)
        time.sleep(PAUSE)
    print('razem kart', ok)

if __name__ == '__main__':
    a = sys.argv[1] if len(sys.argv) > 1 else 'spolki'
    if a == 'spolki': spolki()
    elif a == 'historia': historia(int(sys.argv[2]) if len(sys.argv) > 2 else 1000)
    elif a == 'dzien': dzien()
    elif a == 'karty': karty(int(sys.argv[2]) if len(sys.argv) > 2 else 1000)

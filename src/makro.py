"""Dane makro z publicznego API NBP (api.nbp.pl): kursy EUR/USD/CHF/GBP (tabela A) i cena zlota. CLI: python3 makro.py [lat_wstecz]"""
import sys, json, time, sqlite3, datetime, urllib.request
from common import DB, UA
SERIE = {'EURPLN': ('rates/a/eur', 'mid'), 'USDPLN': ('rates/a/usd', 'mid'), 'CHFPLN': ('rates/a/chf', 'mid'), 'GBPPLN': ('rates/a/gbp', 'mid'), 'ZLOTO_PLN_G': ('cenyzlota', 'cena')}

def get(u):
    for i in range(4):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=40).read())
        except Exception: time.sleep(3 * (i + 1))
    raise RuntimeError('NBP: ' + u)

def run(lat=6):
    c = sqlite3.connect(DB, timeout=120); c.execute('create table if not exists makro(seria text, date text, value real, primary key(seria, date))')
    end = datetime.date.today(); n = 0
    for s, (path, key) in SERIE.items():
        last = c.execute('select max(date) from makro where seria=?', (s,)).fetchone()[0]
        start = datetime.date.fromisoformat(last) + datetime.timedelta(days=1) if last else end - datetime.timedelta(days=365 * lat)
        while start <= end:
            stop = min(end, start + datetime.timedelta(days=360))
            try: j = get(f'https://api.nbp.pl/api/{"exchangerates/" if path.startswith("rates") else ""}{path if path.startswith("rates") else path}/{start}/{stop}/?format=json'.replace('exchangerates/rates', 'exchangerates/rates'))
            except RuntimeError as e: print(e); break
            for r in (j.get('rates') if isinstance(j, dict) else j) or []:
                c.execute('insert or replace into makro values(?,?,?)', (s, r.get('effectiveDate') or r.get('data'), r[key])); n += 1
            c.commit(); start = stop + datetime.timedelta(days=1); time.sleep(0.6)
    print('makro: dopisano', n)

if __name__ == '__main__': run(int(sys.argv[1]) if len(sys.argv) > 1 else 6)

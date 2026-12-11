"""Makro (stopy procentowe NBP z pliku XML, inflacja HICP Polski z Eurostatu). Stopy NBP: plik zawiera tylko obowiazujace wartosci, wiec historia powstaje od pierwszego pobrania (plus data 'obowiazuje od').
Inflacja: HICP r/r (miesiecznie od 2020), to wskaznik Eurostatu, a nie koszyk CPI GUS. CLI: python3 makro2.py"""
import re, json, time, sqlite3, datetime, urllib.request
from common import DB, UA

def get(u):
    for i in range(4):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=60).read().decode('utf-8-sig', 'ignore')
        except Exception: time.sleep(3 * (i + 1))
    raise RuntimeError('fetch: ' + u[:90])

def run():
    c = sqlite3.connect(DB, timeout=120); c.execute('create table if not exists makro(seria text, date text, value real, primary key(seria, date))'); n = 0
    try:
        x = get('https://static.nbp.pl/dane/stopy/stopy_procentowe.xml'); today = datetime.date.today().isoformat()
        for pid, ser in (('ref', 'STOPA_REF'), ('lom', 'STOPA_LOM'), ('dep', 'STOPA_DEP')):
            m = re.search(r'id="%s".*?oprocentowanie="([\d,.]+)".*?obowiazuje_od="(\d{4}-\d\d-\d\d)"' % pid, x, re.S)
            if m:
                v = float(m.group(1).replace(',', '.')); c.execute('insert or replace into makro values(?,?,?)', (ser, m.group(2), v)); c.execute('insert or replace into makro values(?,?,?)', (ser, today, v)); n += 2
    except RuntimeError as e: print(e)
    try:
        j = json.loads(get('https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_manr?geo=PL&coicop=CP00&sinceTimePeriod=2020-01&format=JSON&lang=EN'))
        for per, i in j['dimension']['time']['category']['index'].items():
            v = j['value'].get(str(i))
            if v is not None: c.execute('insert or replace into makro values(?,?,?)', ('INFL_HICP', per + '-01', float(v))); n += 1
    except (RuntimeError, KeyError, ValueError) as e: print('hicp:', e)
    c.commit(); print('makro2: zapisano', n)

if __name__ == '__main__': run()

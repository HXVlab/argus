"""Archiwum notowan GPW (akcje): jeden plik/sesje na zapytanie. Uzycie: python3 notowania.py <dni_wstecz>"""
import sys, datetime
from common import *

def session(c, d, names):
    ds = d.strftime('%d-%m-%Y')
    t = get(BASE + 'archiwum-notowan?fetch=0&type=10&instrument=&date=' + ds + '&show_x=Poka%C5%BC+wyniki', ajax=False)
    n = 0
    for r in re.findall(r'<tr[^>]*>(.*?)</tr>', t, re.S):
        cells = [re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', x))).strip() for x in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)]
        if len(cells) != 8 or cells[0] == 'Nazwa' or cells[1] != 'PLN': continue
        isin = names.get(cells[0]); v = [num(x) for x in cells[2:]]
        if not isin:
            c.execute('insert or replace into quotes_raw values(?,?,?,?,?,?,?,?)', (cells[0], d.isoformat(), v[0], v[1], v[2], v[3], v[4], v[5])); continue
        c.execute('insert or replace into quotes(isin,date,open,high,low,close,change_pct,turnover_k) values(?,?,?,?,?,?,?,?)', (isin, d.isoformat(), v[0], v[1], v[2], v[3], v[4], v[5])); n += 1
    c.commit(); return n

if __name__ == '__main__':
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    c = db(); c.execute('create table if not exists quotes_raw(name text, date text, open real, high real, low real, close real, change_pct real, turnover_k real, primary key(name, date))'); names = {r[0]: r[1] for r in c.execute('select short, isin from companies where short is not null')}
    print('mapowanie nazw:', len(names), flush=True)
    d = datetime.date.today(); tot = 0
    for i in range(days):
        day = d - datetime.timedelta(days=i)
        if day.weekday() >= 5: continue
        if c.execute('select count(*) from quotes where date=?', (day.isoformat(),)).fetchone()[0] >= 400: continue  # niepelny dzien (np. tylko NC z intraday) nie blokuje wczytania archiwum
        try: n = session(c, day, names)
        except Exception as e:
            print(day, 'blad', e, flush=True); time.sleep(5)
            try: n = session(c, day, names)
            except Exception as e2: print(day, 'pomijam', flush=True); continue
        tot += n
        print(day, n, flush=True); time.sleep(PAUSE)
    print('razem', tot)

"""Archiwum indeksow GPW (type=1): WIG, WIG20, mWIG40, sWIG80 itd. Uzycie: python3 indeksy.py <dni_wstecz>"""
import sys, datetime
from common import *

def session(c, d):
    t = get(BASE + 'archiwum-notowan?fetch=0&type=1&instrument=&date=' + d.strftime('%d-%m-%Y') + '&show_x=Poka%C5%BC+wyniki', ajax=False); n = 0
    for r in re.findall(r'<tr[^>]*>(.*?)</tr>', t, re.S):
        cells = [re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', x))).strip() for x in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)]
        if len(cells) != 8 or cells[0] == 'Nazwa': continue
        v = [num(x) for x in cells[2:]]
        c.execute('insert or replace into index_quotes values(?,?,?,?,?,?,?,?)', (cells[0], d.isoformat(), *v)); n += 1
    c.commit(); return n

if __name__ == '__main__':
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    c = db(); c.execute('create table if not exists index_quotes(name text, date text, open real, high real, low real, close real, change_pct real, turnover_k real, primary key(name, date))')
    tot = 0
    for i in range(days):
        day = datetime.date.today() - datetime.timedelta(days=i)
        if day.weekday() >= 5: continue
        if c.execute('select 1 from index_quotes where date=? limit 1', (day.isoformat(),)).fetchone(): continue
        try: n = session(c, day)
        except Exception as e: print(day, 'blad', e, flush=True); time.sleep(PAUSE); continue
        tot += n; print(day, n, flush=True); time.sleep(PAUSE)
    print('razem', tot)

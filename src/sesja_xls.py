"""Dzienny plik GPW (notowania ciagle, akcje Glownego Rynku): wolumen w sztukach i liczba transakcji na spolke.
GPW udostepnia tylko plik z OSTATNIEJ sesji, wiec historie wolumenu i transakcji budujemy sami, uruchamiajac to po kazdej sesji.
Uzycie: python3 sesja_xls.py [YYYY-MM-DD]   (bez daty: probuje dzisiaj, potem ostatnie dni robocze)"""
import re, sys, datetime, sqlite3, time
from common import get, db

URL = 'https://www.gpw.pl/pub/GPW/files/quotations_xls/PL/akcje-i-pda/notowania-ciagle/%s.xls'

def num(s):
    s = (s or '').replace('\xa0', '').replace(' ', '').replace(',', '.')
    try: return float(s)
    except ValueError: return None

def fetch(day):
    try: raw = get(URL % day, tries=2)
    except Exception: return None
    t = raw if isinstance(raw, str) else raw.decode('utf8', 'ignore')
    return t if 'Liczba transakcji' in t else None

def parse(t):
    out = []
    for r in re.findall(r'<tr.*?</tr>', t, re.S):
        c = [re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', x.replace('&nbsp;', ''))).strip() for x in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)]
        if len(c) >= 22 and re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', c[3]):
            out.append(dict(isin=c[3], ticker=c[4], open=num(c[9]), low=num(c[10]), high=num(c[11]), close=num(c[12]), change_pct=num(c[14]), bid=num(c[-9]), ask=num(c[-8]),
                            trades=int(num(c[-4]) or 0), volume=int(num(c[-3]) or 0), turnover_k=num(c[-2]), last_time=c[6]))
    return out

def save(c, day, rows):
    c.execute('create table if not exists daily(date text, isin text, ticker text, open real, high real, low real, close real, change_pct real, bid real, ask real, volume integer, trades integer, turnover_k real, last_time text, primary key(date, isin))')
    for r in rows:
        c.execute('insert or replace into daily values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (day, r['isin'], r['ticker'], r['open'], r['high'], r['low'], r['close'], r['change_pct'], r['bid'], r['ask'], r['volume'], r['trades'], r['turnover_k'], r['last_time']))
    c.commit()

if __name__ == '__main__':
    c = db(); days = [sys.argv[1]] if len(sys.argv) > 1 else [(datetime.date.today() - datetime.timedelta(d)).isoformat() for d in range(0, 6)]
    for d in days:
        if datetime.date.fromisoformat(d).weekday() >= 5: continue
        if c.execute('select 1 from sqlite_master where name="daily"').fetchone() and c.execute('select 1 from daily where date=?', (d,)).fetchone(): print(d, 'juz jest'); continue
        t = fetch(d); time.sleep(1.5)
        if not t: print(d, 'brak pliku'); continue
        rows = parse(t); save(c, d, rows); print(d, len(rows), 'spolek, wolumen+transakcje zapisane')

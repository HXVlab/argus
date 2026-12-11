"""Dane finansowe ostatniego raportu okresowego ze strony spolki GPW (zakladka 'Dane finansowe', publiczna). Kwoty w tys. zl.
Historie budujemy sami: kazde uruchomienie dopisuje okres, jesli sie zmienil. CLI: python3 finanse.py [limit]"""
import sys, sqlite3
from common import *

def liczba(x):
    x = (x or '').replace('\xa0', '').replace(' ', '').replace(',', '.')
    try: return float(x)
    except ValueError: return None

def pobierz(short, isin):
    t = get(f'https://www.gpw.pl/ajaxindex.php?start=showNotoria&action=GPWListaSp&code={urllib.parse.quote(short)}&isin={isin}&sektor=')
    out = []
    for blok in re.split(r'(?=<h3>)', t):
        m = re.match(r'<h3>(.*?)</h3>', blok)
        if not m: continue
        okres = html.unescape(m.group(1)).strip()
        for k, v in re.findall(r'<th[^>]*>(.*?)</th>\s*<td>(.*?)</td>', blok, re.S):
            out.append((okres, html.unescape(re.sub('<[^>]+>', '', k)).strip(), liczba(re.sub('<[^>]+>', '', v))))
    return out

def run(limit=1000):
    c = sqlite3.connect(DB, timeout=180); c.execute('pragma busy_timeout=180000')
    c.execute('create table if not exists finanse(isin text, okres text, pozycja text, wartosc real, pobrano text, primary key(isin, okres, pozycja))')
    rows = c.execute("select isin, short from companies where coalesce(rynek,'GPW')='GPW' and short is not null and isin not in (select distinct isin from finanse where pobrano>=date('now','-6 day')) order by isin").fetchall()[:limit]; print('do pobrania:', len(rows), flush=True); n = 0
    for k, (isin, short) in enumerate(rows):
        try: d = pobierz(short, isin)
        except Exception as e: print(isin, 'blad', e, flush=True); time.sleep(PAUSE); continue
        for okres, poz, val in d: c.execute('insert or replace into finanse values(?,?,?,?,date("now"))', (isin, okres, poz, val))
        c.commit(); n += len(d); print(k + 1, len(rows), isin, short, len(d), flush=True); time.sleep(PAUSE)
    print('razem', n)

if __name__ == '__main__': run(int(sys.argv[1]) if len(sys.argv) > 1 else 1000)

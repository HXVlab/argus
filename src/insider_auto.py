"""Automatyczny kierunek transakcji insiderow: dla komunikatow 'insider' bez kierunku pobiera PDF zalacznika z GPW (1 zapytanie na ~1,5 s, jawny User-Agent), czyta pdftotext + skan_mar i ustawia insider_kupno/insider_sprzedaz.
Uzycie: python3 insider_auto.py [dni=30] [max=60]. Pole klasa.metoda='pdf'."""
import sys, os, re, time, json, sqlite3, hashlib, subprocess, tempfile, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web'))
import skan_mar as SM
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
UA = 'gielda-research/0.1 (nekomercyjne badanie publicznych komunikatow ESPI/EBI)'

def main(dni=30, maks=60):
    c = sqlite3.connect(DB, timeout=60); c.row_factory = sqlite3.Row
    od = time.strftime('%Y-%m-%d', time.localtime(time.time() - dni * 86400)); n = ok = 0
    rows = c.execute("""select r.geru_id, r.isin, a.name, a.url from reports r join klasa k using(geru_id) join attachments a on a.report_id=r.geru_id
        where k.cat='insider' and k.dir=0 and k.metoda!='pdf' and r.published_at>=? and lower(a.name) like '%.pdf'
        and not exists (select 1 from insider_pdf p where p.geru_id=r.geru_id) order by r.published_at desc""", (od,)).fetchall()
    seen = set()
    for r in rows:
        if r['geru_id'] in seen: continue
        seen.add(r['geru_id'])
        if n >= maks: break
        n += 1; time.sleep(1.5)
        try:
            raw = None
            for _t in range(3):
                try: raw = urllib.request.urlopen(urllib.request.Request(r['url'], headers={'User-Agent': UA}), timeout=30).read(); break
                except Exception as e: time.sleep(4)
            if raw is None: print('blad pobrania', r['geru_id']); continue
            if raw[:5] != b'%PDF-':
                print('GPW odrzuca pobieranie zalacznikow przez program (Request Rejected); przerywam, zalacznik wgrywa uzytkownik w przegladarce'); break
            with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
                f.write(raw); f.flush(); txt = subprocess.run(['pdftotext', '-layout', '-l', '12', f.name, '-'], capture_output=True, timeout=40).stdout.decode('utf8', 'ignore')
            mar = SM.parse(txt)
        except Exception as e: print('blad', r['geru_id'], str(e)[:60]); continue
        ch = mar.get('charakter')
        if ch not in ('nabycie', 'zbycie'): continue
        sha = hashlib.sha256(raw).hexdigest()[:16]
        c.execute('insert or replace into insider_pdf values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (sha, r['geru_id'], 'załącznik', r['isin'], mar.get('osoba'), mar.get('stanowisko'), ch, mar.get('data_transakcji'), mar.get('data_do'), mar.get('ilosc'), mar.get('cena'), mar.get('wartosc'), mar.get('waluta'), 1 if mar.get('zmiana') else 0, mar.get('powod_zmiany'), json.dumps(mar.get('transakcje'), ensure_ascii=False), r['name'], time.time()))
        c.execute("update klasa set cat=?, dir=?, metoda='pdf', uwaga='kierunek z PDF zalacznika (automat)' where geru_id=? and cat='insider' and dir=0", ('insider_kupno' if ch == 'nabycie' else 'insider_sprzedaz', 1 if ch == 'nabycie' else -1, r['geru_id']))
        c.commit(); ok += 1
    print(f'sprawdzono {n}, ustalono kierunek: {ok}, kandydatow w kolejce: {len(set(x["geru_id"] for x in rows))}')

if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 30, int(sys.argv[2]) if len(sys.argv) > 2 else 60)

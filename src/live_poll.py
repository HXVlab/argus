"""Zywy odczyt komunikatow w czasie sesji (pn-pt 8:55-17:10): co ~90 s dwie strony listy GPW, klasyfikacja nowych. Poza sesja spi. Stan w dane/live_status.json."""
import os, sys, json, time, datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gpw_espi, klasyfikuj, wyciag
ST = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'live_status.json'); TZ = ZoneInfo('Europe/Warsaw')
def session(now):
    return now.weekday() < 5 and datetime.time(8, 55) <= now.time() <= datetime.time(17, 10)
while True:
    now = datetime.datetime.now(TZ); s = {'ts': time.time(), 'session': session(now), 'ok': None, 'new': 0}
    if s['session'] or '--zawsze' in sys.argv:
        try:
            n = gpw_espi.collect_list(100)
            try: n += gpw_espi.collect_list(60, base=gpw_espi.NCB)
            except Exception as e: s['nc_err'] = str(e)[:80]
            klasyfikuj.run(); s.update(ok=True, new=n)
            # swieze wazne komunikaty (skup, umowy, insiderzy): od razu pobierz tresc i wyciagnij liczby, zeby scena 'dokument' mogla je pokazac
            try:
                gpw_espi.collect_detail("published_at >= date('now','-2 day') and geru_id in (select geru_id from klasa where cat in ('skup_akcji','umowa_znaczaca','insider','insider_kupno','insider_sprzedaz'))", 8)
                klasyfikuj.run(); wyciag.run()
            except Exception as e: s['detail_err'] = str(e)[:100]
        except Exception as e: s.update(ok=False, err=str(e)[:100])
    json.dump(s, open(ST, 'w')); time.sleep(90 if s['session'] else 300)

"""Transakcje osob zarzadzajacych (MAR art. 19) i powiazanych: lista zawiadomien + zagregowane per spolka."""
import os, sqlite3, datetime
from fastapi import APIRouter
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api')

@router.get('/insiderzy')
def insiderzy(dni: int = 90):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    try:
        cut = (datetime.date.today() - datetime.timedelta(days=dni)).isoformat()
        rows = c.execute("""select r.geru_id, r.isin, r.published_at, r.title, r.system, r.number, k.cat, i.direction, i.role, co.ticker, co.short, co.name, co.sector, ip.ilosc, ip.cena, ip.wartosc, ip.waluta, ip.charakter pdfch
                            from reports r join klasa k using(geru_id) left join insider i on i.geru_id=r.geru_id left join companies co on co.isin=r.isin left join insider_pdf ip on ip.rowid=(select p.rowid from insider_pdf p where p.geru_id=r.geru_id order by p.ts desc limit 1)
                            where k.cat like 'insider%' and substr(r.published_at,1,10)>=? order by r.published_at desc""", (cut,)).fetchall()
        out = []; agg = {}
        for r in rows:
            dr = r['direction'] if r['direction'] in ('nabycie', 'zbycie', 'mieszane') else ('nabycie' if r['cat'] == 'insider_kupno' else 'zbycie' if r['cat'] == 'insider_sprzedaz' else 'nieznane')
            if r['pdfch'] in ('nabycie', 'zbycie'): dr = r['pdfch']   # PDF (dokument zrodlowy) ma pierwszenstwo nad kategoria
            out.append({'id': r['geru_id'], 'isin': r['isin'], 'ticker': r['ticker'], 'name': r['short'] or r['name'], 'sektor': r['sector'], 'at': r['published_at'][:16], 'title': r['title'], 'kier': dr, 'ilosc': r['ilosc'], 'cena': r['cena'], 'wartosc': r['wartosc'], 'waluta': r['waluta'], 'rola': r['role'], 'url': f"https://www.gpw.pl/komunikat?geru_id={r['geru_id']}"})
            a = agg.setdefault(r['isin'], {'isin': r['isin'], 'ticker': r['ticker'], 'name': r['short'] or r['name'], 'n': 0, 'kupno': 0, 'sprzedaz': 0, 'nieznane': 0, 'ost': r['published_at'][:10]}); a['n'] += 1
            if r['wartosc'] and r['waluta'] in (None, 'PLN') and dr in ('nabycie', 'zbycie'): a['kupno_pln' if dr == 'nabycie' else 'sprzedaz_pln'] = a.get('kupno_pln' if dr == 'nabycie' else 'sprzedaz_pln', 0) + r['wartosc']
            a['kupno' if dr == 'nabycie' else 'sprzedaz' if dr == 'zbycie' else 'nieznane'] += 1
        return {'dni': dni, 'razem': len(out), 'rozpoznany_kierunek': sum(1 for x in out if x['kier'] != 'nieznane'), 'lista': out, 'spolki': sorted(agg.values(), key=lambda a: (-a['kupno'], -a['n']))}
    finally: c.close()

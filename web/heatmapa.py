"""Mapa rynku (heatmapa): zmiana kursu per spolka w wybranym okresie, podzial na sektory."""
import os, sqlite3, datetime
from fastapi import APIRouter
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/heatmap')

MAKRO = [  # (grupa, slowa kluczowe) - pierwsza pasujaca wygrywa
    ('Zdrowie i farmacja', ['lek', 'zdrow', 'medyc', 'biotech', 'szpital']),
    ('Banki i finanse', ['bank', 'ubezpiecz', 'giełd', 'maklersk', 'wierzytel', 'działalność inwest', 'zarządzanie aktyw', 'finans', 'leasing', 'pożyczk']),
    ('Energetyka', ['energ']),
    ('Paliwa i surowce', ['paliw', 'gaz', 'wydobycie', 'górnictwo', 'hutnictwo', 'chemi', 'recykling', 'metal', 'drewn', 'papier', 'tworzyw']),
    ('Gry', ['gry']),
    ('Technologia i telekomunikacja', ['oprogramowanie', 'informat', 'systemy', 'nowe technologie', 'komputer', 'portale', 'telekom', 'internet', 'elektronik', 'it ']),
    ('Nieruchomości i budownictwo', ['nieruchomo', 'budowl', 'budownict', 'inżynieria', 'deweloper']),
    ('Handel i dobra konsumpcyjne', ['odzież', 'artykuły', 'żywność', 'napoje', 'handel', 'handlow', 'dobra konsum', 'kosmetyk', 'dystrybucja', 'rolna', 'meble', 'sprzedaż detal']),
    ('Przemysł i motoryzacja', ['części samochod', 'środki transportu', 'urządzenia', 'wyroby', 'produkcja', 'mechanicz', 'elektryczn', 'maszyn', 'motoryz']),
    ('Usługi, media i turystyka', ['hotel', 'rekreac', 'biura podróży', 'reklama', 'wydawnict', 'radio', 'transport', 'zaopatrzenie', 'usługi', 'edukac', 'media']),
]
def makro(s):
    t = (s or '').lower()
    for g, kws in MAKRO:
        if any(k in t for k in kws): return g
    return 'Pozostałe'

OKRESY = {'1D': 0, '1T': 7, '1M': 30, '3M': 91, '6M': 182, 'YTD': -1, '1R': 365, '3L': 1095}

@router.get('')
def heatmap(okres: str = '1D', rynek: str = 'GPW', zagr: int = 0, indeks: str = ''):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    try:
        last = c.execute("select max(date) m from quotes").fetchone()['m']
        ld = datetime.date.fromisoformat(last)
        if okres == 'YTD': cut = f'{ld.year - 1}-12-31'
        elif OKRESY.get(okres, 0) > 0: cut = (ld - datetime.timedelta(days=OKRESY[okres])).isoformat()
        else: cut = None
        from skladniki import skladniki as _sk
        only = set(_sk(indeks)) if indeks else None
        rows = c.execute("select isin, name, ticker, short, sector, market_cap_mln, shares, coalesce(rynek,'GPW') rynek from companies").fetchall()
        out = []
        for r in rows:
            if rynek != 'all' and r['rynek'] != rynek: continue
            if not zagr and not r['isin'].startswith('PL') and not only: continue
            if only is not None and r['isin'] not in only: continue
            q = c.execute('select date, close, change_pct from quotes where isin=? and close is not null order by date desc limit 1', (r['isin'],)).fetchone()
            if not q or (ld - datetime.date.fromisoformat(q['date'])).days > 10: continue
            if cut is None: chg = q['change_pct']
            else:
                b = c.execute('select close from quotes where isin=? and date<=? and close is not null order by date desc limit 1', (r['isin'], cut)).fetchone()
                chg = round((q['close'] / b['close'] - 1) * 100, 2) if b and b['close'] else None
            if chg is None: continue
            t = c.execute('select avg(turnover_k) a from (select turnover_k from quotes where isin=? and turnover_k is not null order by date desc limit 30)', (r['isin'],)).fetchone()['a']
            cap = r['market_cap_mln'] or (r['shares'] * q['close'] / 1e6 if r['shares'] else None)
            out.append({'isin': r['isin'], 'ticker': r['ticker'], 'name': (r['short'] or r['name'] or ''), 'sektor': r['sector'] or 'brak', 'grupa': makro(r['sector']), 'rynek': r['rynek'], 'kurs': q['close'], 'zm': chg, 'cap': round(cap, 1) if cap else None, 'turn': round(t, 1) if t else None})
        return {'data': last, 'okres': okres, 'od': cut, 'rows': out}
    finally: c.close()

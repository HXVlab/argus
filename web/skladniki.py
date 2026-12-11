"""Skladniki indeksow (WIG20, mWIG40, sWIG80, WIG30, WIG140, sektorowe...) z ostatnich odczytow kart spolek + notowania indeksow."""
import os, sqlite3, datetime, time
from fastapi import APIRouter, HTTPException
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api')
_cache = {'t': 0, 'm': {}}
GLOWNE = ['WIG20', 'WIG30', 'mWIG40', 'sWIG80', 'WIG140', 'WIG', 'WIGdiv', 'WIGdivplus', 'INNOVATOR']

def _q(sql, a=()):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    try: return c.execute(sql, a).fetchall()
    finally: c.close()

def czlonkostwo():
    """{isin: [nazwy indeksow]} oraz kanoniczne nazwy (cache 1 h)."""
    if time.time() - _cache['t'] < 3600 and _cache['m']: return _cache['m']
    m = {}
    for r in _q('select isin, indices from snapshots s where taken_at=(select max(taken_at) from snapshots where isin=s.isin)'):
        m[r['isin']] = sorted({x.strip() for x in (r['indices'] or '').replace(';', ',').split(',') if x.strip()})
    _cache.update(t=time.time(), m=m); return m

def indeksy_isin(isin): return czlonkostwo().get(isin, [])

def skladniki(nazwa):
    n = nazwa.lower(); return [i for i, ix in czlonkostwo().items() if any(x.lower() == n for x in ix)]

@router.get('/indeksy')
def lista():
    """Indeksy z notowaniami: kurs, zmiany w okresach, liczba skladnikow."""
    rows = _q('select name, date, close from index_quotes order by name, date')
    by = {}
    for r in rows: by.setdefault(r['name'], []).append((r['date'], r['close']))
    cnt = {}
    for ix in czlonkostwo().values():
        for x in ix: cnt[x.lower()] = cnt.get(x.lower(), 0) + 1
    out = []
    for n, s in by.items():
        if not s or not s[-1][1]: continue
        ld = datetime.date.fromisoformat(s[-1][0]); last = s[-1][1]
        def at(days=None, ytd=False):
            cut = f'{ld.year - 1}-12-31' if ytd else (ld - datetime.timedelta(days=days)).isoformat()
            b = [c for d, c in s if d <= cut and c]; return round((last / b[-1] - 1) * 100, 2) if b else None
        out.append({'name': n, 'date': s[-1][0], 'close': last, 'd1': round((last / s[-2][1] - 1) * 100, 2) if len(s) > 1 and s[-2][1] else None, 'm1': at(30), 'm3': at(91), 'ytd': at(ytd=True), 'r1': at(365), 'skladniki': cnt.get(n.lower()), 'glowny': n in GLOWNE or n.upper() in [g.upper() for g in GLOWNE]})
    out.sort(key=lambda r: (not r['glowny'], r['name'].lower())); return out

@router.get('/indeks/{name}/quotes')
def indeks_quotes(name: str):
    r = _q('select date, open, high, low, close, turnover_k from index_quotes where lower(name)=lower(?) order by date', (name,))
    if not r: raise HTTPException(404, 'nie ma takiego indeksu')
    return [dict(x) for x in r]

@router.get('/indeks/{name}/skladniki')
def indeks_skladniki(name: str): return skladniki(name)

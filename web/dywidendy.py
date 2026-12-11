"""Kalendarz dywidend: wykryte z notowan (dzien odciecia = obnizenie kursu odniesienia) + wyplaty z komunikatow, gdy sa."""
import os, sys, sqlite3, datetime
from fastapi import APIRouter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/dywidendy')

@router.get('')
def dywidendy(od: str = '', do: str = ''):
    import panel
    P = panel.build(); ev = [e for e in P['events'] if e[2] == 'dyw']
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    co = {r['isin']: r for r in c.execute("select isin, ticker, name, short, sector from companies")}
    out = []
    for isin, d, _, dps in ev:
        if (od and d < od) or (do and d > do) or isin not in co: continue
        prev = c.execute('select close from quotes where isin=? and date<? and close is not null order by date desc limit 1', (isin, d)).fetchone()
        out.append({'isin': isin, 'ticker': co[isin]['ticker'], 'name': co[isin]['short'] or co[isin]['name'], 'sektor': co[isin]['sector'], 'ex': d, 'dps': round(float(dps), 4), 'kurs_przed': prev['close'] if prev else None, 'stopa_pct': round(float(dps) / prev['close'] * 100, 2) if prev and prev['close'] else None})
    out.sort(key=lambda r: r['ex'], reverse=True)
    # biezaca stopa 12M per spolka
    cut = (datetime.date.today() - datetime.timedelta(days=365)).isoformat(); ttm = {}
    for r in out:
        if r['ex'] >= cut: ttm[r['isin']] = ttm.get(r['isin'], 0) + (r['stopa_pct'] or 0)
    for r in out: r['stopa_12m_pct'] = round(ttm.get(r['isin'], 0), 2) if r['ex'] >= cut else None
    c.close(); return out

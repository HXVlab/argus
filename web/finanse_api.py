"""Dane finansowe ostatniego raportu (z kart GPW) + proste wskazniki."""
import os, sqlite3
from fastapi import APIRouter
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/company')

@router.get('/{isin}/finanse')
def finanse(isin: str):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    try:
        if not c.execute("select name from sqlite_master where name='finanse'").fetchone(): return {'okresy': []}
        okresy = {}
        for r in c.execute('select okres, pozycja, wartosc, pobrano from finanse where isin=? order by rowid', (isin,)): okresy.setdefault(r['okres'], {'okres': r['okres'], 'pobrano': r['pobrano'], 'poz': []})['poz'].append({'n': r['pozycja'], 'v': r['wartosc']})
        out = []
        for o in okresy.values():
            g = lambda *keys: next((p['v'] for p in o['poz'] for k in keys if k in p['n'].lower() and p['v'] is not None), None)
            prz = g('przychody ze sprzeda', 'przychody'); op = g('działalności operacyjnej'); net = g('netto'); akt = g('aktywa'); kap = g('kapitał własny')
            o['wskazniki'] = {'marza_operacyjna_pct': round(op / prz * 100, 1) if prz and op is not None else None, 'marza_netto_pct': round(net / prz * 100, 1) if prz and net is not None else None, 'kapital_do_aktywow_pct': round(kap / akt * 100, 1) if akt and kap is not None else None}
            out.append(o)
        return {'okresy': out, 'jednostka': 'tys. zł'}
    finally: c.close()

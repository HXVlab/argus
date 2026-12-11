"""Dane makro (NBP): kursy walut i cena zlota."""
import os, sqlite3, datetime
from fastapi import APIRouter, HTTPException
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/makro')
NAZWY = {'EURPLN': 'EUR/PLN', 'USDPLN': 'USD/PLN', 'CHFPLN': 'CHF/PLN', 'GBPPLN': 'GBP/PLN', 'ZLOTO_PLN_G': 'Złoto (zł za gram)'}
PROC = {'STOPA_REF': 'Stopa referencyjna NBP (%)', 'STOPA_LOM': 'Stopa lombardowa NBP (%)', 'STOPA_DEP': 'Stopa depozytowa NBP (%)', 'INFL_HICP': 'Inflacja HICP r/r, Polska (%, Eurostat)'}

def _rows(s):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    try: return c.execute('select date, value from makro where seria=? order by date', (s,)).fetchall()
    finally: c.close()

@router.get('')
def lista():
    out = []
    for s, n in NAZWY.items():
        r = _rows(s)
        if not r: continue
        ld = datetime.date.fromisoformat(r[-1][0]); last = r[-1][1]
        def at(days=None, ytd=False):
            cut = f'{ld.year - 1}-12-31' if ytd else (ld - datetime.timedelta(days=days)).isoformat(); b = [v for d, v in r if d <= cut]; return round((last / b[-1] - 1) * 100, 2) if b else None
        out.append({'seria': s, 'nazwa': n, 'date': r[-1][0], 'value': last, 'd1': round((last / r[-2][1] - 1) * 100, 2) if len(r) > 1 else None, 'm1': at(30), 'm3': at(91), 'ytd': at(ytd=True), 'r1': at(365)})
        try:
            import makro_live, datetime as _d
            lv = makro_live.live(s)
            if lv and lv['ts'] > _d.datetime.combine(ld, _d.time(0)).timestamp():
                o = out[-1]; o['nbp'] = last; o['nbp_date'] = r[-1][0]; o['value'] = round(lv['last'], 4); o['live'] = _d.datetime.fromtimestamp(lv['ts']).strftime('%d.%m %H:%M')
                if lv['prev']: o['d1'] = round((lv['last'] / lv['prev'] - 1) * 100, 2)
                # zmiany 1M/3M: zmiana Yahoo od chwili ostatniego fixingu NBP x zmiana NBP (bez mieszania zrodel); brak tiku odniesienia = zostaje wartosc NBP
                import sqlite3 as _s3, os as _os
                _ci = _s3.connect(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', 'dane', 'intraday.db'), timeout=20)
                try:
                    ref = _ci.execute('select last from ticks where isin=? and ts<=? order by ts desc limit 1', ('MK:' + s, _d.datetime.combine(ld, _d.time(12, 0)).timestamp())).fetchone()
                finally: _ci.close()
                if ref and ref[0]:
                    f = lv['last'] / ref[0]
                    for k, days in (('m1', 30), ('m3', 91)):
                        cut = (ld - _d.timedelta(days=days)).isoformat(); b = [v for dd, v in r if dd <= cut]
                        if b: o[k] = round((f * last / b[-1] - 1) * 100, 2)
        except Exception: pass
    for s, n in PROC.items():
        r = _rows(s)
        if not r: continue
        ld = datetime.date.fromisoformat(r[-1][0]); last = r[-1][1]
        def pp(days):
            cut = (ld - datetime.timedelta(days=days)).isoformat(); b = [v for d, v in r if d <= cut]; return round(last - b[-1], 2) if b else None
        out.append({'seria': s, 'nazwa': n, 'proc': True, 'date': r[-1][0], 'value': last, 'd1': None, 'm1': pp(30), 'm3': pp(91), 'ytd': None, 'r1': pp(365)})
    return out

@router.get('/{seria}')
def seria(seria: str):
    r = _rows(seria)
    if not r: raise HTTPException(404, 'brak serii')
    return [{'date': d, 'open': v, 'high': v, 'low': v, 'close': v} for d, v in r]

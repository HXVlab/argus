"""'Dlaczego rosnie/spada?': najwieksze ruchy spolki z kontekstem (rynek, sektor, obrot, komunikaty). Reguly i liczby, bez zgadywania przez model."""
import os, sqlite3, datetime, statistics
from fastapi import APIRouter, HTTPException
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/company')

def _c():
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row; return c

@router.get('/{isin}/dlaczego')
def dlaczego(isin: str, sesje: int = 120, ile: int = 6):
    c = _c()
    try:
        co = c.execute('select sector, rynek from companies where isin=?', (isin,)).fetchone()
        if not co: raise HTTPException(404, 'nie ma takiej spolki')
        q = c.execute('select date, close, change_pct, turnover_k from quotes where isin=? and close is not null order by date desc limit ?', (isin, sesje + 40)).fetchall()
        if len(q) < 30: return {'ruchy': [], 'uwaga': 'za malo notowan'}
        q = list(reversed(q)); ch = [r['change_pct'] for r in q if r['change_pct'] is not None]
        sd = statistics.pstdev(ch[-60:]) if len(ch) >= 20 else 2.0; prog = max(3.0, 2.5 * sd)
        moves = [r for r in q[-sesje:] if r['change_pct'] is not None and abs(r['change_pct']) >= prog]
        moves.sort(key=lambda r: abs(r['change_pct']), reverse=True); moves = sorted(moves[:ile], key=lambda r: r['date'], reverse=True)
        peers = [r[0] for r in c.execute("select isin from companies where sector=? and isin<>? and coalesce(rynek,'GPW')=?", (co['sector'], isin, co['rynek'] or 'GPW'))] if co['sector'] else []
        wig = {r['date']: r['change_pct'] for r in c.execute("select date, change_pct from index_quotes where name='WIG'")}
        out = []
        for m in moves:
            d = m['date']; prev = [r for r in q if r['date'] < d][-30:]; avg_t = statistics.mean([r['turnover_k'] for r in prev if r['turnover_k']]) if prev and any(r['turnover_k'] for r in prev) else None
            tx = round(m['turnover_k'] / avg_t, 1) if avg_t and m['turnover_k'] else None
            pa = None
            if peers:
                ph = ','.join('?' * len(peers)); r = c.execute(f'select avg(change_pct) a, count(*) n from quotes where date=? and isin in ({ph}) and change_pct is not null', (d, *peers)).fetchone()
                pa = round(r['a'], 2) if r['a'] is not None and r['n'] >= 2 else None
            prevd = prev[-1]['date'] if prev else d
            rep = c.execute("""select r.title, r.published_at, r.system, k.cat, k.dir from reports r left join klasa k using(geru_id)
                               where r.isin=? and ((substr(r.published_at,1,10)=? and substr(r.published_at,12,5)<'17:00') or (substr(r.published_at,1,10)=? and substr(r.published_at,12,5)>='17:00')) order by r.published_at""", (isin, d, prevd)).fetchall()
            comms = [{'title': x['title'], 'at': x['published_at'][:16], 'cat': x['cat'], 'dir': x['dir']} for x in rep]
            w = wig.get(d); chg = m['change_pct']; why = []
            if comms: why.append('komunikat' + ('y' if len(comms) > 1 else '') + ' tego dnia (patrz niżej)')
            def kier(x): return x is not None and (x > 0) == (chg > 0)
            for nm, val in (('sektora', pa), ('rynku (WIG)', w)):
                if val is None or not kier(val): continue
                r = abs(val) / abs(chg)
                if r >= 0.6: why.append(f'głównie ruch całego {nm}: {val:+.1f}%'); break
                if r >= 0.3: why.append(f'częściowo ruch {nm}: {val:+.1f}% (reszta, {chg - val:+.1f} pp, to ruch własny spółki)')
            if tx and tx >= 2: why.append(f'obrót {tx}x większy niż średnio')
            if not comms and not why: why.append('ruch własny spółki: brak komunikatu i brak istotnego ruchu sektora lub rynku (płynność, spekulacja albo informacja spoza komunikatów)')
            elif not comms: why.append('brak komunikatu spółki tego dnia')
            out.append({'date': d, 'zm': chg, 'kurs': m['close'], 'sektor_zm': pa, 'wig_zm': w, 'obrot_x': tx, 'komunikaty': comms, 'wyjasnienie': why,
                        'wzgledem_sektora': round(chg - pa, 2) if pa is not None else None, 'wzgledem_wig': round(chg - w, 2) if w is not None else None})
        return {'prog_pct': round(prog, 1), 'sesji': min(sesje, len(q)), 'ruchy': out}
    finally: c.close()

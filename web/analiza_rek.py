"""Analiza techniczna, fundamentalna i makro dla rekomendacji. Wszystko z danych w bazie; kazdy wynik ma uzasadnienie tekstem."""
import datetime, re
from fastapi import APIRouter
import portfel
router = APIRouter(prefix='/api/analiza')

def _sma(x, n): return sum(x[-n:]) / n if len(x) >= n else None

def tech(c, isin):
    rows = c.execute('select close, volume, high, low from quotes where isin=? order by date desc limit 260', (isin,)).fetchall()[::-1]
    cl = [r['close'] for r in rows if r['close']]
    if len(cl) < 60: return {'score': 0, 'opis': ['za mało danych do analizy technicznej']}
    last = cl[-1]; s50 = _sma(cl, 50); s200 = _sma(cl, 200); sc = 0; op = []
    if abs(last / s50 - 1) < 0.002: op.append('kurs bez zmiany względem średniej 50 sesji (płaski, mała płynność)')
    elif last > s50: sc += 1; op.append(f'kurs {last:.2f} powyżej średniej 50 sesji ({s50:.2f})')
    else: sc -= 1; op.append(f'kurs {last:.2f} poniżej średniej 50 sesji ({s50:.2f})')
    if s200:
        if s50 > s200: sc += 1; op.append('trend wzrostowy: średnia 50 powyżej średniej 200')
        else: sc -= 1; op.append('trend spadkowy: średnia 50 poniżej średniej 200')
    d = [cl[i] - cl[i - 1] for i in range(len(cl) - 14, len(cl))]; up = sum(x for x in d if x > 0); dn = -sum(x for x in d if x < 0)
    rsi = 100 - 100 / (1 + up / dn) if dn else 100
    if dn and rsi > 75: sc -= 1; op.append(f'RSI {rsi:.0f}: wykupienie, ryzyko korekty')
    elif dn == 0 and up == 0: op.append('RSI nieokreślony (kurs bez zmian)')
    elif rsi < 30: op.append(f'RSI {rsi:.0f}: wyprzedanie, możliwe odbicie, ale nie łap spadającego noża bez potwierdzenia')
    hi = max(cl[-250:]); dist = (last / hi - 1) * 100; op.append(f'{dist:.0f}% od maksimum 52 tygodni')
    lo20 = min(r['low'] or r['close'] for r in rows[-20:]); op.append(f'wsparcie (minimum 20 sesji): {lo20:.2f}')
    vols = [r['volume'] or 0 for r in rows]; vr = (sum(vols[-5:]) / 5) / max(1, sum(vols[-60:]) / 60)
    if vr > 2: op.append(f'wolumen {vr:.1f}x ponad normę: zwiększone zainteresowanie')
    return {'score': sc, 'rsi': round(rsi), 'sma50': round(s50, 2), 'sma200': round(s200, 2) if s200 else None, 'od_maks_pct': round(dist, 1), 'wsparcie': round(lo20, 2), 'opis': op}

def _q(c, isin, poz):
    return {r['okres']: r['wartosc'] for r in c.execute("select okres, wartosc from hist where isin=? and typ='Q' and pozycja=? order by okres", (isin, poz)) if r['wartosc'] is not None}

def fund(c, isin):
    sc = 0; op = []
    for poz, nm in (('netto', 'zysk netto'), ('przychody', 'przychody')):
        q = _q(c, isin, poz); ks = sorted(q)
        if len(ks) < 5: continue
        yo = []
        for k in ks[-3:]:
            y, qq = k.split('/'); p = f'{int(y) - 1}/{qq}'
            if p in q and q[p]: yo.append((q[k] - q[p]) / abs(q[p]) * 100)
        if len(yo) == 3:
            if all(v < 0 for v in yo): sc -= 1; op.append(f'{nm}: trzy ostatnie kwartały gorsze r/r ({", ".join(f"{v:+.0f}%" for v in yo)})')
            elif all(v > 0 for v in yo): sc += 1; op.append(f'{nm}: trzy ostatnie kwartały lepsze r/r ({", ".join(f"{v:+.0f}%" for v in yo)})')
            else: op.append(f'{nm}: kwartały r/r mieszane ({", ".join(f"{v:+.0f}%" for v in yo)})')
    r = c.execute("select cena_docelowa, data from rekomendacje where isin=? and cena_docelowa>0 and data>=date('now','-180 days') order by data desc limit 1", (isin,)).fetchone()
    last = portfel.snap_prices(c, isin)[0]
    if r and last:
        up = (r['cena_docelowa'] / last - 1) * 100; op.append(f'cena docelowa domu maklerskiego {r["cena_docelowa"]:.2f} ({up:+.0f}% od kursu, {r["data"]})')
        sc += 1 if up > 15 else -1 if up < -5 else 0
    return {'score': sc, 'opis': op or ['brak danych finansowych']}

def termin_raportu(c, isin, dni=7):
    """Najblizszy zapowiedziany termin raportu z kalendarza (komunikaty o terminach)."""
    import kalendarz
    today = datetime.date.today(); do = (today + datetime.timedelta(days=dni)).isoformat()
    for e in kalendarz.kalendarz(od=today.isoformat(), do=do, kat='termin_raportu'):
        if e['isin'] == isin and e['z_tytulu']: return e['data']
    return None

def makro(c):
    sc = 0; op = []
    w = [r['close'] for r in c.execute("select close from index_quotes where name='WIG' order by date desc limit 220")][::-1]
    if len(w) >= 200:
        s200 = sum(w[-200:]) / 200; ch20 = (w[-1] / w[-21] - 1) * 100
        if w[-1] > s200: sc += 1; op.append(f'WIG {w[-1]:.0f} powyżej średniej 200 sesji ({s200:.0f}): rynek w trendzie wzrostowym')
        else: sc -= 1; op.append(f'WIG {w[-1]:.0f} poniżej średniej 200 sesji ({s200:.0f}): rynek w trendzie spadkowym')
        if ch20 < -5: sc -= 1; op.append(f'WIG {ch20:.1f}% w 20 sesji: wyraźna korekta')
    def ser(n): return [r['value'] for r in c.execute('select value from makro where seria=? order by date desc limit 130', (n,))][::-1]
    ref = ser('STOPA_REF')
    if ref: op.append(f'stopa referencyjna NBP {ref[-1]:.2f}%' + (' (obniżki wspierają giełdę)' if len(ref) > 100 and ref[-1] < ref[0] else ''))
    usd = ser('USDPLN')
    if len(usd) > 60: op.append(f'USD/PLN {usd[-1]:.3f} ({(usd[-1] / usd[-60] - 1) * 100:+.1f}% w 60 dni)')
    return {'score': sc, 'rezim': 'sprzyjający' if sc >= 1 else 'ryzyko' if sc <= -1 else 'neutralny', 'opis': op}

def ocena(c, isin):
    t = tech(c, isin); f = fund(c, isin); return {'isin': isin, 'techniczna': t, 'fundamentalna': f, 'razem': t['score'] + f['score'], 'termin_raportu': termin_raportu(c, isin, 10)}

@router.get('/makro')
def api_makro(): return makro(portfel.conn())

@router.get('/{isin}')
def api_ocena(isin: str): return ocena(portfel.conn(), isin)

"""Ocena punktowa spolki 0-100 z jawnymi skladnikami. Opis danych, nie rekomendacja."""
import math

def _c(x): return max(0.0, min(100.0, x))
def _avg(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v)) if v else None

def ocen(r):
    n = lambda k: r.get(k) if isinstance(r.get(k), (int, float)) else None
    strata = r.get('netto_zn') == 'strata'
    stare = bool(r.get('wyn_stare'))
    # wyniki
    w = []
    if not stare:
        if n('przych_rr') is not None: w.append(_c(50 + n('przych_rr') * 2.5))
        if n('netto_rr') is not None: w.append(_c(50 + n('netto_rr') * 0.8))
        if n('marza_n') is not None: w.append(_c(n('marza_n') * 4))
    wy = _avg(w)
    if wy is not None and strata: wy = round(wy * 0.5)
    # wycena
    v = []
    if n('pe') is not None and n('pe') > 0: v.append(_c(100 - (n('pe') - 5) * 4))
    if n('pb') is not None and n('pb') > 0: v.append(_c(100 - (n('pb') - 0.5) * 28))
    if n('div') is not None: v.append(_c(n('div') * 15))
    wc = _avg(v)
    # trend
    t = []
    if n('sma200') is not None: t.append(_c(50 + n('sma200') * 2.5))
    if n('m3') is not None: t.append(_c(50 + n('m3') * 1.5))
    if n('m12') is not None: t.append(_c(50 + n('m12') * 0.8))
    tr = _avg(t)
    # komunikaty
    k = None
    if r.get('kom30') is not None:
        k = 50 + 25 * ((n('skup30') or 0) > 0) + 15 * ((n('umowa14') or 0) > 0) + 15 * ((n('ins_k30') or 0) > 0) - 15 * ((n('ins_s30') or 0) > 0) - 10 * ((n('emisja90') or 0) > 0)
        k = round(_c(k))
    # ryzyko (wyzej = spokojniej)
    q = []
    if n('vol') is not None: q.append(_c(100 - (n('vol') - 15) * (100 / 65)))
    if n('hi') is not None: q.append(_c(100 + n('hi') * 2))
    if n('turn') is not None and n('turn') > 0: q.append(_c((math.log10(n('turn') * 1000) - 3) * 33))   # turn w tys. zl -> zl: 1 tys. zl = 0 pkt, ok. 1 mln zl = 100
    ry = _avg(q)
    if ry is not None and (strata or stare): ry = round(ry * 0.7)
    gr = {'wyniki': wy, 'wycena': wc, 'trend': tr, 'komunikaty': k, 'ryzyko': ry}
    got = [x for x in gr.values() if x is not None]
    # komunikaty bez danych fundamentalnych nie daja oceny
    ogol = round(sum(got) / len(got)) if len([x for x in (wy, wc, tr, ry) if x is not None]) >= 2 else None
    return {'rat': ogol, 'rat_w': wy, 'rat_v': wc, 'rat_t': tr, 'rat_k': k, 'rat_r': ry}

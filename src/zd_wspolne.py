"""Wspolne funkcje eksperymentow 9.12.2026. TYLKO ODCZYT: baza otwierana w trybie ro, panele kopiowane do katalogu roboczego.
Katalog roboczy: zmienna AUDYT_TMP (domyslnie /tmp/audyt_gielda). Wyniki: AUDYT_TMP/wyniki_*.json"""
import os, sys, shutil, sqlite3, math, datetime
import numpy as np
PROJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import tempfile
TMP = os.environ.get('AUDYT_TMP') or tempfile.mkdtemp(prefix='zd_')   # swiezy katalog: panel kopiowany za kazdym razem
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def db():
    return sqlite3.connect('file:' + os.path.join(PROJ, 'dane', 'gielda.db') + '?mode=ro', uri=True, timeout=60)

def panel(nc=False):
    """Kopia panelu (cache npz z produkcji) w katalogu roboczym; nie przebudowuje i nie zapisuje w dane/."""
    f = 'panel_nc.npz' if nc else 'panel.npz'; dst = os.path.join(TMP, f)
    if not os.path.exists(dst): shutil.copy(os.path.join(PROJ, 'dane', f), dst)
    z = np.load(dst, allow_pickle=True); P = {k: z[k] for k in z.files}
    P['dates_s'] = [str(d) for d in P['dates']]; return P

def winsor(v, p=1.0):
    v = np.asarray(v, float); lo, hi = np.nanpercentile(v, [p, 100 - p]); return np.clip(v, lo, hi)

def cl_stats(vals, clusters):
    """Srednia, blad std klastrowany (klaster = data zdarzenia lub tydzien), t, p (przybl. normalne), mediana, trafnosc."""
    v = np.asarray(vals, float); ok = np.isfinite(v); v = v[ok]; cl = np.asarray(clusters)[ok]; n = len(v)
    if n < 10: return None
    mu = v.mean(); e = v - mu; g = {}
    for c_, x in zip(cl, e): g[c_] = g.get(c_, 0.0) + x
    G = len(g); se = math.sqrt(sum(s * s for s in g.values()) * G / max(G - 1, 1)) / n
    t = mu / se if se > 0 else 0.0
    return {'n': n, 'klastrow': G, 'srednia': mu, 'se': se, 't': t, 'p': math.erfc(abs(t) / math.sqrt(2)), 'mediana': float(np.median(v)), 'trafnosc': float((v > 0).mean())}

def fdr(ps, q=0.10):
    ps = np.asarray(ps); idx = np.argsort(ps); m = len(ps); ok = np.zeros(m, bool); k = 0
    for r, i in enumerate(idx, 1):
        if ps[i] <= q * r / m: k = r
    ok[idx[:k]] = True; return ok

def week(d): y, w, _ = datetime.date.fromisoformat(d).isocalendar(); return f'{y}-{w:02d}'

def spread_ar(P):
    """Estymator spreadu Abdi-Ranaldo (2017) z close/high/low, macierz dzienna 2*sqrt(max(E[(c-eta)(c-eta_next)],0)) liczony kroczaco 60 sesji (w ulamku)."""
    pos = lambda a: np.log(np.where(a > 0, a, np.nan))
    c = pos(P['close']); h = pos(P['high']); l = pos(P['low']); eta = (h + l) / 2
    x = (c[:-1] - eta[:-1]) * (c[:-1] - eta[1:]); x = np.where(np.abs(x) < 0.05, x, np.nan); x = np.vstack([x, np.full((1, x.shape[1]), np.nan)])
    from backtest import rolling_mean
    m = rolling_mean(x, 60); return 2 * np.sqrt(np.maximum(m, 0))

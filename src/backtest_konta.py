"""Backtest zgodny z kontami demo (krok 7 planu 9.12.2026): te same reguly co konto, nie co silnik sygnalowy.
- spolki wybiera Radar (te same wagi i filtry profilu; bez skladowych SUE i zdarzen ESPI, bo brak historii punkt-w-czasie),
- wejscie w transzach (dni_transz, wagi) po kursie zamkniecia, ograniczone gotowka; pozycje spoza top sprzedawane (klient stosuje rekomendacje radar_wypadl),
- stop od sredniej ceny wejscia wykonywany po cenie stopu lub po otwarciu przy luce, cel zysku po cenie celu lub otwarciu przy luce; stop ma pierwszenstwo, gdy w tym samym dniu dotkniete oba,
- koszt na strone: prowizja 30 pb + pol spreadu wg plynnosci, panel z wycofanymi spolkami (jak karta strategii).
Uzycie: python3 backtest_konta.py demo_10k  -> dane/karty/<nazwa>.konto.json"""
import os, sys, json, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); PROJ = os.path.join(HERE, '..'); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(PROJ, 'web'))
from backtest import factor, metrics, _py
from karta_strategii import panel, z_delisted, roczne
import radar

def spread_bps(turn_k): return 0.14 if turn_k >= 5000 else 0.5 if turn_k >= 1000 else 0.71 if turn_k >= 100 else 1.83

def run_konto(sp, profil, start=None, end=None, stop_on=True, tp_on=True, Q=None, hamulec=None, trail=None):
    """hamulec: None albo (wspolczynnik 0-1 skalujacy nowe zakupy i cele, gdy WIG pod srednia 200 sesji)."""
    pr = radar.PROFILE[profil]; Q = Q or z_delisted(panel())[0]; dates = Q['dates_s']; T, N = Q['tr'].shape
    tr = Q['tr']; adj = np.where(Q['close'] > 0, tr / Q['close'], np.nan)
    op = np.where(np.isnan(Q['opn']), tr, Q['opn'] * adj); hi_p = np.where(np.isnan(Q['high']), tr, Q['high'] * adj); lo_p = np.where(np.isnan(Q['low']), tr, Q['low'] * adj)
    turn60 = factor(Q, 'turn', 60); vol = factor(Q, 'vol', 120); mom = factor(Q, 'mom', 250, 20); hi52 = factor(Q, 'hi', 250)
    ar = np.abs(tr[1:] / tr[:-1] - 1); ar = np.vstack([np.full((1, N), np.nan), ar]); mx = np.full((T, N), np.nan)
    for t in range(21, T): mx[t] = np.nanmax(ar[t - 20:t + 1], axis=0) if np.isfinite(ar[t - 20:t + 1]).any() else np.nan
    stop = sp.get('stop_loss_pct') if stop_on else None; tp = sp.get('cel_zysku_pct') if tp_on else None; we = sp.get('wejscie', {}); dn = list(we.get('dni_transz', [0])); wg = list(we.get('wagi', [1.0])); n_top = int(sp.get('top_n', pr['n'])); rb = int(sp.get('rebalance_days', 21))
    lastp = np.full(N, np.nan); wi = Q['idx'][:, list(Q['idx_names']).index('WIG')]; sma = np.full(T, np.nan)
    for t in range(200, T): sma[t] = np.nanmean(wi[t - 199:t + 1])
    def score(t):
        ok = (turn60[t] >= pr['obrot']) & (Q['close'][t] >= 1.0) & ~np.isnan(vol[t]) & ~np.isnan(tr[t])
        if not pr.get('nc'): ok &= ~np.isnan(mom[t]) & ~np.isnan(hi52[t])
        if ok.sum() < 12: return None
        m_ = np.nan_to_num(mom[t], nan=0.0); h_ = np.nan_to_num(hi52[t], nan=1.0); mxt = mx[t]; ok &= ~np.isnan(mxt)
        ok &= ~(vol[t] >= np.nanpercentile(vol[t][ok], 80)) & ~(mxt >= np.nanpercentile(mxt[ok], 90))
        if ok.sum() < 12: return None
        z = lambda x: radar._z(x, ok); w = pr['w']
        s = w['vol'] * z(-vol[t]) + w['mom'] * z(m_) + w['hi'] * z(h_) + w.get('lot', 0.0) * z(-mxt)
        return np.where(ok, s, -np.inf)
    t0 = max(260, next((i for i, d in enumerate(dates) if start and d >= start), 260)); t1 = next((i for i, d in enumerate(dates) if end and d > end), T) - 1
    hwm = np.zeros(N); cash = 1.0; qty = np.zeros(N); entry = np.zeros(N); pend = {}; sells = set(); eq = []; nstop = ntp = nbuy = 0; turn_sum = 0.0; hn = []
    for t in range(t0, t1 + 1):
        px = tr[t]; fin = np.isfinite(px); lastp = np.where(fin, px, lastp)
        c_side = np.array([(30 + spread_bps(x if np.isfinite(x) else 0) * 100 / 2) / 1e4 for x in turn60[t]]) if qty.any() or pend else None
        # 1) stop / cel zysku
        for i in np.where(qty > 0)[0]:
            if not fin[i]: continue
            fill = None; e = entry[i]; lvl = e * (1 - stop / 100) if stop else 0.0
            if trail: lvl = max(lvl, hwm[i] * (1 - trail / 100))
            if lvl > 0 and lo_p[t, i] <= lvl: fill = min(op[t, i], lvl); nstop += 1
            elif tp and hi_p[t, i] >= e * (1 + tp / 100): fill = max(op[t, i], e * (1 + tp / 100)); ntp += 1
            if fill: cash += qty[i] * fill * (1 - c_side[i]); turn_sum += qty[i] * fill; qty[i] = 0
        for i in np.where(qty > 0)[0]:
            if fin[i]: hwm[i] = max(hwm[i], hi_p[t, i])
        # 2) sprzedaz pozycji spoza top (zaplanowana na wczoraj)
        for i in list(sells):
            if qty[i] > 0 and fin[i]: cash += qty[i] * px[i] * (1 - c_side[i]); turn_sum += qty[i] * px[i]; qty[i] = 0
        sells = set()
        # 3) transze kupna zaplanowane na dzis
        for (i, val) in pend.pop(t, []):
            if not fin[i] or px[i] <= 0: continue
            v = min(val, cash / (1 + c_side[i]))
            if v < 1e-6: continue
            q = v / px[i]; cash -= v * (1 + c_side[i]); turn_sum += v; entry[i] = (entry[i] * qty[i] + px[i] * q) / (qty[i] + q); hwm[i] = max(hwm[i], px[i]) if qty[i] > 0 else px[i]; qty[i] += q; nbuy += 1
        e_now = cash + float(np.sum(qty[qty > 0] * lastp[qty > 0])); eq.append(e_now); hn.append(int((qty > 0).sum()))
        # 4) rebalans: wybor Radaru, plan transz, wypadajace do sprzedazy jutro
        if (t - t0) % rb == 0 and t + 1 <= t1:
            sc = score(t)
            if sc is not None:
                top = [j for j in np.argsort(-sc)[:n_top] if np.isfinite(sc[j])]
                if top:
                    wgt = 1.0 / len(top) * (hamulec if hamulec is not None and wi[t] < sma[t] else 1.0); target = set(top)
                    for i in np.where(qty > 0)[0]:
                        if i not in target: sells.add(i)
                    for i in top:
                        need = max(0.0, wgt * e_now - qty[i] * lastp[i] if qty[i] > 0 else wgt * e_now)
                        for d_, w_ in zip(dn, wg):
                            if t + 1 + d_ <= t1: pend.setdefault(t + 1 + d_, []).append((i, need * w_))
    v = np.array(eq); bi = list(Q['idx_names']).index('WIG'); b = Q['idx'][t0:t1 + 1, bi]
    bench = np.where(np.isnan(b), np.nan, b / b[np.isfinite(b)][0]) if np.isfinite(b).sum() > len(b) * .8 else None
    m = metrics(v, bench, hn, turn_sum / max(1e-9, v.mean()), len(v), 0.0)
    return {'dates': dates[t0:t1 + 1], 'equity': v.tolist(), 'bench': None if bench is None else [None if x != x else float(x) for x in bench], 'metrics': m, 'stopy': nstop, 'cele_zysku': ntp, 'zakupy': nbuy}

def test_hamulca(nazwa):
    sp = json.load(open(os.path.join(PROJ, 'strategie', nazwa + '.json'))); profil = sp.get('radar_profil', '100k'); Q = z_delisted(panel())[0]; out = {}
    for lab, kw in (('bez hamulca', {}), ('hamulec 50%', {'hamulec': 0.5}), ('hamulec 0% (bez nowych zakupow)', {'hamulec': 0.0})):
        row = {}
        for okno, (a, b) in (('cały okres', (None, None)), ('2018-2022', (None, '2022-12-31')), ('2023-2026', ('2023-01-01', None))):
            m = run_konto(sp, profil, start=a, end=b, Q=Q, **kw)['metrics']; row[okno] = {'cagr_pct': m['cagr_pct'], 'max_obsuniecie_pct': m['max_obsuniecie_pct'], 'sharpe': m['sharpe']}
        out[lab] = row
    return out

def karta_konta(nazwa):
    t0 = time.time(); sp = json.load(open(os.path.join(PROJ, 'strategie', nazwa + '.json'))); profil = sp.get('radar_profil', '100k'); Q = z_delisted(panel())[0]
    r = run_konto(sp, profil, Q=Q); r0 = run_konto(sp, profil, stop_on=False, tp_on=False, Q=Q); ro = roczne(r); m = r['metrics']; m0 = r0['metrics']
    out = {'strategia': nazwa, 'wygenerowano': time.strftime('%Y-%m-%d %H:%M'), 'okres': f"{r['dates'][0]} - {r['dates'][-1]}", 'profil_radaru': profil,
           'cagr_pct': m['cagr_pct'], 'cagr_wig_pct': m.get('cagr_wig_pct'), 'sharpe': m['sharpe'], 'max_obsuniecie_pct': m['max_obsuniecie_pct'], 'obrot_roczny_pct': m.get('obrot_roczny_pct'), 'srednia_liczba_spolek': m['srednia_liczba_spolek'],
           'stopy_wyzwolone': r['stopy'], 'cele_zysku_wyzwolone': r['cele_zysku'], 'zakupy_transz': r['zakupy'], 'roczne': ro, 'lata_lepsze_od_wig': f"{sum(1 for v in ro.values() if v['wig'] is not None and v['strategia'] > v['wig'])}/{len(ro)}",
           'bez_stopu_i_celu': {'cagr_pct': m0['cagr_pct'], 'max_obsuniecie_pct': m0['max_obsuniecie_pct'], 'sharpe': m0['sharpe']},
           'uwagi': 'Radar bez SUE i zdarzen ESPI (brak historii punkt-w-czasie); wagi radaru ustalone z gory, czesciowo in-sample; kursy dzienne (otwarcie/min/max) zamiast tikow; wycofane spolki wyceniane po ostatnim kursie (optymistyczne).', 'czas_s': round(time.time() - t0)}
    json.dump(out, open(os.path.join(PROJ, 'dane', 'karty', nazwa + '.konto.json'), 'w'), ensure_ascii=False, indent=1); return out

if __name__ == '__main__' and len(sys.argv) > 2 and sys.argv[2] == 'hamulec':
    r = {n: test_hamulca(n) for n in (sys.argv[1].split(','))}; json.dump(r, open(os.path.join(PROJ, 'dane', 'wyniki', 'hamulec.json'), 'w'), ensure_ascii=False, indent=1); print(json.dumps(r, ensure_ascii=False, indent=1))
elif __name__ == '__main__':
    o = karta_konta(sys.argv[1]); print(json.dumps({k: o[k] for k in o if k not in ('uwagi',)}, ensure_ascii=False))

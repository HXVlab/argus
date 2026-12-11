"""Automatyczne wyszukiwanie strategii (zaczatek 'AI uklada strategie'): losowe/ewolucyjne probkowanie specyfikacji, trzy okresy:
uczenie (wybor kandydatow), walidacja (odsiew), holdout (ostatnie 2 lata, tylko raport, nigdy nie uzywany do wyboru). Uczciwie pokazuje przeuczenie.
Uzycie: python3 szukaj.py [liczba_prob] [seed]"""
import sys, os, json, random, time, copy
import numpy as np
from backtest import run
from panel import build
HERE = os.path.dirname(os.path.abspath(__file__)); RD = os.path.join(HERE, '..', 'dane', 'wyniki')
FACT = {'mom': [21, 63, 126, 189, 252], 'rev': [5, 10, 21], 'vol': [20, 60, 120], 'sma': [50, 100, 200], 'hi': [126, 252], 'rsi': [14], 'turn': [60]}

def sample(rng):
    k = rng.choice([1, 2, 2, 3]); fs = rng.sample(['mom', 'rev', 'vol', 'sma', 'hi', 'rsi'], k); sig = []
    for f in fs:
        d = 1 if f in ('mom', 'rev', 'hi', 'sma') else -1
        if f in ('vol', 'rsi') and rng.random() < .3: d = -d
        s = {'factor': f, 'lb': rng.choice(FACT[f]), 'skip': 21 if f == 'mom' and rng.random() < .4 else 0, 'w': rng.choice([0.5, 1, 1, 1.5]), 'dir': d}; sig.append(s)
    fl = []
    if rng.random() < .5: fl.append({'factor': 'sma', 'lb': rng.choice([100, 200]), 'op': '>', 'value': 1.0})
    if rng.random() < .2: fl.append({'factor': 'mom', 'lb': 252, 'op': '>', 'value': 0.0})
    return {'name': 'auto', 'signals': sig, 'filters': fl, 'top_n': rng.choice([8, 10, 15, 20, 30]), 'rebalance_days': rng.choice([10, 21, 42, 63]), 'weighting': rng.choice(['equal', 'equal', 'inv_vol']), 'stop_loss_pct': rng.choice([None, None, 10, 15, 20]), 'universe': {'min_turnover_k': rng.choice([200, 500, 1000])}}

def periods(P):
    d = P['dates']; n = len(d); return str(d[n - 252]), str(d[n - 504])    # holdout start, validation start

def main(n=200, seed=1):
    P = build(); rng = random.Random(seed); hs, vs = periods(P); rows = []; t0 = time.time()
    for i in range(n):
        sp = sample(rng); a = run({**sp, 'end': vs}, P)
        if 'metrics' not in a: continue
        rows.append({'spec': sp, 'train': a['metrics']}); 
    rows.sort(key=lambda r: -r['train']['sharpe']); top = rows[:25]; out = []
    for r in top:
        v = run({**r['spec'], 'start': vs, 'end': hs}, P); h = run({**r['spec'], 'start': hs}, P); full = run(r['spec'], P)
        if 'metrics' not in v or 'metrics' not in h: continue
        r['valid'] = v['metrics']; r['holdout'] = h['metrics']; r['full'] = full['metrics']; out.append(r)
    robust = [r for r in out if r['valid']['sharpe'] > 0.6 * r['train']['sharpe'] and r['valid'].get('przewaga_nad_wig_pp', -1) is not None and r['valid'].get('przewaga_nad_wig_pp', -1) > 0]
    res = {'czas': time.strftime('%Y-%m-%d %H:%M'), 'prob': n, 'okresy': {'holdout_od': hs, 'walidacja_od': vs}, 'top_uczenie': out, 'odporne': robust, 'uwaga': 'Wybor na uczeniu, odsiew na walidacji, holdout tylko do oceny. Przy setkach prob najlepszy bywa dziełem przypadku: ufaj tylko tym, ktore wygrywaja na holdoucie bez dopasowania.',
           'srednie': {'uczenie_sharpe_top25': round(float(np.mean([r['train']['sharpe'] for r in out])), 2) if out else None, 'holdout_sharpe_top25': round(float(np.mean([r['holdout']['sharpe'] for r in out])), 2) if out else None}}
    os.makedirs(RD, exist_ok=True); json.dump(res, open(os.path.join(RD, 'szukaj_%s.json' % time.strftime('%Y%m%d_%H%M')), 'w'), ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o))
    print('prob', len(rows), 'czas', round(time.time() - t0), 's | srednie Sharpe top25: uczenie', res['srednie']['uczenie_sharpe_top25'], 'holdout', res['srednie']['holdout_sharpe_top25'], '| odpornych', len(robust))
    for r in robust[:5]: print(' ', json.dumps(r['spec'], ensure_ascii=False)[:200], 'holdout CAGR', r['holdout']['cagr_pct'], 'vs WIG', r['holdout'].get('cagr_wig_pct'))

if __name__ == '__main__': main(int(sys.argv[1]) if len(sys.argv) > 1 else 200, int(sys.argv[2]) if len(sys.argv) > 2 else 1)

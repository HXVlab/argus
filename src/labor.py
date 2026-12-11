"""Laboratorium strategii: uruchamia specyfikacje JSON (strategie/*.json lub od AI), liczy walidacje (uczenie/test), podatek, symulacje przyszlosci i zapisuje wyniki do dane/wyniki/.
Uzycie: python3 labor.py all | python3 labor.py spec plik.json | python3 labor.py grid plik.json 'top_n=5,10,20' 'signals.0.lb=63,126,252' """
import sys, os, json, glob, copy, itertools, time
import numpy as np
from backtest import run, bootstrap, DEFAULT
from panel import build
HERE = os.path.dirname(os.path.abspath(__file__)); SD = os.path.join(HERE, '..', 'strategie'); RD = os.path.join(HERE, '..', 'dane', 'wyniki')
SPLIT_YEARS = 3   # ostatnie 3 lata = okres testowy (poza dopasowaniem)

def split_date(P):
    d = P['dates']; return str(d[max(0, len(d) - 252 * SPLIT_YEARS)])

def evaluate(spec, P=None, fan=True):
    P = P or build(); sd = split_date(P); name = spec.get('name', 'strategia')
    full = run(spec, P)
    if 'error' in full: return full
    tr = run({**spec, 'end': sd}, P); te = run({**spec, 'start': sd}, P); tx = run({**spec, 'tax': True}, P)
    out = {'name': name, 'opis': spec.get('opis', ''), 'spec': full['spec'], 'dates': full['dates'], 'equity': full['equity'], 'bench': full['bench'], 'metrics': full['metrics'], 'metrics_uczenie': tr.get('metrics'), 'metrics_test': te.get('metrics'), 'metrics_po_podatku': tx.get('metrics'), 'podzial': sd, 'stworzono': time.strftime('%Y-%m-%d %H:%M')}
    if fan and len(full['equity']) > 300: out['symulacja_przyszlosci'] = bootstrap(full['equity'])
    return out

def set_path(spec, path, val):
    cur = spec; parts = path.split('.')
    for p in parts[:-1]: cur = cur[int(p)] if p.isdigit() else cur[p]
    cur[parts[-1] if not parts[-1].isdigit() else int(parts[-1])] = val

def grid(spec, axes, P=None):
    """axes: {'top_n':[5,10], 'signals.0.lb':[63,126]} -> lista wynikow (uczenie vs test) i wybor najlepszego na uczeniu z jego miejscem w ttescie (kontrola przeuczenia)."""
    P = P or build(); sd = split_date(P); keys = list(axes); rows = []
    for combo in itertools.product(*[axes[k] for k in keys]):
        sp = copy.deepcopy(spec)
        for k, v in zip(keys, combo): set_path(sp, k, v)
        a = run({**sp, 'end': sd}, P); b = run({**sp, 'start': sd}, P)
        if 'metrics' not in a or 'metrics' not in b: continue
        rows.append({'parametry': dict(zip(keys, combo)), 'sharpe_uczenie': a['metrics']['sharpe'], 'cagr_uczenie': a['metrics']['cagr_pct'], 'sharpe_test': b['metrics']['sharpe'], 'cagr_test': b['metrics']['cagr_pct'], 'przewaga_test_pp': b['metrics'].get('przewaga_nad_wig_pp')})
    if not rows: return {'wiersze': []}
    best = max(rows, key=lambda r: r['sharpe_uczenie']); order = sorted(rows, key=lambda r: -r['sharpe_test']); rank = order.index(best) + 1
    return {'wiersze': rows, 'najlepszy_na_uczeniu': best, 'jego_miejsce_w_tescie': f'{rank} z {len(rows)}', 'uwaga': 'Jesli najlepszy na uczeniu jest slaby w tescie, wynik jest przeuczony.'}

def save(res):
    os.makedirs(RD, exist_ok=True); json.dump(res, open(os.path.join(RD, res['name'] + '.json'), 'w'), ensure_ascii=False)

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'all'; P = build(True)
    if cmd == 'all':
        for f in sorted(glob.glob(os.path.join(SD, '*.json'))):
            spec = json.load(open(f)); r = evaluate(spec, P); 
            if 'error' in r: print(spec['name'], r['error']); continue
            save(r); m = r['metrics']; print(f"{r['name']:<18} CAGR {m['cagr_pct']:>6}%  WIG {m.get('cagr_wig_pct')}  Sharpe {m['sharpe']}  maxDD {m['max_obsuniecie_pct']}%  test CAGR {r['metrics_test']['cagr_pct']}%", flush=True)
    elif cmd == 'spec':
        spec = json.load(open(sys.argv[2])); r = evaluate(spec, P); save(r); print(json.dumps(r['metrics'], ensure_ascii=False, indent=1))
    elif cmd == 'grid':
        spec = json.load(open(sys.argv[2])); axes = {}
        for a in sys.argv[3:]: k, v = a.split('='); axes[k] = [json.loads(x) for x in v.split(',')]
        print(json.dumps(grid(spec, axes, P), ensure_ascii=False, indent=1))

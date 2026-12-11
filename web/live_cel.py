"""Sterowanie skanerem na zywo: operator wskazuje spolke lub sektor, widok /static/live.html robi 'rozpoznanie' i sklada raport z danych bazy."""
import os, sys, time, json, sqlite3, datetime, re
from fastapi import APIRouter
HERE = os.path.dirname(os.path.abspath(__file__)); DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
sys.path.insert(0, os.path.join(HERE, '..', 'src'))
from heatmapa import makro, MAKRO
import live as L
router = APIRouter(prefix='/api/live')
CEL = {'id': 0, 'typ': None, 'klucz': None, 'ts': 0, 'etykieta': ''}
GRUPY = [g for g, _ in MAKRO] + ['Pozostałe']

def _c():
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row; return c

def _norm(s): return re.sub(r'\s+', ' ', (s or '').lower().strip())

def _znajdz(q):
    qn = _norm(q); out = []
    if not qn: return out
    for g in GRUPY:
        if qn in _norm(g) or qn in _norm('sektor ' + g): out.append({'typ': 'sektor', 'klucz': g, 'etykieta': g})
    c = _c()
    for r in c.execute("select isin, ticker, coalesce(short, name) nm, name, coalesce(rynek,'GPW') rynek from companies where ticker is not null"):
        t, n = _norm(r['ticker']), _norm(r['nm'] + ' ' + (r['name'] or ''))
        if t == qn: sc = 0
        elif t.startswith(qn): sc = 1
        elif qn in n: sc = 2
        else: continue
        out.append({'typ': 'spolka', 'klucz': r['ticker'], 'etykieta': f"{r['ticker']} · {r['nm']}", 'sc': sc + (3 if r['rynek'] == 'NC' else 0)})
    out.sort(key=lambda o: o.get('sc', -1)); return out[:12]

@router.get('/cel/szukaj')
def szukaj(q: str = ''): return {'wyniki': _znajdz(q), 'grupy': GRUPY}

@router.get('/cel/ustaw')
def ustaw(q: str = '', typ: str = '', klucz: str = ''):
    if typ and klucz: w = {'typ': typ, 'klucz': klucz, 'etykieta': klucz}
    else:
        r = _znajdz(q)
        if not r: return {'ok': False, 'blad': 'nie znaleziono'}
        w = r[0]
    CEL.update(id=CEL['id'] + 1, typ=w['typ'], klucz=w['klucz'], etykieta=w['etykieta'], ts=time.time()); return {'ok': True, **CEL}

@router.get('/cel')
def cel(): return CEL

def _ret(hist, dni):
    """zmiana % od `dni` kalendarzowych wstecz wzgledem ostatniego zamkniecia; hist=[(date, close)] rosnaco"""
    if len(hist) < 2: return None
    ld = datetime.date.fromisoformat(hist[-1][0]); cut = (ld - datetime.timedelta(days=dni)).isoformat()
    base = next((c for d, c in reversed(hist) if d <= cut), None)
    return round((hist[-1][1] / base - 1) * 100, 1) if base else None

def _snap():
    try:
        day, rows = L._snapshot_all(); return day, {r['isin']: r for r in rows}
    except Exception: return None, {}

def _dolacz(hist, day, snap_row):
    """dopisz dzisiejszy kurs srodsesyjny jako ostatni punkt, jesli nowszy niz ostatnie zamkniecie"""
    if day and snap_row and snap_row.get('last') and hist and day > hist[-1][0]: return hist + [(day, snap_row['last'])]
    return hist

def _czytane(cm, day, n=28):
    dz = [m for m in cm if day and m['dt'] == day]; reszta = [m for m in cm if m not in dz]
    return dz[:12] + _probka(reszta, max(0, n - len(dz[:12])))

def _sma(v, n): return sum(v[-n:]) / n if len(v) >= n else None

def _trend(hist):
    """kierunek trendu dla okien 20/50/200 sesji: cena vs srednia i nachylenie sredniej (10 sesji wstecz)"""
    cl = [h[1] for h in hist]; out = {}
    for n in (20, 50, 200):
        m = _sma(cl, n); m0 = _sma(cl[:-10], n)
        if m is None or m0 is None: out[n] = None; continue
        odl = round((cl[-1] / m - 1) * 100, 1); sl = m > m0 * 1.002, m < m0 * 0.998
        out[n] = {'odl': odl, 'dir': 1 if (cl[-1] > m and not sl[1]) else -1 if (cl[-1] < m and not sl[0]) else 0}
    return out

def _wig3m(c):
    q = [(r[0], r[1]) for r in c.execute("select date, close from index_quotes where name='WIG20' and close>0 order by date")]
    return _ret(q, 91) if len(q) > 60 else None

def _udz(v):
    v = [z for z in v if z is not None]; return round(sum(1 for z in v if z > 0) / len(v) * 100) if len(v) >= 5 else None

def _comms(c, isins, od, lim=400):
    q = ','.join('?' * len(isins))
    rows = c.execute(f"select r.geru_id, r.published_at, r.title, r.isin, k.cat kc, k.dir kd, k.metoda km from reports r left join klasa k using(geru_id) where r.isin in ({q}) and r.published_at>=? order by r.published_at desc limit {lim}", (*isins, od)).fetchall()
    out = []
    for r in rows:
        if r['kc']: cat, d, m = r['kc'], r['kd'] or 0, r['km']
        else:
            import klasyfikuj as K; cat, d, m = K.klasyfikuj(r['title'])
        out.append({'dt': r['published_at'][:10], 'isin': r['isin'], 'cat': L.PL.get(cat, cat), 'd': d, 'r': 'AI' if m == 'ai' else 'REGUŁA', 'ti': (r['title'] or '')[:90]})
    return out

def _probka(cm, n):
    if len(cm) <= n: return cm
    st = len(cm) / n; return [cm[int(i * st)] for i in range(n)]

def _kat(comms):
    k = {}
    for m in comms: k[m['cat']] = k.get(m['cat'], 0) + 1
    return sorted(k.items(), key=lambda z: -z[1])[:7]

@router.get('/rozpoznanie')
def rozpoznanie(typ: str, klucz: str):
    c = _c(); last = c.execute('select max(date) from quotes').fetchone()[0]; sday, snap = _snap()
    if sday and sday > last: last = sday
    od365 = (datetime.date.fromisoformat(last) - datetime.timedelta(days=365)).isoformat(); od90 = (datetime.date.fromisoformat(last) - datetime.timedelta(days=90)).isoformat()
    if typ == 'spolka':
        r = c.execute("select * from companies where ticker=?", (klucz,)).fetchone()
        if not r: return {'ok': False}
        hist = [(d, cl) for d, cl in c.execute('select date, close from quotes where isin=? and close>0 order by date', (r['isin'],))]
        hist = _dolacz(hist, sday, snap.get(r['isin']))
        if len(hist) < 5: return {'ok': False, 'blad': 'za malo notowan'}
        yr = [h for h in hist if h[0] >= od365]; ser = [h[1] for h in yr][::max(1, len(yr) // 120)]
        if ser[-1] != yr[-1][1]: ser.append(yr[-1][1])
        cm = _comms(c, [r['isin']], od365)
        ins_b = sum(1 for m in cm if m['cat'] == 'insider kupuje'); ins_s = sum(1 for m in cm if m['cat'] == 'insider sprzedaje')
        # reakcja na komunikaty tej spolki: zmiana kursu od zamkniecia dnia komunikatu (przyblizenie) do +5 sesji
        idx = {d: i for i, (d, _) in enumerate(hist)}; reak = []
        for m in cm:
            if m['d'] == 0 and m['cat'] not in ('umowa', 'dywidenda'): continue
            i = idx.get(m['dt'])
            if i is None or i + 5 >= len(hist) or i < 1: continue
            reak.append({'dt': m['dt'], 'cat': m['cat'], 'ti': m['ti'][:60], 'r5': round((hist[i + 5][1] / hist[i][1] - 1) * 100, 1)})
        reak.sort(key=lambda z: -abs(z['r5']))
        hi = max(h[1] for h in yr); lo = min(h[1] for h in yr)
        cl_all = [h[1] for h in hist]; off = len(hist) - len(yr); stp = max(1, len(yr) // 120)
        sma50 = [round(sum(cl_all[max(0, off + i - 49): off + i + 1]) / len(cl_all[max(0, off + i - 49): off + i + 1]), 2) for i in range(0, len(yr), stp)]
        if (len(yr) - 1) % stp: sma50.append(round(sum(cl_all[-50:]) / len(cl_all[-50:]), 2))
        tr = _trend(hist); w3 = _wig3m(c)
        marks = []
        for m in cm[:60]:
            j = next((k for k, h in enumerate(yr) if h[0] >= m['dt']), None)
            if j is not None: marks.append({'p': round(j / max(1, len(yr) - 1), 3), 'd': m['d'], 'cat': m['cat']})
        return {'ok': True, 'typ': 'spolka', 'tk': r['ticker'], 'name': r['short'] or r['name'], 'sector': r['sector'], 'grupa': makro(r['sector']), 'rynek': r['rynek'] or 'GPW', 'ostatni': last, 'kurs': hist[-1][1],
                'r1d': (snap[r['isin']]['chg'] if r['isin'] in snap else _ret(hist, 1)), 'dzis': bool(r['isin'] in snap), 'dzis_kom': sum(1 for m in cm if m['dt'] == sday), 'r1m': _ret(hist, 30), 'r3m': _ret(hist, 91), 'r1r': _ret(hist, 365), 'hi': hi, 'lo': lo, 'poz52': round((hist[-1][1] - lo) / (hi - lo) * 100) if hi > lo else None,
                'cap': r['market_cap_mln'], 'pe': r['pe'], 'pb': r['pb'], 'dy': r['div_yield'], 'series': ser, 'sma50': sma50, 'trend': tr, 'wig3m': w3, 'marks': marks, 'n_kom': len(cm), 'kat': _kat(cm), 'ins_b': ins_b, 'ins_s': ins_s,
                'skup': sum(1 for m in cm if m['cat'] == 'skup akcji'), 'dyw': sum(1 for m in cm if m['cat'] == 'dywidenda'), 'ostatnie': cm[:6], 'czytane': _czytane(cm, sday), 'reak': reak[:3], 'ai': sum(1 for m in cm if m['r'] == 'AI'), 'regula': sum(1 for m in cm if m['r'] == 'REGUŁA')}
    if typ == 'sektor':
        cs = [r for r in c.execute("select isin, ticker, coalesce(short,name) nm, sector, market_cap_mln cap, coalesce(rynek,'GPW') rynek from companies where ticker is not null") if r['rynek'] == 'GPW' and makro(r['sector']) == klucz]
        if not cs: return {'ok': False}
        rows = []
        for r in cs:
            hist = [(d, cl) for d, cl in c.execute('select date, close from quotes where isin=? and date>=? and close>0 order by date', (r['isin'], (datetime.date.fromisoformat(od365) - datetime.timedelta(days=20)).isoformat()))]
            hist = _dolacz(hist, sday, snap.get(r['isin']))
            if len(hist) < 20 or hist[-1][0] < (datetime.date.fromisoformat(last) - datetime.timedelta(days=10)).isoformat(): continue
            _t = _trend(hist); rows.append({'t50': (_t[50] or {}).get('odl'), 't200': (_t[200] or {}).get('odl'), 'tk': r['ticker'], 'name': r['nm'], 'cap': r['cap'] or 0, 'r1d': (snap[r['isin']]['chg'] if r['isin'] in snap else _ret(hist, 1)), 'r1m': _ret(hist, 30), 'r3m': _ret(hist, 91), 'r1r': _ret(hist, 365), 'isin': r['isin']})
        cm = _comms(c, [r['isin'] for r in cs], od90, 1500); tk = {r['isin']: r['ticker'] for r in cs}
        def avg(k, w=False):
            v = [(x[k], x['cap']) for x in rows if x[k] is not None and abs(x[k]) < 300]
            if not v: return None
            return round(sum(a * (b if w else 1) for a, b in v) / (sum(b for a, b in v) if w else len(v)), 1) if (not w or sum(b for a, b in v)) else None
        srt = sorted([x for x in rows if x['r3m'] is not None and x['cap'] >= 100 and abs(x['r3m']) < 400], key=lambda z: -z['r3m'])
        ins = {}
        for m in cm:
            if m['cat'] in ('insider kupuje', 'insider sprzedaje'): ins[tk[m['isin']]] = ins.get(tk[m['isin']], 0) + (1 if m['d'] > 0 else -1)
        akt = {}
        for m in cm: akt[tk[m['isin']]] = akt.get(tk[m['isin']], 0) + 1
        return {'ok': True, 'typ': 'sektor', 'nazwa': klucz, 'ostatni': last, 'n': len(rows), 'spolki': sorted(rows, key=lambda z: -z['cap'])[:40], 'r1d': avg('r1d'), 'r1m': avg('r1m'), 'r3m': avg('r3m'), 'r1r': avg('r1r'), 'r3m_w': avg('r3m', True),
                'trend': {'p50': _udz([x['t50'] for x in rows]), 'p200': _udz([x['t200'] for x in rows]), 'p3m': _udz([x['r3m'] for x in rows]), 'p1m': _udz([x['r1m'] for x in rows])}, 'wig3m': _wig3m(c), 'top': srt[:3], 'dol': srt[-3:][::-1], 'n_kom': len(cm), 'kat': _kat(cm), 'ins_b': sum(1 for m in cm if m['cat'] == 'insider kupuje'), 'ins_s': sum(1 for m in cm if m['cat'] == 'insider sprzedaje'),
                'skup': sum(1 for m in cm if m['cat'] == 'skup akcji'), 'dyw': sum(1 for m in cm if m['cat'] == 'dywidenda'), 'aktywne': sorted(akt.items(), key=lambda z: -z[1])[:4], 'ostatnie': [dict(m, tk=tk[m['isin']]) for m in cm if m['d'] != 0][:6], 'czytane': [dict(m, tk=tk[m['isin']]) for m in _czytane(cm, sday)], 'dzis_kom': sum(1 for m in cm if m['dt'] == sday)}
    return {'ok': False}

# ===== czytnik dokumentu: prawdziwy komunikat + wyciagniete liczby + ocena =====
import random as _rnd
import wyciag as W
import klasyfikuj as K
MNOZ = {'mld': 1e9, 'mln': 1e6, 'tys': 1e3}
def _znajdz_frag(b, val, aprox=1e-6):
    """span w tekscie, ktory po sparsowaniu daje wartosc val (z jednostka mln/tys i walutą/akcjami)"""
    if val is None: return None
    for m in re.finditer(r'(' + W.NUM + r')(?:\s*(mld|mln|tys\.?))?(?:\s*(?:z[łl]otych|z[łl]|PLN|EUR|euro|USD|akcji|akcje|akcj\w*|%))?', b, re.I):
        v = W.num(m.group(1))
        if v is None: continue
        u = (m.group(2) or '').lower().rstrip('.'); v *= MNOZ.get(u, 1)
        if abs(v - val) <= max(abs(val) * 1e-6, 0.0051): return (m.start(), m.end())
    return None

def _przychody_rok(c, isin):
    """Przychody z ostatnich 4 kwartalow (tabela hist, tys. zl -> zl); None gdy brak kompletu 4 kwartalow."""
    rows = c.execute("select okres, wartosc from hist where isin=? and typ='Q' and pozycja='przychody' and wartosc is not null order by okres desc limit 4", (isin,)).fetchall()
    if len(rows) < 4: return None
    s = sum(r[1] for r in rows)
    return s * 1000 if s > 0 else None

def _zl(v): return f'{v / 1e9:.2f} mld'.replace('.', ',') if v >= 1e9 else f'{v / 1e6:.1f} mln'.replace('.', ',') if v >= 1e6 else f'{round(v):,}'.replace(',', ' ')

def _wyniki_zap(c, gid):
    """czy komunikat o wynikach ma tytul zapowiadajacy wyniki i spolka ma historie r/r w tabeli hist"""
    r = c.execute('select title, isin from reports where geru_id=?', (gid,)).fetchone()
    if not r or not r['isin'] or not re.search(r'szacun|wst[ęe]pn|wyniki finans|przychod', r['title'] or '', re.I) or re.search(r'prognoz', r['title'] or '', re.I): return False
    H = historia(r['isin']); return bool(H and H.get('kwartaly'))


@router.get('/dokument')
def dokument(id: int = 0):
    c = _c(); last = c.execute('select max(date) from quotes').fetchone()[0]
    if not id:
        od = (datetime.date.fromisoformat(last) - datetime.timedelta(days=60)).isoformat()
        rows = c.execute("select r.geru_id, r.isin, w.typ, w.dane from wyciag w join reports r using(geru_id) where r.published_at>=? and r.isin is not null", (od,)).fetchall()
        good = []
        for r in rows:
            d = json.loads(r['dane'])
            if r['typ'] == 'skup' and d.get('ilosc', 0) >= 50 and d.get('cena') and (d.get('data') or '') >= od: good.append((r['geru_id'], r['typ']))
            elif r['typ'] == 'umowa' and not d.get('charakter') and d.get('kwota') and d.get('pewnosc') in ('przy słowie kluczowym', 'jedyna w tekście') and not d.get('kwalifikator') and d.get('waluta') == 'PLN' and _przychody_rok(c, r['isin']): good.append((r['geru_id'], r['typ']))
            elif r['typ'] == 'insider' and d.get('rodzaj') in ('zakup', 'zbycie') and d.get('rola'): good.append((r['geru_id'], r['typ']))
            elif r['typ'] == 'wyniki' and _wyniki_zap(c, r['geru_id']): good.append((r['geru_id'], r['typ']))
            elif r['typ'] == 'dywidenda' and d.get('na_akcje') and not d.get('od_zaleznej') and (d.get('dzien_dywidendy') or d.get('wyplata')): good.append((r['geru_id'], r['typ']))
        if not good: return {'ok': False}
        tw = [g for g in good if g[1] != 'insider']; id = _rnd.choice(tw if tw and _rnd.random() < .8 else good)[0]
    r = c.execute("select r.geru_id, r.title, r.body, r.published_at, r.isin, co.ticker, coalesce(co.short, co.name) nm, w.typ, w.dane, k.cat, k.dir, k.metoda from reports r left join wyciag w using(geru_id) left join klasa k using(geru_id) left join companies co on co.isin=r.isin where r.geru_id=?", (id,)).fetchone() if id > 0 else SKAN.get(id)
    if not r: return {'ok': False}
    if id > 0 and r['typ'] == 'insider':
        try:
            ip = c.execute('select * from insider_pdf where geru_id=? order by ts desc limit 1', (id,)).fetchone()
            if ip and ip['ilosc'] and ip['cena']:
                dd = json.loads(r['dane']) if r['dane'] else {}
                dd.update({'ilosc': ip['ilosc'], 'cena': ip['cena'], 'waluta': ip['waluta'], 'wartosc': ip['wartosc'], 'transakcje': json.loads(ip['transakcje'] or '[]'), 'zmiana': bool(ip['zmiana']), 'powod_zmiany': ip['powod'], 'data_transakcji': ip['data_od'], 'osoba': ip['osoba'] or dd.get('osoba'), 'rola': ip['rola'] or dd.get('rola'), 'rodzaj': {'nabycie': 'zakup', 'zbycie': 'zbycie', 'darowizna/spadek': 'darowizna / spadek', 'opcje/program': 'program motywacyjny', 'objęcie': 'objęcie / emisja', 'zamiana': 'zamiana'}.get(ip['charakter'], dd.get('rodzaj'))})
                import skan_mar as SM
                dd['kontekst'] = SM.kontekst({'isin': r['isin'], 'isin_baza': r['isin'], 'osoba': dd.get('osoba'), 'wartosc': ip['wartosc'], 'ilosc': ip['ilosc'], 'cena': ip['cena'], 'waluta': ip['waluta'], 'data_transakcji': ip['data_od']}, geru=id)
                r = dict(r); r['dane'] = json.dumps(dd, ensure_ascii=False)
        except Exception as e: print('merge pdf blad', str(e)[:100])
    b = r['body'] or ''; i0 = b.find('Treść raportu:'); b = b[i0 + 15:] if i0 >= 0 else b; b = re.sub(r'\s+', ' ', b); d = json.loads(r['dane']) if r['dane'] else {}; typ = r['typ'] or 'inne'; pola = []; frags = []
    def add(label, val, txt, kv=None, jedn=''):
        fr = _znajdz_frag(b, kv) if kv is not None else None
        pola.append({'l': label, 'v': txt, 'i': len(frags) if fr else None})
        if fr: frags.append(fr)
    ocena, uzas, stresz = 0, '', ''
    if typ == 'inne':
        add('Rodzaj komunikatu', None, L.PL.get(r['cat'], r['cat']) if r['cat'] else 'nieklasyfikowany'); add('Data publikacji', None, r['published_at'][:16]); add('Odczyt liczb', None, 'brak (komunikat bez ustrukturyzowanych liczb)')
        ocena = {'pozytywny': 1, 'negatywny': -1}.get(r['dir'], r['dir'] if isinstance(r['dir'], int) else 0); uzas = 'Komunikat bez wyciągniętych liczb: pokazujemy treść i kategorię nadaną regułami, bez własnej oceny skali.'; stresz = f"{r['ticker'] or ''}: {(r['title'] or '')[:60]}"
    elif (typ == 'umowa' and not d.get('kwota')) or (typ == 'skup' and not (d.get('ilosc') and d.get('cena'))) or (typ == 'dywidenda' and not d.get('na_akcje')): return {'ok': False}   # brak pewnych liczb: nie pokazujemy
    if typ == 'skup':
        add('Liczba akcji', None, f"{d['ilosc']:,.0f}".replace(',', ' ') + ' szt.', d.get('ilosc'))
        add('Średnia cena', None, f"{d['cena']:.2f}".replace('.', ',') + ' ' + (d.get('waluta') or 'zł').replace('PLN', 'zł'), d.get('cena'))
        if d.get('wartosc'): add('Wartość', None, '≈ ' + _zl(d['wartosc']) + ' ' + (d.get('waluta') or 'zł').replace('PLN', 'zł'))
        if d.get('proc_kapitalu'): add('Udział w kapitale', None, f"{d['proc_kapitalu']}".replace('.', ',') + '%', d.get('proc_kapitalu'))
        if d.get('data'): add('Data', None, d['data'])
        ocena = 0 if (d.get('proc_kapitalu') is not None and d['proc_kapitalu'] < 0.01) else 1; uzas = 'Spółka skupuje własne akcje: popyt ze strony emitenta; sygnał pozytywny, ale skala (udział w kapitale) decyduje o znaczeniu.'
        stresz = f"{r['ticker'] or ''} skupiła {d['ilosc']:,.0f} akcji własnych po średnio {d['cena']:.2f} zł".replace(',', ' ').replace('.', ',')
    elif typ == 'umowa':
        add('Kwota umowy' if not d.get('kwalifikator') else 'Kwota umowy (' + d['kwalifikator'] + ')', None, _zl(d['kwota']) + ' ' + d.get('waluta', 'PLN') + (' ' + d['netto_brutto'] if d.get('netto_brutto') else ''), d.get('kwota'))
        fin = bool(re.search(r'po[żz]yczk|kredyt|obligacj|gwarancj|zabezpiecz|por[ęe]czen|leasing|akcji serii|obj[ęe]ci|aneks|limit|zastaw|akredytyw', (r['title'] or '') + ' ' + b[:900], re.I))
        rev = None if fin else _przychody_rok(c, r['isin']); proc = None
        if rev and d.get('waluta') == 'PLN': proc = d['kwota'] / rev * 100 / (1.23 if d.get('netto_brutto') == 'brutto' else 1)   # brutto (z VAT) vs przychody netto
        if proc is not None and proc <= 100: add('Przychody roczne spółki', None, _zl(rev) + ' PLN'); add('Umowa to', None, f"{proc:.1f}".replace('.', ',') + '% przychodów rocznych')
        if fin: ocena, uzas = 0, 'Umowa finansowa (pożyczka, kredyt, gwarancja lub emisja): wpływ zależy od kosztu, celu i zabezpieczeń, których komunikat nie opisuje w liczbach: ocena neutralna.'
        elif proc is not None and proc > 100: ocena, uzas = 0, 'Kwota przekracza roczne przychody spółki z bazy: albo umowa jest wyjątkowa, albo mamy błąd odczytu lub jednostek: nie oceniamy jej jako pozytywnej.'
        elif proc is None: ocena, uzas = 0, 'Nie mamy przychodów rocznych tej spółki w bazie, więc skali umowy nie oceniamy.'
        elif proc >= 2: ocena, uzas = 1, f"Umowa warta {proc:.1f}% rocznych przychodów: istotna dla spółki, ocena pozytywna (marża i terminy nie są znane z komunikatu)."
        else: ocena, uzas = 0, f"Umowa warta tylko {proc:.1f}% rocznych przychodów: mała wobec skali spółki, ocena neutralna."
        uzas = uzas.replace('.', ',', 1) if False else uzas
        stresz = f"{r['ticker'] or ''} zawiera umowę na ok. {_zl(d['kwota'])} {d.get('waluta', 'PLN')}"
    elif typ == 'wyniki':
        # tekst komunikatu to tylko zapowiedz (liczby z tekstu sa niepewne: audyt); pewne liczby bierzemy z ostatniego raportu (tabela hist)
        H = historia(r['isin']) or {}; Lq = (H.get('kwartaly') or [None])[-1]
        add('Komunikat', None, 'wstępne wyniki / szacunek' if re.search(r'szacun|wst[ęe]pn', r['title'] or '', re.I) else 'informacja o wynikach lub przychodach')
        if Lq:
            fm = lambda v: f"{v / 1000:,.1f}".replace(',', ' ').replace('.', ',') + ' mln'
            add('Ostatni raport kwartalny', None, Lq['okres'])
            for k, lab in (('przychody', 'Przychody w tym kw.'), ('netto', 'Zysk netto w tym kw.')):
                if Lq.get(k) is None: continue
                rr, op = Lq.get(k + '_rr'), Lq.get(k + '_opis'); ch = (('+' if rr > 0 else '') + f"{rr:.1f}".replace('.', ',') + '% r/r') if rr is not None else (op or '')
                add(lab, None, fm(Lq[k]) + (' (' + ch + ')' if ch else ''))
        ocena = 0; uzas = 'Spółka zapowiada wyniki, ale liczby z tekstu komunikatu nie są tu odczytywane automatycznie (zbyt duże ryzyko pomyłki). Pokazujemy ostatni raport okresowy i jego zmianę r/r; liczby oficjalne pojawią się w raporcie okresowym.'
        stresz = f"{r['ticker'] or ''}: komunikat o wynikach"
    elif typ == 'dywidenda':
        add('Dywidenda na akcję', None, f"{d['na_akcje']:.2f}".replace('.', ',') + ' zł' + (' (zaliczka)' if d.get('zaliczka') else ''), d.get('na_akcje'))
        if d.get('kwota_laczna'): add('Kwota łączna', None, _zl(d['kwota_laczna']) + ' zł', d.get('kwota_laczna'))
        if d.get('dzien_dywidendy'): add('Dzień ustalenia praw', None, d['dzien_dywidendy'])
        if d.get('wyplata'): add('Termin wypłaty', None, d['wyplata'])
        kurs = c.execute('select close from quotes where isin=? and close>0 order by date desc limit 1', (r['isin'],)).fetchone()
        if kurs and d['na_akcje'] < kurs['close'] and not d.get('od_zaleznej'): add('Stopa dywidendy (do kursu)', None, f"{d['na_akcje'] / kurs['close'] * 100:.1f}".replace('.', ',') + '% (kurs ' + f"{kurs['close']:.2f}".replace('.', ',') + ' zł)')
        pol = bool(re.search(r'wniosek|wnioskuj|rekomend|propon', (r['title'] or '') + ' ' + b[:300], re.I))
        if d.get('od_zaleznej'): add('Uwaga', None, 'dywidenda w spółce zależnej, nie od emitenta')
        ocena = 0 if d.get('od_zaleznej') else 1; uzas = ('Zarząd proponuje dywidendę: dopiero wniosek, decyduje walne zgromadzenie.' if pol else 'Wypłata dywidendy lub zaliczki dla akcjonariuszy: przepływ gotówki do akcjonariuszy; kurs po dniu ustalenia praw zwykle spada o jej wartość.')
        stresz = f"{r['ticker'] or ''}: dywidenda {d['na_akcje']:.2f} zł na akcję".replace('.', ',')
    else:
        add('Rodzaj transakcji', None, d.get('rodzaj', '?')); add('Rola', None, d.get('rola') or 'nie podano')
        if d.get('osoba'): add('Osoba', None, d['osoba'])
        if d.get('data_transakcji'): add('Data transakcji', None, d['data_transakcji'])
        if d.get('ilosc') and d.get('cena'):
            add('Ilość', None, f"{d['ilosc']:,.0f}".replace(',', ' ') + ' szt.', d.get('ilosc')); add('Cena', None, f"{d['cena']:.2f}".replace('.', ',') + ' ' + (d.get('waluta') or 'zł'), d.get('cena'))
            tx = d.get('transakcje') or []
            if len(tx) > 1:
                for i_, x_ in enumerate(tx[:4]): add(f'Transakcja {i_ + 1}', None, f"{x_['ilosc']:,.0f} × {x_['cena']:.2f}".replace(',', ' ').replace('.', ',') + ' (' + (x_.get('data') or '?')[5:] + ')')
            if d.get('wartosc'): add('Wartość łącznie' if len(tx) > 1 else 'Wartość transakcji', None, '≈ ' + _zl(d['wartosc']) + ' ' + (d.get('waluta') or 'zł'))
            if d.get('zmiana'): add('Powiadomienie', None, 'korekta wcześniejszego')
            if d.get('miejsce'): add('Miejsce', None, d['miejsce'])
            for kl, kv in d.get('kontekst', []): add(kl, None, kv)
        else: add('Ilość i cena', None, 'w załączniku PDF (wgraj PDF przyciskiem Skanuj PDF)')
        ocena = {'zakup': 1, 'zbycie': -1}.get(d.get('rodzaj'), 0)
        uzas = {'zakup': 'Zakup akcji na rynku przez osobę z kierownictwa: zwykle czytany jako zaufanie do spółki; skala nieznana (załącznik).', 'zbycie': 'Sprzedaż akcji przez osobę z kierownictwa: bywa sygnałem ostrożności, ale też celów prywatnych; skala nieznana.'}.get(d.get('rodzaj'), 'Objęcie akcji, opcje lub darowizna to nie zakup za gotówkę na rynku: nie traktujemy tego jako sygnału.')
        if d.get('wartosc'):
            sk = dict(d.get('kontekst', [])).get('Skala wobec spółki'); uzas = re.sub(r'[;,]? ?skala nieznana( \(załącznik\))?\.?', '', uzas).rstrip(' .') + '. Wartość transakcji ≈ ' + _zl(d['wartosc']) + ' zł' + (', czyli ' + sk.split(' (')[0] + '.' if sk else '.')
        try:
            import skan_mar as _SM; wp = _SM.do_pln(c, d.get('wartosc'), d.get('waluta'), d.get('data_transakcji'))
        except Exception: wp = d.get('wartosc') if d.get('waluta') in (None, 'PLN') else None
        if wp is not None and wp < 5000 and d.get('rodzaj') in ('zakup', 'zbycie'):
            ocena = 0; uzas = f"Transakcja symboliczna (≈ {_zl(wp)} zł): tak mała kwota nie niesie sygnału o nastawieniu osoby, mimo formalnego powiadomienia."
        if d.get('zmiana'): uzas += ' To korekta wcześniejszego powiadomienia' + (': ' + d['powod_zmiany'] if d.get('powod_zmiany') else '.')
        stresz = f"{r['ticker'] or ''}: {d.get('rodzaj', 'transakcja')} ({d.get('rola') or 'osoba zarządcza'})" + (f", {d['ilosc']:,.0f} szt. po {d['cena']:.2f} zł".replace(',', ' ').replace('.', ',') if d.get('ilosc') and d.get('cena') else '')
    # okno tekstu wokol pierwszego fragmentu
    st = max(0, (min(f[0] for f in frags) if frags else 0) - 140); win = b[st:st + 620]; fr = [(a - st, e - st) for a, e in frags if a - st >= 0 and e - st <= len(win)]
    for p in pola:
        if p['i'] is not None and p['i'] >= len(fr): p['i'] = None
    return {'ok': True, 'id': id, 'tk': r['ticker'] or '?', 'name': r['nm'], 'data': r['published_at'][:16], 'tytul': r['title'], 'tekst': win, 'frag': fr, 'pola': pola, 'typ': typ, 'ocena': ocena, 'uzas': uzas, 'stresz': stresz, 'metoda': 'reguła (parser)', 'kat': L.PL.get(r['cat'], r['cat'])}

# ===== karta szczegolowa spolki (dla sceny na ekranie live) =====
FIN = {'przych': 'Przychody ze sprzedaży', 'ebitda': 'EBITDA', 'oper': 'Zysk/strata z działalności operacyjnej', 'netto': 'zysk/strata netto udziałowców jednostki dominującej', 'aktywa': 'AKTYWA', 'kw': 'Kapitał własny udziałowców podmiotu dominującego', 'zkr': 'Zobowiązania krótkoterminowe', 'cfo': 'Przepływy operacyjne', 'brutto': 'Zysk/strata brutto'}

@router.get('/szczegoly/{tk}')
def szczegoly(tk: str):
    base = rozpoznanie('spolka', tk)
    if not base.get('ok'): return base
    c = _c(); isin = c.execute('select isin from companies where ticker=?', (tk,)).fetchone()['isin']
    hist = [(d, cl) for d, cl in c.execute('select date, close from quotes where isin=? and close>0 order by date', (isin,))]
    sday, snap = _snap(); hist = _dolacz(hist, sday, snap.get(isin)); ld = hist[-1][0]
    ytd_cut = f'{int(ld[:4]) - 1}-12-31'; base_y = next((cl for d, cl in reversed(hist) if d <= ytd_cut), None)
    chs = [r[0] for r in c.execute('select change_pct from quotes where isin=? and change_pct is not null order by date desc limit 60', (isin,))]
    import statistics
    base['r1t'] = _ret(hist, 7); base['r6m'] = _ret(hist, 182); base['rytd'] = round((hist[-1][1] / base_y - 1) * 100, 1) if base_y else None
    base['vol60'] = round(statistics.pstdev(chs), 2) if len(chs) >= 20 else None
    tq = c.execute('select avg(turnover_k) from (select turnover_k from quotes where isin=? and turnover_k>0 order by date desc limit 20)', (isin,)).fetchone()[0]
    base['obrot_sr20'] = round(tq) if tq else None; base['obrot_dzis'] = snap[isin]['turn_k'] if isin in snap else None
    # finanse: wskazniki liczone w obrebie jednego okresu (niezalezne od jednostki), tylko ostatni raport
    fv = {}; okres = None
    for k, poz in FIN.items():
        r = c.execute('select okres, wartosc from finanse where isin=? and pozycja=? order by okres desc limit 1', (isin, poz)).fetchone()
        if r: fv[k] = r['wartosc']; okres = okres or r['okres']
    ex = {}
    for k, poz in {'roe': 'Stopa zwrotu z kapitału własnego (ROE)', 'roa': 'Stopa zwrotu z aktywów (ROA)', 'plyn_biez': 'Wskaźnik płynności bieżącej', 'plyn_szyb': 'Wskaźnik płynności szybkiej', 'obsluga': 'Wskaźnik obsługi zadłużenia', 'capex': 'Nabycie rzeczowych aktywów trwałych oraz wartości niematerialnych', 'zdl': 'Zobowiązania długoterminowe'}.items():
        r = c.execute('select wartosc from finanse where isin=? and pozycja=? order by okres desc limit 1', (isin, poz)).fetchone()
        if r: ex[k] = r['wartosc']
    def rat(a, b): return round(fv[a] / fv[b] * 100, 1) if fv.get(a) is not None and fv.get(b) else None
    base['fin'] = {'okres': okres, 'marza_ebitda': rat('ebitda', 'przych'), 'marza_oper': rat('oper', 'przych'), 'marza_netto': rat('netto', 'przych'), 'cfo_przych': rat('cfo', 'przych'), 'kw_aktywa': rat('kw', 'aktywa'), 'zkr_aktywa': rat('zkr', 'aktywa'), 'roe': ex.get('roe'), 'roa': ex.get('roa'), 'plyn_biez': ex.get('plyn_biez'), 'plyn_szyb': ex.get('plyn_szyb'), 'obsluga': ex.get('obsluga'), 'capex_przych': (round(abs(ex['capex']) / fv['przych'] * 100, 1) if ex.get('capex') and fv.get('przych') else None), 'zdl_aktywa': (round(ex['zdl'] / fv['aktywa'] * 100, 1) if ex.get('zdl') and fv.get('aktywa') else None), 'netto_znak': (1 if fv.get('netto', 0) > 0 else -1 if fv.get('netto', 0) < 0 else 0) if 'netto' in fv else None}
    # ranking w sektorze (tylko GPW, z notowaniem w ostatnich 10 dniach): zwrot 3M i kapitalizacja
    me = c.execute('select sector, market_cap_mln, coalesce(rynek,"GPW") rynek from companies where isin=?', (isin,)).fetchone(); grp = makro(me['sector']); rk = []
    for r in c.execute("select isin, ticker, market_cap_mln cap, sector from companies where ticker is not null and coalesce(rynek,'GPW')='GPW'"):
        if makro(r['sector']) != grp: continue
        h = [(d, cl) for d, cl in c.execute("select date, close from quotes where isin=? and date>=date(?, '-110 day') and close>0 order by date", (r['isin'], ld))]
        if len(h) > 20 and h[-1][0] >= (datetime.date.fromisoformat(ld) - datetime.timedelta(days=10)).isoformat(): rk.append((r['ticker'], r['cap'] or 0, _ret(h, 91)))
    r3 = sorted([z for z in rk if z[2] is not None], key=lambda z: -z[2]); cp = sorted(rk, key=lambda z: -z[1])
    base['ranking'] = {'grupa': grp, 'n': len(rk), 'poz_3m': next((i + 1 for i, z in enumerate(r3) if z[0] == tk), None), 'poz_cap': next((i + 1 for i, z in enumerate(cp) if z[0] == tk), None)}
    base['sektor_gpw'] = me['sector']; base['akcji'] = c.execute('select shares from companies where isin=?', (isin,)).fetchone()['shares']; base['debiut'] = c.execute('select listed_since from companies where isin=?', (isin,)).fetchone()['listed_since']
    base['hist'] = historia(isin)
    base['kom90'] = sum(1 for m in _comms(c, [isin], (datetime.date.fromisoformat(ld) - datetime.timedelta(days=90)).isoformat()))
    return base


def _rr(a, b):
    """zmiana r/r: (procent albo None, opis tekstowy gdy procent nie ma sensu)"""
    if a is None or b is None: return None, None
    if b > 0 and a >= 0: return round((a / b - 1) * 100, 1), None
    if b > 0 and a < 0: return None, 'strata po zysku'
    if b < 0 and a >= 0: return None, 'zysk po stracie'
    if b < 0 and a < 0: return None, 'mniejsza strata' if a > b else 'większa strata'
    return None, None


def historia(isin: str):
    """Historia rok do roku z tabeli hist (BiznesRadar): ostatnie 8 kwartalow + ten sam kwartal rok wczesniej, ostatnie lata, O4K."""
    c = _c()
    try: rows = c.execute('select typ, okres, pozycja, wartosc from hist where isin=?', (isin,)).fetchall()
    except Exception: return None
    if not rows: return None
    D = {}
    for r in rows: D.setdefault((r['typ'], r['okres']), {})[r['pozycja']] = r['wartosc']
    def pick(d, k):
        if k == 'przychody': return d.get('przychody') if d.get('przychody') is not None else d.get('przychody_banku')
        if k == 'netto': return d.get('netto_dominujacej') if d.get('netto_dominujacej') is not None else d.get('netto')
        return d.get(k)
    KEYS = ['przychody', 'ebit', 'ebitda', 'netto']
    def wiersz(typ, okres, prev):
        d = D.get((typ, okres), {}); p = D.get((typ, prev), {}); o = {'okres': okres}
        for k in KEYS:
            v, pv = pick(d, k), pick(p, k); o[k] = v; o[k + '_poprz'] = pv; rr, opis = _rr(v, pv); o[k + '_rr'] = rr; o[k + '_opis'] = opis
        return o
    qs = sorted([o for (t, o) in D if t == 'Q' and pick(D[(t, o)], 'przychody') is not None or (t == 'Q' and pick(D[(t, o)], 'netto') is not None)])
    ys = sorted([o for (t, o) in D if t == 'Y'])
    def prevq(o): y, q = o.split('/Q'); return f'{int(y) - 1}/Q{q}'
    q = [wiersz('Q', o, prevq(o)) for o in qs[-8:]]
    y = [wiersz('Y', o, str(int(o) - 1)) for o in ys if o.isdigit()][-6:]
    o4k = D.get(('Y', 'O4K')); out = {'kwartaly': q, 'lata': y, 'waluta': 'PLN' if isin.startswith('PL') else None}
    if o4k:
        last_y = max([o for o in ys if o.isdigit()], default=None)
        out['o4k'] = {k: pick(o4k, k) for k in KEYS}
        if last_y: out['o4k_vs_rok'] = {k: _rr(pick(o4k, k), pick(D[('Y', last_y)], k))[0] for k in KEYS}; out['o4k_rok'] = last_y
    return out if (q or y) else None


@router.get('/dokument/swiezy')
def dokument_swiezy(after: int = 0):
    """Swieze (ostatnie 3 h) komunikaty z wyciagnietymi liczbami, ktore warto pokazac na zywo; 'max' = najwiekszy dotychczasowy id (do inicjalizacji klienta)."""
    c = _c(); od = (datetime.datetime.now() - datetime.timedelta(hours=3)).strftime('%Y-%m-%d %H:%M:%S'); out = []; mx = 0
    for r in c.execute("select r.geru_id, r.published_at, w.typ, w.dane from wyciag w join reports r using(geru_id) where r.isin is not null order by r.geru_id desc limit 400"):
        d = json.loads(r['dane']); ok = False
        if r['typ'] == 'skup': ok = bool(d.get('ilosc', 0) >= 50 and d.get('cena'))
        elif r['typ'] == 'umowa': ok = bool(not d.get('charakter') and d.get('kwota') and d.get('pewnosc') in ('przy słowie kluczowym', 'jedyna w tekście') and not d.get('kwalifikator'))
        elif r['typ'] == 'wyniki': ok = bool(_wyniki_zap(c, r['geru_id']))
        elif r['typ'] == 'insider': ok = d.get('rodzaj') in ('zakup', 'zbycie') and bool(d.get('rola'))
        if not ok: continue
        mx = max(mx, r['geru_id'])
        if r['geru_id'] > after and r['published_at'] >= od: out.append(r['geru_id'])
    return {'max': mx, 'ids': sorted(out)[:3]}


# ===== tempo skanera: prawdziwe liczby (baza, wolumeny, przepustowosc parserow zmierzona na tym serwerze) =====
_TEMPO = {'ts': 0, 'bench': None}

def _bench():
    """przepustowosc: klasyfikacja tytulow i wyciaganie liczb z tresci (mierzone na zywo na prawdziwych komunikatach, cache 6 h)"""
    import time as _t, importlib.util, sys as _s, os as _o
    if _TEMPO['bench'] and _t.time() - _TEMPO['ts'] < 6 * 3600: return _TEMPO['bench']
    src = _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), '..', 'src')
    def load(n):
        sp = importlib.util.spec_from_file_location('argus_' + n, _o.path.join(src, n + '.py')); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
    kl, wy = load('klasyfikuj'), load('wyciag'); c = _c()
    ti = c.execute('select title, body, kind from reports order by geru_id desc limit 6000').fetchall()
    t0 = _t.time(); [kl.klasyfikuj(t, b, k) for t, b, k in ti]; kl_s = len(ti) / max(1e-6, _t.time() - t0)
    bd = c.execute("select r.title, r.body from reports r join klasa k using(geru_id) where k.cat in ('skup_akcji','umowa_znaczaca','dywidenda') and length(r.body)>200 order by r.geru_id desc limit 300").fetchall()
    t0 = _t.time()
    for t, b in bd: wy.skup(b, t); wy.umowa(b, t); wy.dywidenda(b, t)
    wy_s = len(bd) / max(1e-6, _t.time() - t0)
    _TEMPO['bench'] = {'klasyfikacja_s': int(kl_s), 'liczby_min': int(wy_s * 60)}; _TEMPO['ts'] = _t.time(); return _TEMPO['bench']

@router.get('/tempo')
def tempo():
    import statistics as _st
    c = _c(); b = _bench()
    baza = c.execute('select count(*), min(published_at) from reports').fetchone(); last = c.execute('select max(substr(published_at,1,10)) from reports').fetchone()[0]
    dzis = c.execute('select count(*) from reports where substr(published_at,1,10)=?', (last,)).fetchone()[0]
    dni = [r[0] for r in c.execute("select count(*) from reports where published_at>=date('now','-60 day') group by substr(published_at,1,10)") ]
    mx = c.execute("select max(n) from (select count(*) n from reports where published_at>=date('now','-60 day') group by substr(published_at,1,16))").fetchone()[0]
    return {'baza': baza[0], 'od': (baza[1] or '')[:10], 'dzien': last, 'dzis': dzis, 'sr_dzien': round(_st.mean(dni)) if dni else None, 'max_min': mx,
            'z_trescia': c.execute('select count(*) from reports where length(body)>200').fetchone()[0], 'klasyfikacja_s': b['klasyfikacja_s'], 'liczby_min': b['liczby_min'], 'poll_s': 90}


# ===== skan PDF na zywo: wgraj PDF -> pdftotext -> klasyfikacja i wyciag (te same reguly co dla komunikatow) -> Argus czyta =====
from fastapi import UploadFile, File
import subprocess, tempfile

try:
    _ci = sqlite3.connect(DB, timeout=30); _ci.execute('create table if not exists insider_pdf(sha text primary key, geru_id integer, powiazanie text, isin text, osoba text, rola text, charakter text, data_od text, data_do text, ilosc real, cena real, wartosc real, waluta text, zmiana integer, powod text, transakcje text, plik text, ts real)'); _ci.commit(); _ci.close()
except Exception as _e: print('insider_pdf init', _e)
SKAN = {}; _SK = {'n': 0}; SKDIR = os.path.join(HERE, '..', 'dane', 'skan_pdf')
MAXPDF = 15 * 1024 * 1024
_TYP = {'insider': 'insider', 'insider_kupno': 'insider', 'insider_sprzedaz': 'insider', 'skup_akcji': 'skup', 'umowa_znaczaca': 'umowa', 'szacunek_wynikow': 'wyniki', 'dywidenda': 'dywidenda'}


def _zapisz_insider_pdf(raw, fname, mar, isin):
    """Zapis wyniku do bazy w tle; baza bywa zajeta przez dlugie zadania, wiec ponawiamy."""
    import hashlib as _h
    shaf = _h.sha256(raw).hexdigest()[:16]
    for proba in range(8):
        try:
            cg = sqlite3.connect(DB, timeout=60)
            try:
                g = cg.execute('select report_id from attachments where name=? limit 1', (fname,)).fetchone(); pw = 'załącznik' if g else None
                if not g and mar.get('osoba'):
                    nz = mar['osoba'].split()[-1]; g = cg.execute("select r.geru_id from reports r join klasa k using(geru_id) where r.isin=? and k.cat like 'insider%' and r.body like ? order by r.published_at desc limit 1", (isin, '%' + nz[:-1] + '%')).fetchone(); pw = 'nazwisko' if g else None
                cg.execute('insert or replace into insider_pdf values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (shaf, g[0] if g else None, pw, isin, mar.get('osoba'), mar.get('stanowisko'), mar.get('charakter'), mar.get('data_transakcji'), mar.get('data_do'), mar.get('ilosc'), mar.get('cena'), mar.get('wartosc'), mar.get('waluta'), 1 if mar.get('zmiana') else 0, mar.get('powod_zmiany'), json.dumps(mar.get('transakcje'), ensure_ascii=False), fname, time.time()))
                # audyt bezp. 11.12: wgrany PDF NIE zmienia klasyfikacji komunikatu w bazie (zapis tylko do insider_pdf); poprawka klasyfikacji wymaga potwierdzenia usera
                cg.commit(); return True
            finally: cg.close()
        except Exception as e:
            print('insider_pdf proba', proba, str(e)[:60]); time.sleep(5)
    return False

@router.post('/skan')
async def skan(plik: UploadFile = File(...)):
    raw = await plik.read(MAXPDF + 1)
    if len(raw) > MAXPDF: return {'ok': False, 'blad': 'plik za duży (limit 15 MB)'}
    if not raw.startswith(b'%PDF'): return {'ok': False, 'blad': 'to nie jest plik PDF'}
    with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
        f.write(raw); f.flush()
        try: txt = subprocess.run(['pdftotext', '-layout', '-l', '12', f.name, '-'], capture_output=True, timeout=40).stdout.decode('utf8', 'ignore')
        except Exception: return {'ok': False, 'blad': 'nie udało się odczytać PDF'}
    b = re.sub(r'\s+', ' ', txt).strip()
    if len(b) < 80: return {'ok': False, 'blad': 'PDF bez warstwy tekstowej (skan obrazu): OCR niewdrożony'}
    lines = [l.strip() for l in txt.splitlines() if len(l.strip()) > 12]; title = (lines[0] if lines else plik.filename)[:160]
    cat, dr, met = K.klasyfikuj(title, b)
    typ = _TYP.get(cat); d = {}
    try:
        if typ == 'insider': d = W.insider(title, b)
        elif typ == 'skup': d = W.skup(b, title)
        elif typ == 'umowa': d = W.umowa(b, title)
        elif typ == 'wyniki': d = W.wyniki(b, title)
        elif typ == 'dywidenda': d = W.dywidenda(b, title)
    except Exception: d = {}
    mar = None
    if re.search(r'art\.? ?19|\bMAR\b|PDMR|obowi[ąa]zki zarz[ąa]dcze|persons discharging', b[:4000], re.I):
        import skan_mar as SM
        try: mar = SM.parse(txt)
        except Exception: mar = None
        if mar and (mar.get('cena') or mar.get('charakter') or mar.get('osoba')): typ = 'insider'; cat = 'insider'
        else: mar = None
    c = _c(); head = b[:1500].lower(); best = None
    for r in c.execute("select isin, ticker, coalesce(short, name) nm, name from companies"):
        for nme in {(r['nm'] or ''), (r['name'] or '').replace(' SPÓŁKA AKCYJNA', '').replace(' S.A.', '')}:
            n = nme.strip().lower()
            if len(n) >= 4 and n in head and (not best or len(n) > best[0]): best = (len(n), r['isin'], r['ticker'], r['nm'])
    if mar:
        if mar.get('isin'):
            r0 = c.execute('select isin, ticker, coalesce(short, name) nm from companies where isin=?', (mar['isin'],)).fetchone()
            if r0: best = (9, r0['isin'], r0['ticker'], r0['nm'])
        if best: mar['isin_baza'] = best[1]
        try: import skan_mar as SM; kt = SM.kontekst(mar)
        except Exception: kt = []
        rod = {'nabycie': 'zakup', 'zbycie': 'zbycie'}.get(mar.get('charakter'), mar.get('charakter') or 'nieustalony')
        d = {'rodzaj': rod, 'rola': mar.get('stanowisko'), 'osoba': mar.get('osoba'), 'data_transakcji': mar.get('data_transakcji'), 'rynkowy': rod in ('zakup', 'zbycie'), 'ilosc': mar.get('ilosc'), 'cena': mar.get('cena'), 'waluta': mar.get('waluta'), 'wartosc': mar.get('wartosc'), 'miejsce': mar.get('miejsce'), 'kontekst': kt, 'transakcje': mar.get('transakcje'), 'zmiana': mar.get('zmiana'), 'powod_zmiany': mar.get('powod_zmiany'), 'data_do': mar.get('data_do')}
    _SK['n'] += 1; sid = -_SK['n']
    SKAN[sid] = {'geru_id': sid, 'title': title, 'body': b, 'published_at': 'PDF · ' + (plik.filename or 'plik')[:40], 'isin': best[1] if best else None, 'ticker': best[2] if best else 'PDF', 'nm': best[3] if best else (plik.filename or 'plik'), 'typ': typ if (typ and d) else None, 'dane': json.dumps(d, ensure_ascii=False) if (typ and d) else None, 'cat': cat, 'dir': dr, 'metoda': met}
    for k in list(SKAN)[:-20]: SKAN.pop(k, None)
    if mar and best:
        import threading
        threading.Thread(target=_zapisz_insider_pdf, args=(raw, plik.filename, mar, best[1]), daemon=True).start()
    try:
        import hashlib; os.makedirs(SKDIR, exist_ok=True); h = hashlib.sha256(raw).hexdigest()[:16]
        if not os.path.exists(os.path.join(SKDIR, h + '.pdf')): open(os.path.join(SKDIR, h + '.pdf'), 'wb').write(raw)
        with open(os.path.join(SKDIR, 'skany.jsonl'), 'a') as jf: jf.write(json.dumps({'ts': time.time(), 'plik': plik.filename, 'sha': h, 'isin': best[1] if best else None, 'tk': best[2] if best else None, 'kat': cat, 'typ': typ if (typ and d) else None, 'dane': d}, ensure_ascii=False) + '\n')
    except Exception: pass
    return {'ok': True, 'id': sid, 'tytul': title, 'kat': L.PL.get(cat, cat), 'spolka': best[2] if best else None}

@router.get('/skany')
def skany(limit: int = 200):
    """Historia wgranych PDF-ow (dane/skan_pdf/skany.jsonl): wyciagniete pola do przegladu i eksportu."""
    f = os.path.join(SKDIR, 'skany.jsonl'); out = []
    if os.path.exists(f):
        for l in open(f, encoding='utf8'):
            try: out.append(json.loads(l))
            except Exception: pass
    out.reverse(); seen = set(); uniq = []
    for x in out:
        if x.get('sha') in seen: continue
        seen.add(x.get('sha')); uniq.append(x)
    return uniq[:limit]

@router.get('/pelny')
def pelny(id: int):
    """Pelny komunikat z bazy do okna 'Komunikat': naglowek, cala tresc, zalaczniki, klasyfikacja, dane z wgranego PDF."""
    c = _c()
    r = c.execute("select r.geru_id, r.published_at, r.kind, r.system, r.number, r.issuer, r.isin, r.title, r.body, co.ticker, k.cat, k.dir, k.metoda from reports r left join companies co on co.isin=r.isin left join klasa k using(geru_id) where r.geru_id=?", (id,)).fetchone()
    if not r: return {'ok': False}
    at = [dict(x) for x in c.execute('select name, url from attachments where report_id=?', (id,))]
    ip = c.execute('select osoba, rola, charakter, data_od, data_do, ilosc, cena, wartosc, waluta, zmiana, powod from insider_pdf where geru_id=? order by ts desc limit 1', (id,)).fetchone() if c.execute("select 1 from sqlite_master where name='insider_pdf'").fetchone() else None
    b = r['body'] or ''; i0 = b.find('Treść raportu:'); tr = b[i0 + 15:] if i0 >= 0 else b
    return {'ok': True, 'id': r['geru_id'], 'at': r['published_at'], 'kind': r['kind'], 'system': r['system'], 'number': r['number'], 'issuer': r['issuer'], 'ticker': r['ticker'], 'isin': r['isin'], 'title': r['title'], 'tresc': tr.strip(), 'zalaczniki': at, 'kat': L.PL.get(r['cat'], r['cat']), 'kier': r['dir'], 'pdf': dict(ip) if ip else None, 'gpw': f"https://www.gpw.pl/komunikat?geru_id={r['geru_id']}"}

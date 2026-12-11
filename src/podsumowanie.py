"""Podsumowanie sesji (analityczne, bez grafiki): rynek, ruchy na obrocie z dopasowanymi komunikatami (takze z poprzedniego wieczoru
po sesji), kupno insiderow, emisje/oferty, alerty zbieznosci (insider + emisja), komunikaty po sesji i podejrzane liczby parsera.
Uzycie: python3 podsumowanie.py [YYYY-MM-DD] [--print]  -> dane/podsumowania/<data>.md i .json. Tylko odczyt bazy (poza zapisem plikow)."""
import sqlite3, json, re, os, sys, statistics, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
OUT = os.path.join(HERE, '..', 'dane', 'podsumowania')
CLOSE = '17:05'
RX_EMISJA = re.compile(r'plasowani|przyspieszon\w+ budowani|ksi[ęe]g\w* popytu|ofert\w+ publiczn|emisj\w+ akcji|podwy[żz]szeni\w+ kapita[łl]|prawa poboru|subskrypcj', re.I)
# kolejnosc waznosci przy dobieraniu "wyjasnienia" ruchu
PRIO = ['emisja_akcji', 'szacunek_wynikow', 'raport_okresowy', 'umowa_znaczaca', 'skup_akcji', 'dywidenda', 'insider_kupno', 'spor_prawny', 'wniosek_pozytywny',
        'rezygnacja_zarzad', 'zmiana_udzialu', 'insider', 'zdarzenie_finansowe', 'inne']
SZUM = {'wza', 'zmiana_statutu', 'dobre_praktyki', 'termin_raportu', 'korekta_raportu', 'organizacyjne', 'inne_organizacyjne', 'kapital_rejestracja', 'rating_ocena'}
FX = {'USD': 'usdpln', 'EUR': 'eurpln'}


def _fmt_mln(k):
    return f'{k / 1000:,.1f} mln'.replace(',', ' ')


def _kiedy(pub, date, prev):
    d, t = pub[:10], pub[11:16]
    if d == date:
        return 'przed sesja' if t < '09:00' else ('po sesji' if t >= CLOSE else f'w trakcie sesji {t}')
    return 'wczoraj po sesji' if d == prev else d


def _kwota_pln(c, o, data):
    k, w = o.get('kwota'), o.get('waluta') or 'PLN'
    if k is None: return None
    if w == 'PLN': return k
    try:
        sys.path.insert(0, os.path.join(HERE, '..', 'web'))
        import skan_mar
        return skan_mar.do_pln(c, k, w, data)
    except Exception:
        return None


def build(date=None):
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=60); c.row_factory = sqlite3.Row
    date = date or c.execute('select max(date) from quotes where date<=date("now","localtime")').fetchone()[0]
    prev = c.execute('select max(date) from quotes where date<?', (date,)).fetchone()[0]
    co = {r['isin']: dict(r) for r in c.execute('select isin,ticker,name,shares,market_cap_mln from companies')}
    nm = lambda i: co.get(i, {}).get('ticker') or co.get(i, {}).get('name') or '?'
    R = {'data': date, 'poprzednia': prev}

    # --- rynek ---
    idx = {r['name']: (r['close'], r['change_pct']) for r in c.execute("select name,close,change_pct from index_quotes where date=? and name in ('WIG','WIG20','mWIG40','sWIG80','NCIndex','WIG-BANKI','WIG-ODZIEZ','WIG-ENERGIA','WIG-GORNICTWO','WIG-INFO')", (date,))}
    q = c.execute('select isin,close,change_pct,turnover_k from quotes where date=?', (date,)).fetchall()
    ch = [r['change_pct'] for r in q if r['change_pct'] is not None]
    tur = sum(r['turnover_k'] or 0 for r in q)
    dates = [r[0] for r in c.execute('select distinct date from quotes where date<? order by date desc limit 20', (date,))]
    hist = {d: s for d, s in c.execute(f"select date,sum(turnover_k) from quotes where date in ({','.join('?' * len(dates))}) group by date", dates)} if dates else {}
    avg_t = statistics.mean(hist.values()) if hist else None
    R['rynek'] = {'indeksy': idx, 'wzrosty': sum(x > 0 for x in ch), 'spadki': sum(x < 0 for x in ch), 'bez_zmian': sum(x == 0 for x in ch), 'obrot_mln': round(tur / 1000), 'obrot_sr20_mln': round(avg_t / 1000) if avg_t else None, 'spolek': len(q)}

    # --- komunikaty w oknie sesji (od zamkniecia poprzedniej do zamkniecia tej) i po sesji ---
    t0, t1 = f'{prev} {CLOSE}', f'{date} {CLOSE}'
    rep = [dict(r) for r in c.execute('select r.geru_id,r.published_at p,r.isin,r.title,coalesce(k.cat,"inne") cat,coalesce(k.dir,0) dir from reports r left join klasa k using(geru_id) where r.published_at>? and r.published_at<? and r.isin is not null order by r.published_at', (t0, (datetime.date.fromisoformat(date) + datetime.timedelta(days=1)).isoformat() + ' 09:00'))]
    okno = [r for r in rep if r['p'] <= t1]; po = [r for r in rep if r['p'] > t1]
    wy = {}
    for r in rep:
        w = c.execute('select typ,dane from wyciag where geru_id=?', (r['geru_id'],)).fetchone()
        if w:
            try: wy[r['geru_id']] = (w['typ'], json.loads(w['dane']))
            except Exception: pass

    # --- ruchy na obrocie ---
    med = {}
    for r in c.execute(f"select isin,turnover_k from quotes where date in ({','.join('?' * len(dates))})", dates) if dates else []:
        med.setdefault(r['isin'], []).append(r['turnover_k'] or 0)
    movers = []
    for r in q:
        i, chg, t = r['isin'], r['change_pct'], r['turnover_k'] or 0
        if chg is None or i not in co: continue
        m = statistics.median(med[i]) if i in med and len(med[i]) >= 5 else None
        rel = (t / m) if m and m > 0 else None
        if (t >= 2000 and abs(chg) >= 3) or (t >= 1000 and rel and rel >= 3 and abs(chg) >= 2) or (t >= 20000 and abs(chg) >= 2):
            movers.append({'isin': i, 'ticker': nm(i), 'zmiana': chg, 'kurs': r['close'], 'obrot_k': t, 'x_normy': round(rel, 1) if rel else None})
    movers.sort(key=lambda x: -x['obrot_k'])
    movers = movers[:14]
    for mv in movers:
        ev = [r for r in okno if r['isin'] == mv['isin'] and r['cat'] not in SZUM]
        ev.sort(key=lambda r: (PRIO.index(r['cat']) if r['cat'] in PRIO else 99, r['p']))
        mv['komunikaty'] = [{'kiedy': _kiedy(r['p'], date, prev), 'cat': r['cat'], 'dir': r['dir'], 'tytul': r['title'][:110]} for r in ev[:3]]

    R['ruchy'] = movers

    # --- insider kupno + emisje ---
    dmin = (datetime.date.fromisoformat(date) - datetime.timedelta(days=4)).isoformat()
    ins = []
    for r in c.execute("select r.geru_id,r.published_at p,r.isin,r.title from reports r join klasa k using(geru_id) where k.cat='insider_kupno' and r.published_at>? order by r.published_at desc", (t0,)):
        w = wy.get(r['geru_id'])
        ins.append({'isin': r['isin'], 'ticker': nm(r['isin']), 'kiedy': _kiedy(r['p'], date, prev), 'dane': w[1] if w and w[0] == 'insider' else {}, 'tytul': r['title'][:90]})
    R['insider_kupno'] = ins
    emi = []
    for r in rep:
        if r['cat'] == 'emisja_akcji' and RX_EMISJA.search(r['title']):
            b = c.execute('select body from reports where geru_id=?', (r['geru_id'],)).fetchone()[0] or ''
            n = None
            mm = re.search(r'nie wi[ęe]cej ni[żz]\s+([\d\.\s]{5,})\s+(?:nowych\s+)?akcji', b)
            if mm:
                try: n = int(re.sub(r'\D', '', mm.group(1)))
                except Exception: n = None
            sh = co.get(r['isin'], {}).get('shares')
            emi.append({'isin': r['isin'], 'ticker': nm(r['isin']), 'kiedy': _kiedy(r['p'], date, prev), 'tytul': r['title'][:120], 'akcji': n, 'proc_kapitalu': round(100 * n / sh, 1) if n and sh else None})
    R['emisje'] = emi
    # zbieznosc: kupno insidera w ostatnich 4 dniach + emisja/oferta w oknie lub po sesji
    ins4 = {r['isin']: r for r in c.execute("select r.isin,r.published_at p,r.title from reports r join klasa k using(geru_id) where k.cat='insider_kupno' and r.published_at>=?", (dmin,))}
    R['alerty'] = [{'ticker': e['ticker'], 'tekst': f"kupno insidera ({ins4[e['isin']]['p'][:10]}) a potem emisja/oferta ({e['kiedy']}): {e['tytul'][:80]}"} for e in emi if e['isin'] in ins4]

    # --- po sesji: na jutro ---
    jutro = []
    for r in po:
        if r['cat'] in SZUM: continue
        jutro.append({'ticker': nm(r['isin']), 'godz': r['p'][11:16], 'cat': r['cat'], 'dir': r['dir'], 'tytul': r['title'][:100], 'kurs': next((x['close'] for x in q if x['isin'] == r['isin']), None)})
    jutro.sort(key=lambda x: (PRIO.index(x['cat']) if x['cat'] in PRIO else 99, x['godz']))
    R['jutro'] = jutro[:16]

    # --- podejrzane liczby parsera ---
    podejrz = []
    for r in rep:
        w = wy.get(r['geru_id'])
        if not w or w[0] != 'umowa': continue
        mc = (co.get(r['isin'], {}).get('market_cap_mln') or 0) * 1e6
        kp = _kwota_pln(c, w[1], date)
        if kp and ((mc and kp > 3 * mc) or kp > 5e9):
            podejrz.append({'ticker': nm(r['isin']), 'kwota_pln_mln': round(kp / 1e6), 'kapitalizacja_mln': round(mc / 1e6) if mc else None, 'tytul': r['title'][:90]})
    R['podejrzane'] = podejrz
    # --- konta demo (wirtualne, rozne budzety) ---
    R['konta'] = []
    try:
        sys.path.insert(0, os.path.join(HERE, '..', 'web')); sys.path.insert(0, HERE)
        import portfel
        wig = {d: v for d, v in c.execute("select date,close from index_quotes where name='WIG'")}
        for p in c.execute("select id,name,created_at from portfolios where name like 'Konto demo%' order by id").fetchall():
            v = portfel.view(p['id']); curve = v.get('curve') or []
            start = datetime.date.fromtimestamp(p['created_at']).isoformat(); dep = v.get('deposited') or 0
            prevv = [pt['y'] for pt in curve if pt['x'] < date]
            dzien = round(100 * (v['total'] / prevv[-1] - 1), 2) if prevv and prevv[-1] else None
            w0 = wig.get(start) or wig.get(prev); w1 = wig.get(date)
            tr = [t for t in v.get('trades', []) if str(t.get('at', ''))[:10] == date]
            R['konta'].append({'nazwa': v['name'], 'start': start, 'wplacono': dep, 'wartosc': v['total'], 'wynik_proc': v.get('result_pct'), 'wynik_zl': v.get('result'), 'dzien_proc': dzien,
                'wig_od_startu_proc': round(100 * (w1 / w0 - 1), 2) if w0 and w1 else None, 'gotowka': v.get('cash'), 'max_dd': (v.get('stats') or {}).get('max_drawdown_pct'),
                'pozycje': [{'ticker': x['ticker'], 'proc': x['pnl_pct'], 'wartosc': x['value']} for x in sorted(v.get('positions', []), key=lambda x: -x['value']) if x['qty']],
                'transakcje_dnia': [{'ticker': t.get('ticker'), 'strona': t.get('side'), 'ilosc': t.get('qty'), 'cena': t.get('price')} for t in tr]})
    except Exception as e:
        R['konta_blad'] = str(e)
    c.close()
    return R


def render(R):
    L = []; a = L.append
    m = R['rynek']
    a(f"# Podsumowanie sesji {R['data']}\n")
    a('## Rynek')
    ix = ', '.join(f'{k} {v[1]:+.2f}%' for k, v in m['indeksy'].items())
    a(f'- Indeksy: {ix}' if ix else '- Indeksy: brak danych')
    sr = f" (srednia 20 sesji: {m['obrot_sr20_mln']} mln)" if m['obrot_sr20_mln'] else ''
    a(f"- Szerokosc: rosnie {m['wzrosty']}, spada {m['spadki']}, bez zmian {m['bez_zmian']} ({m['spolek']} spolek). Obrot {m['obrot_mln']} mln zl{sr}.\n")
    a('## Ruchy na obrocie i ich przyczyny')
    if not R['ruchy']: a('- brak istotnych ruchow')
    for x in R['ruchy']:
        nr = f", {x['x_normy']}x normy" if x['x_normy'] else ''
        a(f"- **{x['ticker']}** {x['zmiana']:+.1f}% (kurs {x['kurs']}, obrot {_fmt_mln(x['obrot_k'])}{nr})")
        if not x['komunikaty']:
            wig = (R['rynek']['indeksy'].get('WIG') or (0, None))[1]
            a(f"  - brak komunikatu; zgodnie z rynkiem (WIG {wig:+.2f}%)" if wig is not None and abs(x['zmiana'] - wig) < 1.5 else '  - brak komunikatu w oknie sesji: ruch bez wiadomosci, wyraznie wiekszy niz rynek')
        for k in x['komunikaty']: a(f"  - {k['kiedy']}: [{k['cat']} {k['dir']:+d}] {k['tytul']}")
    a('\n## Alerty zbieznosci')
    for x in R['alerty']: a(f"- **{x['ticker']}**: {x['tekst']}")
    if not R['alerty']: a('- brak')
    a('\n## Emisje i oferty akcji')
    for e in R['emisje']:
        sk = f" (do {e['akcji']:,} akcji".replace(',', ' ') + (f", ok. {e['proc_kapitalu']}% kapitalu)" if e['proc_kapitalu'] else ')') if e['akcji'] else ''
        a(f"- **{e['ticker']}** ({e['kiedy']}): {e['tytul']}{sk}")
    if not R['emisje']: a('- brak')
    a('\n## Kupno insiderow')
    for i in R['insider_kupno']:
        d = i['dane']; kto = ', '.join(str(d[k]) for k in ('rola', 'osoba') if d.get(k))
        a(f"- **{i['ticker']}** ({i['kiedy']}){': ' + kto if kto else ''}")
    if not R['insider_kupno']: a('- brak')
    a('\n## Na jutro (komunikaty po sesji)')
    for j in R['jutro']: a(f"- {j['godz']} **{j['ticker']}**{' (zamkniecie ' + str(j['kurs']) + ')' if j['kurs'] else ''} [{j['cat']} {j['dir']:+d}] {j['tytul']}")
    if not R['jutro']: a('- brak')
    if R['podejrzane']:
        a('\n## Podejrzane liczby (sprawdzic recznie)')
        for p in R['podejrzane']: a(f"- {p['ticker']}: kwota umowy {p['kwota_pln_mln']} mln zl wobec kapitalizacji {p['kapitalizacja_mln']} mln zl: {p['tytul']}")
    if R.get('konta'):
        a('\n## Konta demo (wirtualne)')
        for k in R['konta']:
            dz = f", dzis {k['dzien_proc']:+.2f}%" if k['dzien_proc'] is not None else ''
            wg = f", WIG od startu {k['wig_od_startu_proc']:+.2f}%" if k['wig_od_startu_proc'] is not None else ''
            a(f"- **{k['nazwa']}**: {k['wartosc']:,.0f} zl (wynik od {k['start']}: {k['wynik_proc']:+.2f}%{dz}{wg}); gotowka {k['gotowka']:,.0f} zl".replace(',', ' '))
            if k['pozycje']: a('  - pozycje: ' + ', '.join(f"{x['ticker']} {x['proc']:+.1f}%" for x in k['pozycje']))
            for t in k['transakcje_dnia']: a(f"  - transakcja: {t['strona']} {t['ilosc']} {t['ticker']} po {t['cena']}")
    a('\n_Dane z bazy; konta sa wirtualne; to nie jest rekomendacja inwestycyjna._')
    return '\n'.join(L)


if __name__ == '__main__':
    args = [x for x in sys.argv[1:] if not x.startswith('--')]
    R = build(args[0] if args else None)
    txt = render(R)
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, R['data'] + '.md'), 'w').write(txt)
    json.dump(R, open(os.path.join(OUT, R['data'] + '.json'), 'w'), ensure_ascii=False, indent=1)
    if '--print' in sys.argv or True: print(txt)

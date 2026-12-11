"""Odczyt powiadomienia MAR art. 19 (transakcje osob zarzadczych) z tekstu PDF + kontekst z bazy.
Zasada: pole bez pewnego dopasowania zostaje puste (None), niczego nie zgadujemy."""
import re, sqlite3, os, datetime
import wyciag as W
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
ISIN = r'\b[A-Z]{2}[A-Z0-9]{9}\d\b'
NUMS = W.NUM
CHAR = [('darowizna/spadek', r'darowizn|spadek|dziedzicz|gift|inheritance'), ('opcje/program', r'opcj|warrant|program\w* motywac|exercise|incentive'), ('objęcie', r'obj[ęe]ci|subskrypcj|emisj|subscription'), ('zamiana', r'zamian|conversion'), ('nabycie', r'nabyci|zakup|kupno|acquisition|purchase|\bbuy'), ('zbycie', r'zbyci|sprzeda|disposal|\bsale\b|\bsell')]

def _flat(t): return re.sub(r'[ \t ]+', ' ', re.sub(r'\r', '', t))

def _after(t, label, n=220):
    m = re.search(label, t, re.I)
    return t[m.end():m.end() + n] if m else ''

def _date(s):
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', s)
    if m: return m.group(0)
    m = re.search(r'(\d{1,2})[./-](\d{1,2})[./-](\d{4})', s)
    if m: return f'{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}'
    return None

def _blok(b):
    """Jedna transakcja (blok a-f sekcji 4): rodzaj, cena, wolumen (suma wszystkich wierszy), data, miejsce."""
    o = {}
    s = re.split(r'\n\s*c\)', _after(b, r'rodzaj transakcji\s*[:)]?', 300), 1)[0]; o['charakter'] = next((k for k, rx in CHAR if re.search(rx, s, re.I)), None)
    cur = lambda x: (x or 'PLN').upper().replace('ZŁ', 'PLN').replace('ZL', 'PLN')
    mc = re.search(r'cena\s*(?:i wolumen)?[^\n]*?(?:wolumen|volume)[^\n]*\n(.*?)(?:\n\s*d\)|informacje\s+zbiorcze|\n\s*e\)|$)', b, re.I | re.S)
    wiersze = re.findall(r'^\s*(' + NUMS + r')\s*(PLN|z[łl]|EUR|USD|GBP)?\s+(' + NUMS + r')\s*$', mc.group(1), re.M | re.I) if mc else []
    if wiersze:
        pary = [(W.num(c), W.num(v)) for c, _, v in wiersze]
        if all(c is not None and v is not None for c, v in pary):
            o['ilosc'] = sum(v for _, v in pary); o['wartosc'] = round(sum(c * v for c, v in pary), 2); o['cena'] = round(o['wartosc'] / o['ilosc'], 4) if o['ilosc'] else None
            o['waluta'] = cur(wiersze[0][1]); o['wiersze'] = len(pary)
            mz = re.search(r'[łl][ąa]czny\s+wolumen\s*:?\s*(' + NUMS + r')', b, re.I)
            if mz and W.num(mz.group(1)) is not None and abs(W.num(mz.group(1)) - o['ilosc']) > 0.5:
                o['ilosc'] = o['cena'] = o['wartosc'] = None; o['niezgodnosc'] = 'suma wierszy różni się od łącznego wolumenu'
    else:
        s = _after(b, r'(?:cena|price)\s*:', 80).split('\n')[0]; s = re.split(r'wolumen|volume', s, flags=re.I)[0]
        m = re.search(r'^\s*(' + NUMS + r')\s*(PLN|z[łl]|EUR|USD)?', s); o['cena'] = W.num(m.group(1)) if m else None; o['waluta'] = cur(m.group(2)) if m else None
        s2 = _after(b, r'(?:wolumen|volume)\s*:', 120); m2 = re.search(r'(' + NUMS + r')', s2); o['ilosc'] = W.num(m2.group(1)) if m2 else None
        if o.get('cena') and o.get('ilosc') and o['cena'] == o['ilosc']: o['ilosc'] = None
    if o.get('cena') == 0: o['cena'] = None   # cena 0 = brak ceny rynkowej (darowizna, opcje), nie liczba do oceny
    if 'wartosc' not in o: o['wartosc'] = round(o['cena'] * o['ilosc'], 2) if o.get('cena') and o.get('ilosc') else None
    o['data'] = _date(_after(b, r'data transakcji\s*[:)]?', 80))
    s = _after(b, r'miejsce transakcji\s*[:)]?', 120).split('\n')[0]
    o['miejsce'] = ('GPW (XWAR)' if re.search(r'XWAR|GPW|Giełd', s) else 'poza rynkiem regulowanym' if re.search(r'XOFF|poza', s, re.I) else (s.strip()[:40] or None)) if s.strip() else None
    m = re.search(ISIN, b); o['isin'] = m.group(0) if m else None
    return o

def parse(txt):
    t = _flat(txt); one = re.sub(r'\s+', ' ', t); o = {'pewnosc': {}}
    m0 = re.search(r'opis instrumentu', t, re.I); head = t[:m0.start()] if m0 else t
    s = _after(head, r'(?:imi[ęe] i nazwisko|nazwa/nazwisko|name)\s*[:)]?', 120)
    m = re.search(r'([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-ząćęłńóśźż-]+(?: [A-ZĄĆĘŁŃÓŚŹŻ][A-Za-ząćęłńóśźż-]+){1,2})', s.split('\n')[0] if s.strip() else '')
    if not m: m = re.search(r'Pan(?:a|i)?\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż-]+\s+[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż-]+)', one)
    o['osoba'] = m.group(1).strip() if m else None
    ln = s.split('\n')[0].strip() if s.strip() else ''
    if re.search(r'\b(?:sp\.?\s*z\s*o\.?o\.?|s\.a\.?|sp\.?\s*k\.?|sp[óo][łl]ka|fundacj\w*|ltd|gmbh|inc)\b', ln, re.I): o['osoba'] = re.sub(r'\s{2,}.*$', '', ln)[:80]; o['osoba_prawna'] = True
    s = _after(head, r'(?:stanowisko(?: ?/ ?status)?|position(?: ?/ ?status)?|status)\s*[:)]?', 160)
    o['stanowisko'] = (re.sub(r'\s+', ' ', s.split('\n')[0]).strip(' :-')[:80] or None) if s else None
    if not o['stanowisko']:
        m = re.search(r'(Prezes[^,.\n]{0,40}|Wiceprezes[^,.\n]{0,40}|Cz[łl]onek (?:Zarządu|Rady Nadzorczej)|Przewodnicz[ąa]cy Rady Nadzorczej|Prokurent)', one); o['stanowisko'] = m.group(1).strip() if m else None
    s = _after(head, r'powiadomienie pierwotne\s*/\s*zmiana\s*[:)]?', 60).strip().split('\n')[0]
    o['zmiana'] = bool(re.match(r'zmiana', s, re.I)); o['powod_zmiany'] = None
    if o['zmiana']:
        pz = _after(head, r'powód zmiany\s*[:)]?', 400); o['powod_zmiany'] = re.sub(r'\s+', ' ', re.split(r'\n\s*\n|\n3 ', pz)[0]).strip()[:220] or None
    parts = re.split(r'(?=opis instrumentu)', t[m0.start():], flags=re.I) if m0 else []
    tr = [_blok(b) for b in parts if re.search(r'rodzaj transakcji', b, re.I)]
    tr = [x for x in tr if x.get('cena') or x.get('ilosc') or x.get('charakter')]
    if not tr:
        b = _blok(t) if re.search(r'rodzaj transakcji|cena|wolumen', t, re.I) else {}
        tr = [b] if b and (b.get('cena') or b.get('charakter')) else []
    o['transakcje'] = tr
    ch = {x['charakter'] for x in tr if x.get('charakter')}; o['charakter'] = next(iter(ch)) if len(ch) == 1 else ('mieszane' if ch else None)
    if not o['charakter']:
        o['charakter'] = None
        if o['charakter']: o['pewnosc']['charakter'] = 'z tytułu/treści'
    ok = [x for x in tr if x.get('cena') and x.get('ilosc')]
    if len({x.get('waluta') for x in ok}) > 1: ok = []; o['pewnosc']['waluty'] = 'różne waluty w jednym powiadomieniu: sumy niepoliczone'
    o['ilosc'] = sum(x['ilosc'] for x in ok) or None; o['wartosc'] = round(sum(x['wartosc'] for x in ok), 2) if ok else None
    o['cena'] = round(o['wartosc'] / o['ilosc'], 4) if o['wartosc'] and o['ilosc'] else (tr[0].get('cena') if tr else None)
    o['waluta'] = next((x.get('waluta') for x in tr if x.get('waluta')), None)
    ds = sorted({x['data'] for x in tr if x.get('data')}); o['data_transakcji'] = ds[0] if ds else None; o['data_do'] = ds[-1] if len(ds) > 1 else None
    ms = {x['miejsce'] for x in tr if x.get('miejsce')}; o['miejsce'] = next(iter(ms)) if len(ms) == 1 else (' / '.join(sorted(ms)) if ms else None)
    m = re.search(ISIN, one); o['isin'] = (tr[0].get('isin') if tr and tr[0].get('isin') else (m.group(0) if m else None))
    m = re.search(r'\b[A-Z0-9]{18}\d{2}\b', one); o['lei'] = m.group(0) if m else None
    return o

def tresc_bez_podpisow(body):
    return (body or '').split('Nazwa arkusza: PODPISY')[0]

def wzorzec_osoby(osoba):
    """Nazwisko do wyszukiwania w tresciach; osoby prawne i nazwiska krotsze niz 5 znakow nie sa dopasowywane (ryzyko trafien w przypadkowe slowa)."""
    if not osoba or re.search(r'\b(?:sp\.?|s\.a\.?|sp[óo][łl]ka|z\s+o\.o\.?|fundacj\w*|ltd|gmbh|inc)\b', osoba, re.I): return None
    nz = osoba.split()[-1]
    return nz if len(nz) >= 5 else None

def _rdzen(nz): return nz[:-1] if len(nz) >= 7 else nz   # odmiana (Kuśpika), tylko dla dluzszych nazwisk

def powiaz(c, isin, osoba, data_od=None, zmiana=False, fname=None):
    """(geru_id, sposob) komunikatu ESPI, do ktorego nalezy PDF: najpierw nazwa zalacznika, potem nazwisko w tresci (bez sekcji podpisow)."""
    if fname:
        fn = re.sub(r'\s*\(\d+\)(?=\.pdf$)', '', fname, flags=re.I)
        g = c.execute('select report_id from attachments where lower(name)=lower(?) limit 1', (fn,)).fetchone()
        if g: return g[0], 'załącznik'
    nz = wzorzec_osoby(osoba)
    if not nz or not isin: return None, None
    rdz = _rdzen(nz); cut = data_od or '2000-01-01'
    rows = c.execute("select r.geru_id, r.title, r.body from reports r join klasa k using(geru_id) where r.isin=? and k.cat like 'insider%' and substr(r.published_at,1,10)>=? order by r.published_at asc limit 60", (isin, cut)).fetchall()
    rows = [r for r in rows if rdz.lower() in tresc_bez_podpisow(r[2]).lower()]
    if zmiana: rows = [r for r in rows if re.search(r'korekt|zmian', r[1] or '', re.I)] or rows
    return (rows[0][0], 'nazwisko') if rows else (None, None)

_FX = {'EUR': 'EURPLN', 'USD': 'USDPLN', 'CHF': 'CHFPLN', 'GBP': 'GBPPLN'}

def do_pln(c, wartosc, waluta, data):
    """Wartosc w PLN (kurs z tabeli makro na dzien transakcji lub wczesniejszy); None, gdy nie da sie przeliczyc."""
    if wartosc is None: return None
    if waluta in (None, 'PLN'): return wartosc
    sr = _FX.get(waluta)
    if not sr: return None
    r = c.execute('select value from makro where seria=? and date<=? order by date desc limit 1', (sr, data or '9999-12-31')).fetchone()
    return round(wartosc * r[0], 2) if r else None

def kontekst(o, geru=None):
    """Co to znaczy: skala wzgledem spolki (w PLN), historia osoby i innych insiderow w bazie, ruch kursu od transakcji."""
    import json
    out = []; c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=20); c.row_factory = sqlite3.Row
    try:
        isin = o.get('isin') if o.get('isin') and c.execute('select 1 from companies where isin=?', (o.get('isin'),)).fetchone() else None
        if not isin and o.get('isin_baza'): isin = o['isin_baza']
        if not isin: return out
        co = c.execute('select ticker, coalesce(short,name) nm, market_cap_mln, shares from companies where isin=?', (isin,)).fetchone()
        v = do_pln(c, o.get('wartosc'), o.get('waluta'), o.get('data_transakcji'))
        if o.get('wartosc') and v is None: out.append(('Waluta', f"{o.get('waluta')}: bez przeliczenia na PLN (brak kursu), skali nie liczę"))
        if v and co['market_cap_mln']:
            p = v / (co['market_cap_mln'] * 1e6) * 100; out.append(('Skala wobec spółki', f"{p:.4f}".replace('.', ',') + '% kapitalizacji'))
        q = c.execute('select avg(turnover_k) a from (select turnover_k from quotes where isin=? and turnover_k>0 order by date desc limit 20)', (isin,)).fetchone()
        if v and q and q['a']: out.append(('Wobec zwykłego obrotu', f"{v / (q['a'] * 1000):.1f}".replace('.', ',') + '× średni obrót dnia'))
        last = c.execute('select date, close from quotes where isin=? and close>0 order by date desc limit 1', (isin,)).fetchone()
        if o.get('cena') and last and o.get('waluta') in (None, 'PLN'):
            d = (o['cena'] / last['close'] - 1) * 100; out.append(('Cena transakcji vs kurs', f"{d:+.1f}".replace('.', ',') + '% vs zamknięcie ' + f"{last['close']:.2f}".replace('.', ',')))
        if o.get('data_transakcji') and o.get('cena') and o.get('waluta') in (None, 'PLN'):
            b = c.execute('select close from quotes where isin=? and date>=? and close>0 order by date limit 1', (isin, o['data_transakcji'])).fetchone()
            if b and last and b['close']: out.append(('Kurs od transakcji', f"{(last['close'] / b['close'] - 1) * 100:+.1f}".replace('.', ',') + '% (' + f"{b['close']:.2f}".replace('.', ',') + ' → ' + f"{last['close']:.2f}".replace('.', ',') + ')'))
        if not geru:
            g, sp = powiaz(c, isin, o.get('osoba'), o.get('data_transakcji'), bool(o.get('zmiana')))
            if g:
                geru = g; r = c.execute('select published_at, number from reports where geru_id=?', (g,)).fetchone(); out.append(('Powiązany komunikat ESPI', r['published_at'][:16] + ' nr ' + (r['number'] or '')))
        d90 = (datetime.date.today() - datetime.timedelta(days=90)).isoformat(); d365 = (datetime.date.today() - datetime.timedelta(days=365)).isoformat()
        rows = c.execute("select w.dane from wyciag w join reports r using(geru_id) where w.typ='insider' and r.isin=? and r.published_at>=? and r.geru_id!=?", (isin, d90, geru or 0)).fetchall()
        kup = sum(1 for r in rows if json.loads(r['dane']).get('rodzaj') == 'zakup'); zb = sum(1 for r in rows if json.loads(r['dane']).get('rodzaj') == 'zbycie')
        n90 = c.execute("select count(*) from reports r join klasa k using(geru_id) where k.cat like 'insider%' and r.isin=? and r.published_at>=? and r.geru_id!=?", (isin, d90, geru or 0)).fetchone()[0]
        out.append(('Inni insiderzy (90 dni)', f'{n90} powiadomień' + (f' (rodzaj znany dla {len(rows)}: zakupy {kup}, zbycia {zb})' if rows else '')))
        nz = wzorzec_osoby(o.get('osoba'))
        if nz:
            rdz = _rdzen(nz).lower()
            rr = c.execute("select r.published_at, r.body from reports r join klasa k using(geru_id) where k.cat like 'insider%' and r.isin=? and r.published_at>=? and r.geru_id!=? order by r.published_at", (isin, d365, geru or 0)).fetchall()
            rr = [x for x in rr if rdz in tresc_bez_podpisow(x['body']).lower()]
            nb = c.execute("select count(*) from reports r join klasa k using(geru_id) where k.cat like 'insider%' and r.isin=? and r.published_at>=? and (r.body is null or length(r.body)<50)", (isin, d365)).fetchone()[0]
            out.append(('Ta osoba (12 mies.)', f'{len(rr)} wcześniej' + (' (ost. ' + rr[-1]['published_at'][:10] + ')' if rr else '') + (f'; {nb} komunikatów bez pobranej treści' if nb else '')))
    finally: c.close()
    return out

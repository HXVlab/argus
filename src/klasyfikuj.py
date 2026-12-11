"""Klasyfikacja komunikatow ESPI/EBI: kategoria + kierunek (+1 dobra, -1 zla, 0 neutralna/nieznana) + zrodlo reguly.
Etap 1: reguly po tytule (i tresci, gdy jest). Etap 2 (AI): kategorie 'inne' sa eksportowane do przegladu (--eksport) i wczytywane (--import).
Tabela: klasa(geru_id PK, cat, dir, metoda, uwaga)."""
import sqlite3, re, sys, json, os
DB = os.path.join(os.path.dirname(__file__), '..', 'dane', 'gielda.db')

# (kategoria, kierunek, wzorzec) - pierwszy pasujacy wygrywa; wzorce na tytule zlowionym do malych liter
REG = [
    ('insider', 0, r'art\.?\s*19|mar\b|transakcj\w* (na|w) (akcjach|prawach|instrument)|osob\w+ (pe[łl]ni|blisko|zobowi)|obowi[ąa]zki zarz[ąa]cze|transaction by|person closely|pdmr|nabycie akcji przez|zbycie akcji przez'),
    ('skup_akcji', 1, r'skup akcji|nabycie akcji w asnych|nabycie akcji własnych|buy-?back|program skupu|odkup'),
    ('dywidenda', 1, r'dywidend|wyp[łl]at\w+ zaliczk|podzia[łl]\w* zysku|przeznaczenie zysku'),
    ('szacunek_wynikow', 0, r'szacunk\w+ (wysoko|wynik|przychod|skonsolid)|wst[ęe]pne (wyniki|dane)|prelimin|wst[ęe]pne szacunk'),
    ('raport_okresowy', 0, r'raport (roczny|kwartalny|[śs]ródroczny|p[óo][łl]roczny)|sprawozdanie (finansowe|z dzia)|skonsolidowany raport|raport okresowy|jednostkowy raport|annual report|quarterly report'),
    ('termin_raportu', 0, r'termin\w* (publikacji|przekazania)|harmonogram publikacji'),
    ('emisja_akcji', -1, r'plasowani\w+|przyspieszon\w+ budowani|ksi[ęe]g\w* popytu|ofert\w+ publiczn\w+ akcji|oferty publiczne akcji'),  # ABB i oferty: z umowa plasowania, a nie zwykla umowa
    ('umowa_znaczaca', 1, r'(zawarcie|zawarciu|podpisanie|podpisaniu|zawarcia) .{0,40}(umow|kontrakt|aneks)|znacz[ąa]c\w+ umow|istotn\w+ umow|otrzymanie zam[óo]wienia|wyb[óo]r oferty|przetarg|zam[óo]wieni\w+ od'),
    ('emisja_akcji', -1, r'emisj\w+ akcji|podwy[żz]szeni\w+ kapita[łl]|oferta publiczna|zapis\w+ na akcje|prawa poboru|warrant|subskrypcj|emisj\w+ obligacji|wykup obligacji|obligacj'),
    ('zmiana_udzialu', 0, r'zmian\w+ (udzia|stanu posiadania)|stan posiadania|art\.?\s*69|przekroczeni\w+ progu|zawiadomieni\w+ (akcjonariusz|o zmianie)|wykaz akcjonariuszy|akcjonariusze posiadaj'),
    ('rezygnacja_zarzad', -1, r'rezygnacj\w+ .{0,25}(zarz[ąa]d|prezes)|odwo[łl]anie .{0,25}(zarz[ąa]d|prezes)|zmiana w sk[łl]adzie zarz[ąa]du'),
    ('rezygnacja_rada', 0, r'rezygnacj\w+ .{0,25}rad|odwo[łl]anie .{0,25}rad|powo[łl]anie .{0,25}(rad|zarz[ąa]d|prezes)|zmian\w+ w sk[łl]adzie rad'),
    ('wza', 0, r'walne zgromadzeni|zwo[łl]ani\w+ .{0,10}wza|uchwa[łl]\w+ .{0,30}zgromadzeni|nwz|zwz|projekty uchwa'),
    ('spor_prawny', -1, r'pozew|post[ęe]powani\w+|kontrol\w+ (podatk|skarb|uokik)|kara|sp[óo]r s[ąa]dow|wyrok|upad[łl]o[śs]|restrukturyzacj|zawieszenie obrotu|wypowiedzeni\w+ umow'),
    ('zdarzenie_finansowe', 0, r'wp[łl]yw\w* na sytuacj|odpis\w* aktualiz|utworzeni\w+ rezerw|rozwi[ąa]zani\w+ rezerw|zdarzeni\w+ maj[ąa]c'),
    ('rating_ocena', 0, r'rating|ocena|wycena|rekomendacj'),
    ('dobre_praktyki', 0, r'dobr\w+ praktyk|stosowani\w+ zasad|ład korporacyjny|oświadczenie o stosowaniu'),
    ('zmiana_statutu', 0, r'statut|rejestracj\w+ zmian|krs'),
    ('inne_organizacyjne', 0, r'adres|siedzib|biegły rewident|audytor|wybór podmiotu|zmiana firmy|termin|kalendarz'),
    # --- reguly uzupelniajace (nizszy priorytet; dopisane po przegladzie 7,7 tys. niesklasyfikowanych tytulow) ---
    ('insider', 0, r"manager.{0,3}s? transaction|notification on manager|zawiadomienie o zawarciu transakcji przez|powiadomieni\w+ o transakcj"),
    ('skup_akcji', 1, r"skup\w* akcji|nabyci\w+ akcji|nabywani\w+ akcji|program\w* nabywania"),
    ('wza', 0, r"walne\w*|general meeting|zgromadzeni"),
    ('zmiana_udzialu', 0, r"lista akcjonariuszy|znaczn\w+ pakiet|voting rights|liczb\w+ g[łl]os[óo]w|liczby g[łl]os[óo]w"),
    ('szacunek_wynikow', 0, r"przychod\w+|dynamik\w+ sprzeda|aktyw[óo]w pod zarz[ąa]dzaniem|szacunk\w+|dane finansowe|dane operacyjne|wynik\w+|ebitda|zysk|strat[ęea]|sprzeda[żz]"),
    ('rezygnacja_rada', 0, r"kandydat\w+ na cz[łl]onka|cz[łl]onka rady|rada nadzorcza"),
    ('emisja_akcji', -1, r"dopuszczeni\w+|wprowadzeni\w+ do obrotu|interest payment|odsetk\w+|obligacj\w+|akcji serii|serii [a-z]\b"),
    ('umowa_znaczaca', 1, r"nabycie nieruchomo|zbycie nieruchomo|zabezpieczaj\w+|umow\w+|kontrakt\w*|zam[óo]wieni\w+"),
    ('zmiana_zarzadu', 0, r"cz[łl]onk\w+ zarz[ąa]du|prezes\w*|zarz[ąa]d"),
    ('dobre_praktyki', 0, r"dobre praktyki|raport roczny|o[śs]wiadczenie"),
    ('korekta_raportu', 0, r"korekt\w+"),
    ('raport_okresowy', 0, r"raport\w* (okres|roczny|kwartal|p[óo][łl]rocz)|sprawozdani\w+"),
]
RX = [(c, d, re.compile(p, re.I)) for c, d, p in REG]
SUPL = 18   # pierwsze 18 regul to oryginalne; reszta uzupelniajaca

def klasyfikuj(title, body='', kind=''):
    t = (title or '').lower()
    if not t.strip() and kind and kind != 'Bieżący': return 'raport_okresowy', 0, 'regula'
    for i, (c, d, rx) in enumerate(RX):
        if rx.search(t): return c, d, ('regula' if i < SUPL else 'regula_uzup')   # uzup. = reguly dopisane po przegladzie, mniej precyzyjne
    b = (body or '')[:1500].lower()
    if b:
        for c, d, rx in RX:
            if c in ('insider', 'skup_akcji', 'dywidenda') and rx.search(b): return c, d, 'regula_tresc'
    return 'inne', 0, 'brak'

def run(eksport=False):
    c = sqlite3.connect(DB, timeout=60)
    c.execute('create table if not exists klasa(geru_id integer primary key, cat text, dir integer, metoda text, uwaga text)')
    rows = c.execute('select r.geru_id, r.title, r.body, r.kind from reports r left join klasa k on k.geru_id=r.geru_id where k.geru_id is null or k.metoda in ("regula","regula_tresc","regula_uzup","brak")').fetchall()
    n = 0
    for gid, t, b, kd in rows:
        cat, d, m = klasyfikuj(t, b, kd)
        c.execute('insert or replace into klasa(geru_id,cat,dir,metoda,uwaga) values(?,?,?,?,coalesce((select uwaga from klasa where geru_id=?),null))', (gid, cat, d, m, gid)); n += 1
    # kierunek insiderow z parsera tresci (tylko gdzie jest)
    c.execute("update klasa set dir=1, cat='insider_kupno' where cat='insider' and geru_id in (select geru_id from insider where direction='nabycie')")
    c.execute("update klasa set dir=-1, cat='insider_sprzedaz' where cat='insider' and geru_id in (select geru_id from insider where direction='zbycie')")
    # kierunek insiderow z tytulu i tresci (gdy tresc go nazywa); pelny zapis jest w zalaczniku PDF, ktorego nie pobieramy
    BUY = re.compile(r'nabyci|nabyl|zakup|obj[eę]cie|kupn', re.I); SELL = re.compile(r'zbyci|zbyl|sprzeda[zż]|sprzedan', re.I); AMB = re.compile(r'nabycia lub zbycia|zbycia lub nabycia|nabycie lub zbycie|zbycie lub nabycie', re.I)
    for gid, t, b in c.execute("select r.geru_id, r.title, r.body from reports r join klasa k using(geru_id) where k.cat='insider'").fetchall():
        txt = AMB.sub(' ', (t or '') + ' ' + (b or '')[:800]); buy, sell = bool(BUY.search(txt)), bool(SELL.search(txt))
        if buy != sell: c.execute('update klasa set cat=?, dir=?, metoda=? where geru_id=?', ('insider_kupno' if buy else 'insider_sprzedaz', 1 if buy else -1, 'regula_tresc', gid))
    # --- poprawki po audycie 7.12 (100 komunikatow): finansowanie neutralne, wyniki z tresci, insider zamiast emisji, obligacje != akcje ---
    FIN = re.compile(r'kredyt|po[żz]yczk|limit|aneks|zastaw|por[ęe]cz|gwarancj|zabezpiecz|wielocelow|multilini|wkład|wk[łl]adu niepieni|aport', re.I)
    INS = re.compile(r'osob\w+ pe[łl]ni|osob\w+ blisko|art\.?\s*19|transakcj\w+ (osob|na akcjach)', re.I)
    NEG = re.compile(r'strat\w+ (netto|operac|brutto)|ujemn\w+ (ebitda|wynik)|spadek (przychod|zysk|wynik)|pogorszen|zmniejszeni\w+ (zysk|wynik)', re.I)
    POS = re.compile(r'wzrost (przychod|zysk|wynik|ebitda)|poprawa wynik|rekordow', re.I)
    for gid, t, b, ct, dr, me in c.execute("select r.geru_id, r.title, r.body, k.cat, k.dir, k.metoda from reports r join klasa k using(geru_id) where k.metoda in ('regula','regula_tresc','regula_uzup','brak')").fetchall():
        t = t or ''; nc, nd, nm = ct, dr, me
        if ct == 'umowa_znaczaca' and FIN.search(t): nd = 0
        elif ct == 'emisja_akcji':
            if INS.search(t): nc, nd = 'insider', 0
            elif re.search(r'obligacj', t, re.I) and not re.search(r'akcj', t, re.I): nc, nd = 'emisja_dlugu', 0
        elif ct == 'skup_akcji' and re.search(r'zawiadomieni\w+', t, re.I) and not re.search(r'skup|wlasnych|własnych|program', t, re.I): nc, nd = 'zmiana_udzialu', 0
        elif ct == 'dywidenda' and re.search(r'polityk\w+ dywidend|sp[óo][łl]k\w+ zale[żz]n', t, re.I): nd = 0
        elif ct == 'szacunek_wynikow' and b:
            tx = t + ' ' + b[:2500]; ng, ps = bool(NEG.search(tx)), bool(POS.search(tx))
            if ng != ps: nd, nm = (-1 if ng else 1), 'regula_tresc'
        if (nc, nd, nm) != (ct, dr, me): c.execute('update klasa set cat=?, dir=?, metoda=? where geru_id=?', (nc, nd, nm, gid))
    c.commit()
    print('sklasyfikowano', n)
    for k, v in c.execute('select cat, count(*) from klasa group by cat order by 2 desc'): print(f'{v:6d} {k}')
    if eksport:
        out = [{'geru_id': g, 'title': t} for g, t in c.execute("select k.geru_id, r.title from klasa k join reports r using(geru_id) where k.cat='inne'")]
        p = os.path.join(os.path.dirname(DB), 'inne_do_przegladu.json'); json.dump(out, open(p, 'w'), ensure_ascii=False, indent=0); print('eksport', len(out), p)

def importuj(pliki=None):
    c = sqlite3.connect(DB, timeout=60); n = 0
    z = []
    for p in (pliki or [os.path.join(os.path.dirname(DB), 'inne_sklasyfikowane.json')]): z += json.load(open(p))
    for x in z:
        c.execute('insert or replace into klasa(geru_id,cat,dir,metoda,uwaga) values(?,?,?,?,?)', (int(x['geru_id']), x['cat'], int(x['dir']), 'ai', x.get('why'))); n += 1
    c.commit(); print('zaimportowano z AI', n)

if __name__ == '__main__':
    if '--import' in sys.argv: importuj([a for a in sys.argv[1:] if a.endswith('.json')] or None)
    else: run('--eksport' in sys.argv)

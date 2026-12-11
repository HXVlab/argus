"""Karta komunikatu do filmow/live: z tresci komunikatu sklada krotki wycinek z podswietleniami, fakty (z parserow wyciag.py i ostroznych regul) i neutralna etykiete kategorii.
Zwraca dict zgodny z komponentem Karta (rolki/src/sesja2.jsx): head, title, lines [[ [tekst, hl|None], ... ], ...], facts [[wartosc, opis]], tag, tagkol.
Zasady: fakty tylko wprost z tresci; gdy niepewne - brak faktow (sam wycinek). Etykiety neutralne (to kategoria, nie ocena). CLI: python3 karta_komunikatu.py GERU_ID"""
import re, sys, os, json, sqlite3
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
TAG = {'umowa_znaczaca': 'UMOWA', 'insider': 'TRANSAKCJA OSOBY ZARZĄDZAJĄCEJ', 'insider_kupno': 'TRANSAKCJA OSOBY ZARZĄDZAJĄCEJ', 'insider_sprzedaz': 'TRANSAKCJA OSOBY ZARZĄDZAJĄCEJ', 'skup_akcji': 'SKUP AKCJI WŁASNYCH', 'dywidenda': 'DYWIDENDA', 'zmiana_udzialu': 'ZMIANA UDZIAŁU', 'wza': 'WALNE ZGROMADZENIE', 'emisja_akcji': 'EMISJA AKCJI', 'szacunek_wynikow': 'WYNIKI', 'termin_raportu': 'TERMIN RAPORTU', 'wniosek_pozytywny': 'DOFINANSOWANIE', 'emisja_dlugu': 'EMISJA DŁUGU', 'rezygnacja_rada': 'ZMIANA W ORGANACH', 'zmiana_zarzadu': 'ZMIANA W ORGANACH', 'zmiana_rady': 'ZMIANA W ORGANACH', 'spor_prawny': 'SPÓR PRAWNY', 'rating_ocena': 'RATING', 'zmiana_statutu': 'ZMIANA STATUTU'}
KOL = {'umowa_znaczaca': '#ffb84d', 'zmiana_udzialu': '#2ee6a8', 'skup_akcji': '#35e0ff', 'dywidenda': '#2ee6a8', 'wza': '#b68cff'}
HL = re.compile(r'(\d{1,3}(?:[\s ]\d{3})+(?:,\d+)?\s?(?:zł|PLN|EUR|USD|akcji|głosów|szt\.)?|\d+(?:,\d+)?\s?(?:%|proc\.|mln|mld|tys\.)(?:\s?(?:zł|PLN|EUR|USD))?|\d+,\d+\s?(?:zł|PLN))')

def fz(v, d=0): return f'{v:,.{d}f}'.replace(',', ' ').replace('.', ',')

def czysc(body):
    b = body or ''; b = re.sub(r'^Treść raportu:\s*', '', b)
    i = b.find('Nazwa arkusza'); b = b[:i] if i > 0 else b
    b = re.sub(r'_"([^"]+)"_', r'(\1)', b); b = re.sub(r'\s+', ' ', b.replace('_', '')).strip()
    b = re.sub(r'\s*(?:dalej:\s*)?(?:[\[(]|["„])(?:Emitent|Spółka)["”]?(?:,\s*["„]?(?:Spółka|Emitent)["”]?)?[\])]?', '', b)
    return b

def zdania(b): return [s.strip() for s in re.split(r'(?<=[a-ząćęłńóśźż\)\"\]\:])[.!?]\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])', b) if len(s.strip()) > 15]

def lamanie(txt, w=58, maxl=5):
    lines, cur = [], ''
    for word in txt.split(' '):
        if len(cur) + len(word) + 1 > w and cur: lines.append(cur); cur = word
        else: cur = (cur + ' ' + word).strip()
    if cur: lines.append(cur)
    if len(lines) > maxl: lines = lines[:maxl]; lines[-1] = lines[-1].rstrip(' ,;.') + ' […]'
    return lines

def podswietl(line):
    out, pos = [], 0
    for m in HL.finditer(line):
        if m.start() > pos: out.append([line[pos:m.start()], None])
        out.append([m.group(0), '#ffd36b']); pos = m.end()
    if pos < len(line): out.append([line[pos:], None])
    return out or [[line, None]]

def fakty(cat, gid, b):
    c = sqlite3.connect(DB, timeout=30); f = []
    for typ, dane in c.execute('select typ, dane from wyciag where geru_id=?', (gid,)):
        d = json.loads(dane or '{}')
        if typ == 'skup' and d.get('ilosc'):
            f.append([fz(d['ilosc']) + ' akcji', 'odkupiono' + (f" po {fz(d['cena'], 2)} zł" if d.get('cena') else '')])
            if d.get('stan_proc'): f.append([fz(d['stan_proc'], 2) + '%', 'kapitału ma spółka łącznie'])
        elif typ == 'umowa' and d.get('kwota') and d.get('liczba_kwot') == 1 and 'charakter' not in d.get('charakter', 'x')[:0]:
            f.append([fz(d['kwota'] / 1e6, 1) + ' mln ' + d.get('waluta', 'PLN') if d['kwota'] >= 1e6 else fz(d['kwota']) + ' ' + d.get('waluta', 'PLN'), 'wartość podana w komunikacie'])
        elif typ == 'dywidenda':
            if d.get('na_akcje'): f.append([fz(d['na_akcje'], 2) + ' zł', 'dywidendy na akcję'])
            if d.get('dzien_dywidendy'): f.append([d['dzien_dywidendy'], 'dzień dywidendy'])
    if re.search(r'nie jest istotn|nie ma istotnego|nieistotn', b, re.I) and cat == 'umowa_znaczaca': f.append(['wartość: nieistotna', 'tak pisze sama spółka'])
    if cat == 'zmiana_udzialu':
        ps = {m for m in re.findall(r'(\d{1,2},\d{1,2})\s?%', b)}
        if 1 <= len(ps) <= 2 and not f:
            for p in sorted(ps, key=lambda x: -float(x.replace(',', '.'))): f.append([p + '%', 'udziału w komunikacie'])
    return f[:3]

def karta(gid, pobierz=True):
    c = sqlite3.connect(DB, timeout=30)
    r = c.execute("select r.geru_id, r.published_at, r.title, r.body, coalesce(k.cat,'inne'), k.metoda, coalesce(co.ticker,'?'), coalesce(co.short, co.name,'') from reports r left join klasa k using(geru_id) left join companies co using(isin) where r.geru_id=?", (gid,)).fetchone()
    if not r: return None
    gid, pa, ti, body, cat, met, tk, nm = r
    if not body and pobierz:
        import gpw_espi; gpw_espi.collect_detail(f'geru_id={int(gid)}', 1)
        body = c.execute('select body from reports where geru_id=?', (gid,)).fetchone()[0]
    b = czysc(body); ss = zdania(b); f = fakty(cat, gid, b)
    pick = []
    if ss:
        pick.append(ss[0])
        key = [s for s in ss[1:] if HL.search(s)]
        if key: pick.append(key[0])
        elif len(ss) > 1: pick.append(ss[1])
    txt = ' […] '.join(pick) if len(pick) > 1 else (pick[0] if pick else '')
    lines = [podswietl(l) for l in lamanie(txt)] if txt else []
    nm = re.sub(r' (SPÓŁKA AKCYJNA|S\.A\.|SA)$', '', nm, flags=re.I).title()
    return {'geru_id': gid, 'head': f"{pa[11:16]} · {tk} · {nm}", 'title': ti[:90], 'lines': lines, 'facts': f, 'tag': (TAG.get(cat, cat.replace('_', ' ').upper()) + (' · reguła' if met == 'regula' else ' · AI' if met else '')), 'tagkol': KOL.get(cat, '#8fa6d6'), 'cat': cat, 'ma_tresc': bool(b)}

if __name__ == '__main__':
    print(json.dumps(karta(int(sys.argv[1])), ensure_ascii=False, indent=1))

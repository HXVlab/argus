"""Wyciaganie liczb i faktow z tresci komunikatow (czytnik dokumentow): skup akcji wlasnych, transakcje insiderow, umowy, dywidendy.
Wynik: tabela wyciag(geru_id, typ, dane json). Tylko to, co jest wprost w tresci; zalaczniki PDF nie sa pobierane (WAF)."""
import re, sqlite3, os, json, sys
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
NUM = r'\d{1,3}(?:[\s\u00a0.]\d{3})+(?:,\d+)?|\d+,\d+|\d+\.\d{1,2}(?!\d)|\d+'
MIES = {'stycznia': 1, 'lutego': 2, 'marca': 3, 'kwietnia': 4, 'maja': 5, 'czerwca': 6, 'lipca': 7, 'sierpnia': 8, 'września': 9, 'października': 10, 'listopada': 11, 'grudnia': 12}

def num(s):
    s = re.sub(r'[\s\u00a0]', '', s or '')
    if re.fullmatch(r'\d{1,3}(,\d{3})+\.\d+', s): s = s.replace(',', '')   # format angielski 1,234.56
    elif ',' in s: s = s.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'\d{1,3}(\.\d{3})+', s): s = s.replace('.', '')
    try: return float(s)
    except ValueError: return None

def data_pl(t):
    m = re.search(r'(\d{1,2})\s+(' + '|'.join(MIES) + r')\s+(\d{4})', t, re.I)
    if m: return f'{int(m.group(3)):04d}-{MIES[m.group(2).lower()]:02d}-{int(m.group(1)):02d}'
    m = re.search(r'(\d{1,2})[.](\d{2})[.](\d{4})', t)
    return f'{m.group(3)}-{m.group(2)}-{int(m.group(1)):02d}' if m else None

def _waluta(x): return 'PLN' if x.lower() in ('zł', 'zl', 'pln', 'złotych', 'zlotych') else x.upper()

def skup(b, t_=''):
    """skup akcji wlasnych. Trzy rodzaje: sesyjny (kilka dni 'w dniu ... N akcji po cenie'), oferta/zaproszenie (liczy sie to co NABYTO, nie limit) i umorzenie. Gdy nie ma pewnosci - brak liczby."""
    b = re.sub(r'\s+', ' ', (b or '').split('Nazwa arkusza')[0]); o = {}
    if re.search(r'umorz|retirement', t_ or '', re.I):
        m = re.search(r'umorzeni\w+[^0-9]{0,40}(' + NUM + r')\s+akcj', b, re.I)
        if m: o['ilosc'] = num(m.group(1))
        m = re.search(r'stanowi\w*\s+(' + NUM + r')\s*%', b)
        if m: o['proc_kapitalu'] = num(m.group(1))
        o['rodzaj'] = 'umorzenie'; return o
    tender = bool(re.search(r'zaproszeni|ofert\w* sprzeda|przyjmowani\w+ ofert', (t_ or '') + ' ' + b[:900], re.I))
    if tender:
        o['rodzaj'] = 'oferta (zaproszenie)'
        m = re.search(r'(?:Akcje w liczbie|nabyt\w+\s+(?:zosta[łl]\w*\s+)?[^.]{0,60}?w liczbie|naby[łl]\w*[^.0-9]{0,40})\s*(' + NUM + r')\s*(?:sztuk\w*\s+)?akcj', b, re.I) or re.search(r'Akcje w liczbie\s+(' + NUM + r')', b)
        if m: o['ilosc'] = num(m.group(1))
        m = re.search(r'po\s+(?:sta[łl]ej\s+)?cenie\s+(' + NUM + r')\s*(z[łl]\w*|PLN|USD|EUR)', b, re.I) or re.search(r'cen\w*\s+(?:za\s+(?:1\s+)?akcj\w*\s+)?(?:wynosi|wynios[łl]a)?[^0-9]{0,15}(' + NUM + r')\s*(z[łl]\w*|PLN|USD|EUR)', b, re.I)
        if m: o['cena'] = num(m.group(1)); o['waluta'] = _waluta(m.group(2))
        m = re.search(r'[łl][ąa]czn\w+\s+cen\w*\s+(' + NUM + r')\s*(z[łl]\w*|PLN|USD|EUR)', b, re.I)
        if m: o['wartosc'] = num(m.group(1)); o['waluta'] = o.get('waluta') or _waluta(m.group(2))
        if not o.get('ilosc'): o.pop('cena', None); o.pop('wartosc', None)
        elif o.get('cena') and not o.get('wartosc'): o['wartosc'] = round(o['ilosc'] * o['cena'])
        return o
    o['rodzaj'] = 'sesyjny'; pary = []; procs = []
    for seg in re.split(r'(?=w dniu\s+\d)', b):
        if not re.match(r'w dniu\s+\d', seg): continue
        mi = re.search(r'(' + NUM + r')\s+(?:akcj\w+|sztuk\w*)', seg); mc = re.search(r'cen\w*[^0-9]{0,60}(' + NUM + r')\s*(z[łl]|PLN|EUR|USD)', seg)
        if mi and mc: pary.append((num(mi.group(1)), num(mc.group(1)), _waluta(mc.group(2))))
        mp = re.search(r'(' + NUM + r')\s*%', seg)
        if mp and mi and mc: procs.append(num(mp.group(1)))
    if pary and all(p[0] and p[1] for p in pary):
        o['ilosc'] = sum(p[0] for p in pary); o['dni'] = len(pary); o['cena'] = round(sum(p[0] * p[1] for p in pary) / o['ilosc'], 4); o['waluta'] = pary[0][2]
        if procs: o['proc_kapitalu'] = round(sum(procs), 4)
    else:
        m = re.search(r'nab[ył]\w*.{0,160}?(' + NUM + r')\s+(?:sztuk\s+)?akcj\w+', b, re.I | re.S)
        if m and not re.search(r'\bdo\b|maksymaln|limit|nie wi[ęe]cej|nie wy[żz]sz', m.group(0)[-90:], re.I): o['ilosc'] = num(m.group(1))
        m = re.search(r'[Śś]redni\w*\s+(?:jednostkow\w+\s+)?cen\w*[^.\d]{0,50}?(' + NUM + r')\s*(z[łl]|PLN|EUR|USD)', b)
        if m: o['cena'] = num(m.group(1)); o['waluta'] = _waluta(m.group(2))
        m = re.search(r'stanowi\w+\s+(' + NUM + r')\s*%\s+(?:udzia\w+\s+)?w\s+kapitale', b)
        if m: o['proc_kapitalu'] = num(m.group(1))
    m = re.search(r'posiada\w*\s+(?:[łl][ąa]cznie\s+)?(' + NUM + r')\s+akcji[^.]{0,120}?(' + NUM + r')\s*%', b, re.I) or re.search(r'[łl][ąa]cznie[^.]{0,60}?(' + NUM + r')\s+akcji[^.]{0,120}?(' + NUM + r')\s*%', b, re.I)
    if m: o['stan_lacznie'] = num(m.group(1)); o['stan_proc'] = num(m.group(2))
    o['data'] = None
    for d in re.finditer(r'w dniu\s+([^,.]{6,30}?\d{4})', b):
        ctx = b[max(0, d.start() - 80):d.end() + 80]
        if re.search(r'uchwa[łl]|regulamin|program|upowa[żz]ni|zaproszeni|og[łl]oszeni', ctx, re.I) and not re.search(r'akcj\w+[^.]{0,40}(naby[tł]\w*|zakup\w*)|nabyt|naby[łl]|nabyci|zakup', b[d.end():d.end() + 60], re.I): continue
        o['data'] = data_pl(d.group(1)); break
    if o.get('ilosc') and o.get('cena'): o['wartosc'] = round(o['ilosc'] * o['cena'])
    return o

ROLES = [('osoba blisko związana', r'blisko związan|osob\w+ związan'), ('prezes zarządu', r'prezes\w* zarządu|prezesa'), ('członek zarządu', r'członk\w* zarządu|wiceprezes'), ('rada nadzorcza', r'rad\w* nadzorcz'), ('osoba blisko związana', r'blisko związan'), ('prokurent', r'prokurent'), ('główny akcjonariusz', r'akcjonariusz')]
TYPY = [('objęcie / emisja', r'obj[eę]\w+ akcji|subskrypcj|praw\w* poboru|akcji serii|rejestracj\w+ podwyższenia'), ('program motywacyjny', r'opcj|motywac|warrant|przyznan'), ('darowizna / spadek', r'darowizn|spadek|dziedzicz'), ('zbycie', r'sprzeda|zbyci|zbyc'), ('zakup', r'nabyci|nabyć|nabył|zakup|kupn')]

def insider(t, b):
    txt = ((t or '') + ' ' + (b or '')[:1800]).lower(); o = {}
    o['rodzaj'] = next((k for k, rx in TYPY if re.search(rx, txt)), 'nieustalony')
    o['rola'] = next((k for k, rx in ROLES if re.search(rx, txt)), None)
    m = re.search(r'Pan(?:a|i|ią)?\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż-]+\s+[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż-]+)', b or '')
    if m: o['osoba'] = m.group(1)
    o['data_transakcji'] = None   # data w tresci to poczatek okresu metadanych, nie dzien transakcji
    # ilosc i cena sa w zalaczniku PDF; z tresci wychodza zle (wspolny stan posiadania itp.), wiec ich nie podajemy
    o['rynkowy'] = o['rodzaj'] in ('zakup', 'zbycie')   # tylko zakup/zbycie na rynku niesie sygnal; objecie i opcje to inna sprawa
    return o

def umowa(b, t_=''):
    """kwota umowy: pierwsza kwota stojaca przy slowach 'wartosc/wynagrodzenie/kwocie/wysokosci', inaczej najwieksza z tekstu"""
    b = b or ''; kand = []
    for m in re.finditer(r'(' + NUM + r')\s*(mld|mln|tys\.?)?\s*(z[łl]otych|z[łl]|PLN|EUR|euro|USD|CZK|GBP|CHF|NOK|SEK|HUF|DKK|UAH|RON)\b', b, re.I):
        v = num(m.group(1)); u = (m.group(2) or '').lower().rstrip('.')
        if not v: continue
        v *= {'mld': 1e9, 'mln': 1e6, 'tys': 1e3}.get(u, 1); w = 'PLN' if m.group(3).lower().startswith(('z', 'pln')) else m.group(3).upper().replace('EURO', 'EUR')
        ctx = b[max(0, m.start() - 70):m.start()]
        if re.search(r'nominaln|kapita[łl]\w*\s+(?:zak[łl]adow|podstawow)\w*|warto[śs]\w* rynku|rynku .{0,30}przekrocz|prognoz|wzrost|pozosta[łl]\w*|akredytyw|zobowi[ąa]zani\w+ z tytu[łl]u', ctx, re.I): continue
        kw = bool(re.search(r'warto[śs]\w*|wynagrodzeni\w*|kwo\w+|wysoko[śs]ci|cen[aęy]|limit', b[max(0, m.start() - 90):m.start()], re.I))
        pre45 = b[max(0, m.start() - 45):m.start()]; kwal = None
        if re.search(r'(?:przekracz\w*|powy[żz]ej|ponad|nie\s+mniej\s+ni[żz]|co\s+najmniej|min\.)\s*$', pre45, re.I): kwal = 'co najmniej'
        elif re.search(r'(?:do\s+(?:[łl][ąa]cznej\s+)?(?:maksymalnej\s+)?kwoty|nie\s+przekr\w+|nieprzekraczaj\w+|nie\s+wi[ęe]cej\s+ni[żz]|maksymaln\w*(?:\s+\w+){0,2}|\bdo)\s*$', pre45, re.I): kwal = 'do'
        elif re.search(r'(?:ok\.?|oko[łl]o|rz[ęe]du|szacun\w*\s+na(?:\s+ok\.?)?)\s*$', pre45, re.I): kwal = 'około'
        if re.search(r'kar\w*\s+umown|kapitalizacj|rezydualn|nominaln', b[max(0, m.start() - 120):m.start()], re.I): continue
        if re.search(r'sk[łl]adk\w*|wielko[śs]\w*\s+grupy|aktyw\w*\s+(?:pod\s+zarz|grupy)|przychod\w*\s+grupy\s+(?:ubezp|kapita)', b[max(0, m.start() - 120):m.start() + 40], re.I): continue  # wielkosc kontrahenta, nie wartosc umowy
        kand.append((m.start(), v, w, kw, kwal))
    o = {}
    if re.search(r'kredyt|po[żz]yczk|limit kredyt|zastaw', t_ or '', re.I): o['charakter'] = 'finansowanie / zabezpieczenie'
    if kand:
        kw = [k for k in kand if k[3]]; pool = kw or kand; roz = {(k[1], k[2]) for k in pool}
        o['liczba_kwot'] = len({(k[1], k[2]) for k in kand})
        if len(roz) == 1:   # jedna kwota (wszystkie wskazania takie same) - inaczej wolimy nic nie podawac niz podac zla
            pick = pool[0]; o['kwota'] = pick[1]; o['waluta'] = pick[2]; o['pewnosc'] = 'przy słowie kluczowym' if pick[3] else 'jedyna w tekście'
            if pick[4]: o['kwalifikator'] = pick[4]; o['pewnosc'] = 'przybliżona / graniczna'
            seg = b[pick[0]:pick[0] + 60].lower(); o['netto_brutto'] = 'netto' if re.search(r'netto', b[max(0, pick[0] - 60):pick[0] + 80].lower()) else 'brutto' if 'brutto' in seg else None
        else: o['pewnosc'] = 'wiele kwot - nie wybrano'
    return o

DATA = r'(\d{1,2}\s+(?:' + '|'.join(MIES) + r')\s+\d{4}|\d{1,2}[.]\d{2}[.]\d{4})'
NODIG = r'(?:(?!dzie[ńn]\s+(?:dywidendy|ustalenia)|dni\w*\s+dywidendy|nabycia)[\s\S]){0,170}?'
NOWYP = r'(?:(?!wyp[łl]at)[\s\S]){0,170}?'
def dywidenda(b, t_=''):
    """kwota na akcje, kwota laczna, dzien ustalenia praw, termin wyplaty (zaliczka tez); tylko to, co wprost w tresci"""
    b0 = re.sub(r'\s+', ' ', b or ''); b = re.sub(r'(\d),\s+(\d{2})\b', r'\1,\2', b0.split('Nazwa arkusza')[0]); o = {}
    for rx in (r'(?:na|przypadaj\w+ na)\s+(?:1|jedn\w+)\s+akcj\w*[^0-9]{0,70}?(' + NUM + r')\s*(?:z[łl]|PLN)', r'dywidend\w*\s+na\s+akcj\w*[^0-9]{0,15}(' + NUM + r')\s*(?:z[łl]|PLN)', r'(' + NUM + r')\s*(?:z[łl]\w*|PLN)\s+(?:brutto\s+)?(?:tj\.\s*[^.]{0,40}\s+)?na\s+(?:jedn\w+\s+|1\s+)?akcj', r'(' + NUM + r')\s*z[łl]\s+na\s+(?:jedn\w+|1)\s+akcj'):
        m = re.search(rx, b, re.I)
        if m:
            v = num(m.group(1))
            if v and v < 5000: o['na_akcje'] = v; break
    best = None; wal = 'PLN'
    for m in re.finditer(r'(' + NUM + r')\s*(z[łl]otych|z[łl]|PLN|EUR|USD)\b', b, re.I):
        v = num(m.group(1)); ctx = b[max(0, m.start() - 110):m.start()]
        post = b[m.end():m.end() + 160]
        if v and v >= 100000 and re.search(r'dywidend|zaliczk|przeznacz|kwot', ctx, re.I) and not re.search(r'kapita[łl]\w*\s+(?:zapasow|rezerwow)|zatrzyman|pokryci\w*\s+strat', ctx[-60:], re.I) and not re.match(r'[^.]{0,120}?(?:na\s+kapita[łl]|kapita[łl]\w*\s+(?:zapasow|rezerwow)|na\s+pokrycie)', post, re.I) and v != o.get('na_akcje'):
            if best is None or v > best: best = v; wal = _waluta(m.group(2))
    if best: o['kwota_laczna'] = best; o['waluta'] = wal
    RXD = r'(?:dzie[ńn],?\s+wed[łl]ug\s+kt[óo]rego|(?:dzie[ńn]|dniem|dnia)\s+(?:dywidendy|nabycia\s+prawa)|dzie[ńn]\s+(?:dywidendy|ustalenia|nabycia)|nabycia\s+prawa\s+do\s+(?:dywidendy|zaliczki)|uprawnion\w+\s+do\s+(?:dywidendy|zaliczki)|ustalenia\s+(?:praw|akcjonariuszy))' + NOWYP + DATA
    BAD = r'(?:(?:od|do|z)\s+dnia|zako[ńn]czon\w*\s+(?:w\s+dniu|dnia)|ko[ńn]cz[ąa]c\w*\s+si[ęe])\s*$'
    o['dzien_dywidendy'] = None
    m = re.search(DATA + r'\s*(?:roku|r\.)?\s*(?:_[^_]*_\s*)?jako\s+dzie[ńn]\s*(?:,\s*)?(?:wed[łl]ug|dywidend)', b, re.I)
    if m: o['dzien_dywidendy'] = data_pl(m.group(1))
    else:
        for m in re.finditer(RXD, b, re.I):
            if re.search(BAD, b[max(0, m.start(1) - 30):m.start(1)], re.I): continue
            o['dzien_dywidendy'] = data_pl(m.group(1)); break
    o['wyplata'] = None
    m = re.search(r'na\s+dzie[ńn]\s+' + DATA + r'[^.]{0,30}?(?:wyznaczon|ustalon)\w*\s+termin\w*\s+wyp[łl]at', b, re.I)
    if m: o['wyplata'] = data_pl(m.group(1))
    else:
        m = re.search(r'(?:dni\w*\s+wyp[łl]aty|termin\w*\s+wyp[łl]at\w*|wyp[łl]at\w+[^.]{0,70}?nast[ąa]pi)' + NODIG + DATA, b, re.I)
        if m and not re.search(r'zostan\w+\s+ustalon|ustal\w+\s+przez|zaopiniowan|rekomendacj|uchwa[łl]', b[max(0, m.start()):m.start(1)], re.I): o['wyplata'] = data_pl(m.group(1))
    if o['dzien_dywidendy'] and o['wyplata'] and o['wyplata'] < o['dzien_dywidendy']: o['wyplata'] = None
    o['zaliczka'] = bool(re.search(r'zaliczk', (t_ or '') + ' ' + b[:400], re.I))
    if re.search(r'zale[żz]n|podmiot\w* zale', t_ or '', re.I): o['od_zaleznej'] = True
    return o

UNIT = {'mld': 1000.0, 'mln': 1.0, 'tys': 0.001}
METR = [('przychody', r'przych[oó]d\w*(?:\s+netto)?(?:\s+ze\s+sprzeda[żz]y)?'), ('ebitda', r'(?:skorygowan\w+\s+)?ebitda'), ('ebit', r'\bebit\b|zysk\w*\s+operacyjn\w+|wynik\w*\s+operacyjn\w+'), ('netto', r'(?:zysk\w*|strat\w+|wynik\w*)\s+netto')]
def _kw(m_minus, m_num, m_unit, strata=False):
    v = num(m_num)
    if v is None: return None
    v *= UNIT.get((m_unit or 'mln').lower().rstrip('.'), 1.0)
    if m_minus: v = -abs(v)
    elif strata and v > 0: v = -v
    return v
def wyniki(b, t_=''):
    """wyniki/szacunki/prognozy: przychody, EBITDA, zysk operacyjny, zysk netto (mln waluty) i ten sam okres rok wczesniej, gdy komunikat to podaje.
    Tylko dane skonsolidowane (albo jedyne), tylko etykiety bez dopiskow (np. nie 'zysk netto ze sprzedazy'), a przy watpliwosci nic."""
    b = re.sub(r'\s+', ' ', (b or '').split('Nazwa arkusza')[0]); o = {}
    ms = re.search(r'skonsolid', b, re.I)
    if ms:   # tylko czesc skonsolidowana: od pierwszego 'skonsolidowane' do pierwszego 'jednostkowe ...' po nim
        mj = re.search(r'jednostkow\w+\s+(?:dane|szacunk\w+|wyniki|przych\w+|zysk\w*|strat\w+|wynik\w*)', b[ms.start():], re.I)
        b = b[ms.start():ms.start() + mj.start()] if mj else b[ms.start():]
    MIN = r'(minus\s+|-(?=\d)|–(?=\d))?'; CUR = r'(z[łl]\w*|PLN|EUR|USD)'
    LAB = [('przychody', r'przych[oó]d\w*(?:\s+netto)?(?:\s+ze\s+sprzeda[żz]y)?(?!\s+(?:ze\s+)?(?:segment|w\s+tym))'),
           ('ebitda', r'(?:skorygowan\w+\s+)?ebitda'),
           ('ebit', r'\bebit\b(?!da)|zysk\w*\s+(?:z\s+dzia[łl]alno[śs]ci\s+)?operacyjn\w+(?!\s+(?:przed))|wynik\w*\s+operacyjn\w+'),
           ('netto', r'(?:zysk\w*|strat\w+|wynik\w*)\s+netto(?!\s+(?:ze\s+sprzeda|z\s+dzia[łl]alno|przypadaj|skorygowan|na\s+sprzeda|przed|brutto))')]
    zajete = set()
    for key, lab in LAB:
        for m in re.finditer(lab, b, re.I):
            if re.search(r'wzrost|spadek|spadł|wzrósł|obni[żz]|zmniejsz|zwi[ęe]ksz|zmian\w*|ze sprzeda[żz]y\s*$|brutto\s*$|o\s*$|skorygowan\w+\s*$|przypadaj\w+\s*$', b[max(0, m.start() - 22):m.start()], re.I): continue
            tail = b[m.end():m.end() + 170]
            mv = re.match(r'((?:(?!wobec|w por[óo]wnaniu|analogiczn|poprzedni)[^0-9]){0,110}?)' + MIN + r'(' + NUM + r')\s*(mld|mln|tys\.?)\s*' + CUR, tail, re.I)
            if not mv: continue
            vpos = m.end() + mv.start(3)
            if vpos in zajete: continue   # ta sama liczba nie moze byc dwiema pozycjami
            strata = bool(re.match(r'strat', m.group(0), re.I)); v = _kw(mv.group(2), mv.group(3), mv.group(4), strata)
            if v is None: continue
            zajete.add(vpos); o[key] = v; o['waluta'] = _waluta(mv.group(5))
            rest = tail[mv.end():mv.end() + 170]
            mp = re.match(r'[^0-9]{0,30}?(?:\bwobec\b|w por[óo]wnaniu(?:\s+do|\s+z)?|\bvs\.?|wzgl[ęe]dem)(?:(?!wynios|wynosi)[^0-9]){0,60}?' + MIN + r'(' + NUM + r')\s*(mld|mln|tys\.?)\s*' + CUR, rest, re.I) \
                or re.match(r'[^0-9]{0,200}?w\s+kt[óo]r\w+\s+(?:\w+\s+){0,4}?(?:wynios\w+|wynosi\w+|by[łl]\w+)\s*' + MIN + r'(' + NUM + r')\s*(mld|mln|tys\.?)\s*' + CUR, rest, re.I)
            if mp:
                okno = rest[:mp.end() + 25]
                o[key + '_poprz'] = _kw(mp.group(1), mp.group(2), mp.group(3), strata and not re.search(r'zysk', okno, re.I))
            break
    if not any(k in o for k, _ in [(x[0], 0) for x in LAB]): return {}
    tt = (t_ or '') + ' ' + b[:300]
    mo = re.search(r'(I{1,3}V?|IV)\s+kwarta[łl]\w*\s+(\d{4})|(trzy|dziewi[ęe][ćc]|sze[śs][ćc]|dwana[śs]cie|\d+)\s+(?:kwarta[łl]\w*|miesi[ęe]c\w*)\s+(\d{4})|(I|II)\s+p[óo][łl]rocz\w*\s+(\d{4})|za\s+(?:rok\s+)?(\d{4})', tt, re.I)
    o['okres'] = re.sub(r'\s+', ' ', mo.group(0)).strip() if mo else None
    if re.search(r'trzech\s+kwarta|dziewi[ęe]ciu\s+miesi|narastaj|\bI-III\b', b[:300], re.I) and o.get('okres'): o['okres'] = '3 kwartały narastająco (' + o['okres'] + ')'
    o['rodzaj'] = 'prognoza' if re.search(r'prognoz', tt[:200], re.I) else 'szacunek' if re.search(r'szacun|wst[ęe]pn', tt[:200], re.I) else 'wyniki'
    return o

def run():
    c = sqlite3.connect(DB, timeout=120)
    c.execute('create table if not exists wyciag(geru_id integer primary key, typ text, dane text)')
    n = 0; st = {}
    for gid, t, b, cat in c.execute("select r.geru_id, r.title, r.body, k.cat from reports r join klasa k using(geru_id) where length(r.body)>200 and k.cat in ('insider','insider_kupno','insider_sprzedaz','skup_akcji','umowa_znaczaca','dywidenda','szacunek_wynikow')").fetchall():
        if cat.startswith('insider'): typ, o = 'insider', insider(t, b)
        elif cat == 'skup_akcji':
            if re.search(r'art\.?\s*19|osob\w+ (pe[łl]nia|blisko)|transakcj\w+ (osob|na akcjach)', (t or '') + (b or '')[:600], re.I): typ, o = 'insider', insider(t, b)
            else: typ, o = 'skup', skup(b, t)
        elif cat == 'umowa_znaczaca': typ, o = 'umowa', umowa(b, t)
        elif cat == 'szacunek_wynikow': typ, o = 'wyniki', wyniki(b, t)
        else: typ, o = 'dywidenda', (dywidenda(b, t) if re.search(r'dywidend|zaliczk', t or '', re.I) else {})
        c.execute('insert or replace into wyciag values(?,?,?)', (gid, typ, json.dumps(o, ensure_ascii=False))); n += 1; st[typ] = st.get(typ, 0) + 1
    for gid, d in c.execute("select geru_id, dane from wyciag where typ='wyniki'").fetchall():
        o = json.loads(d); up = dn = 0
        for k in ('przychody', 'ebitda', 'ebit', 'netto'):
            v, p = o.get(k), o.get(k + '_poprz')
            if v is not None and p is not None and v != p: up += v > p; dn += v < p
        net = o.get('netto')
        nd = -1 if ((net is not None and net < 0) or (o.get('ebitda') is not None and o['ebitda'] < 0)) else (1 if up > dn else -1 if dn > up else None)
        if False and nd is not None and o.get('rodzaj') != 'prognoza': c.execute("update klasa set dir=?, metoda='regula_tresc' where geru_id=? and metoda!='ai'", (nd, gid))
    c.commit(); print('wyciag', n, st)

if __name__ == '__main__': run()

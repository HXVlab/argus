"""Lista spolek GPW + dane z kart spolek (info, wskazniki, notowanie biezace). Tryb: list | cards | snap"""
import sys, re, time
from common import *

def lista(c):
    t = get(BASE + 'ajaxindex.php?start=search&format=html&action=GPWListaSp&searchCompany=')
    n = 0
    for isin, name, tick in re.findall(r'data-isin="([A-Z0-9]{12})">(.*?)\s*\(([^()]*)\)</span>', t):
        c.execute('insert or ignore into companies(isin,name,ticker) values(?,?,?)', (isin, html.unescape(name), tick)); n += 1
    c.commit(); print('spolek na liscie:', n)

def field(txt, label, nxt):
    m = re.search(re.escape(label) + r'\s*(.*?)\s*(?:' + '|'.join(re.escape(x) for x in nxt) + r'|$)', txt)
    return m.group(1).strip() if m else None

def card(c, isin):
    base = BASE + f'ajaxindex.php?format=html&action=GPWListaSp&gls_isin={isin}&lang=PL&start='
    info = text(get(base + 'infoTab')); time.sleep(PAUSE)
    ind = text(get(base + 'indicatorsTab')); time.sleep(PAUSE)
    labels = ['Na giełdzie od:', 'Liczba wyemitowanych akcji:', 'Wartość rynkowa (mln zł):', 'Nazwa:', 'Skrót:', 'Nazwa pełna:', 'Adres siedziby:', 'Województwo:', 'Prezes Zarządu:', 'Numer telefonu:', 'Numer faksu:', 'Strona www:', 'E-mail:']
    g = lambda l: field(info, l, [x for x in labels if x != l])
    seg = re.search(r'Rynek/Segment\s*(.*?)\s*Sektor', ind); sec = re.search(r'Sektor\s*(.*?)\s*Liczba wyemitowanych', ind)
    bv = re.search(r'Wartość księgowa \(mln zł\)\s*([\d ,.\-]+)', ind); pb = re.search(r'C/WK\s*([\d,.\-]+)', ind); pe = re.search(r'C/Z\s*([\d,.\-]+)', ind); dy = re.search(r'Stopa dywidendy \(%\)\s*([\d,.\-]+)', ind)
    c.execute('''update companies set short=?, full_name=?, sector=?, segment=?, listed_since=?, shares=?, market_cap_mln=?, book_value_mln=?, pb=?, pe=?, div_yield=?, address=?, voivodeship=?, ceo=?, www=?, email=?, updated_at=? where isin=?''',
              (g('Nazwa:'), g('Nazwa pełna:'), sec and sec.group(1), seg and seg.group(1), g('Na giełdzie od:'), num(g('Liczba wyemitowanych akcji:')), num(g('Wartość rynkowa (mln zł):')),
               bv and num(bv.group(1)), pb and num(pb.group(1)), pe and num(pe.group(1)), dy and num(dy.group(1)), g('Adres siedziby:'), g('Województwo:'), g('Prezes Zarządu:'), g('Strona www:'), ' '.join(sorted(set(re.findall(r'[\w.+-]+@[\w.-]+\.\w+', info)))) or None, time.time(), isin))
    c.commit()

def snap(c, isin):
    q = text(get(BASE + f'ajaxindex.php?format=html&action=GPWListaSp&gls_isin={isin}&lang=PL&start=quotationsTab'))
    def f(rx):
        m = re.search(rx, q); return m
    last = f(r'Kurs ostatni\s*([\d ,.\-]+)'); ch = f(r'Zmiana\s*(-?[\d,.]+)\s*\((-?[\d.,]+)%\)'); bid = f(r'Oferta kupna\s*([\d ,.\-]+)'); ask = f(r'Oferta sprzedaży\s*([\d ,.\-]+)')
    lo = f(r'Min\.\s*([\d ,.\-]+)'); hi = f(r'Max\.\s*([\d ,.\-]+)'); vol = f(r'Wol\. obrotu \(szt\.\)\s*([\d ]+)'); tov = f(r'Wart\. obrotu\s*([\d ,.]+)')
    h52 = f(r'Max historyczny \(52 tyg\.\)\s*([\d ,.]+)'); l52 = f(r'Min historyczny \(52 tyg\.\)\s*([\d ,.]+)'); idx = f(r'Przynależność do indeksu\s*(.*?)\s*Bieżące')
    c.execute('insert or replace into snapshots values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (isin, time.time(), last and num(last.group(1)), ch and num(ch.group(1)), ch and num(ch.group(2)), bid and num(bid.group(1)), ask and num(ask.group(1)),
              lo and num(lo.group(1)), hi and num(hi.group(1)), vol and int(num(vol.group(1)) or 0), tov and num(tov.group(1)), h52 and num(h52.group(1)), l52 and num(l52.group(1)), idx and idx.group(1).replace(' ,', ',')))
    c.commit()

if __name__ == '__main__':
    c = db(); mode = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if mode == 'list': lista(c)
    elif mode == 'cards':
        todo = [r[0] for r in c.execute('select isin from companies where updated_at is null')]
        for i, isin in enumerate(todo):
            try: card(c, isin)
            except Exception as e: print('blad', isin, e)
            if i % 20 == 0: print(f'cards {i}/{len(todo)}', flush=True)
    elif mode == 'snap':
        todo = [r[0] for r in c.execute('select isin from companies')]
        for i, isin in enumerate(todo):
            try: snap(c, isin)
            except Exception as e: print('blad', isin, e)
            time.sleep(PAUSE)
            if i % 40 == 0: print(f'snap {i}/{len(todo)}', flush=True)

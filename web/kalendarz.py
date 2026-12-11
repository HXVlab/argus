"""Kalendarz zdarzen: komunikaty o WZA, dywidendach, terminach raportow; data wydarzenia z tytulu (gdy ja zawiera), inaczej data komunikatu."""
import os, re, sqlite3, datetime
from fastapi import APIRouter
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
router = APIRouter(prefix='/api/kalendarz')
MIES = {'stycznia': 1, 'lutego': 2, 'marca': 3, 'kwietnia': 4, 'maja': 5, 'czerwca': 6, 'lipca': 7, 'sierpnia': 8, 'wrzesnia': 9, 'września': 9, 'pazdziernika': 10, 'października': 10, 'listopada': 11, 'grudnia': 12}
R1 = re.compile(r'(\d{1,2})[.\-/](\d{1,2})[.\-/](20\d\d)'); R2 = re.compile(r'(\d{1,2})\s+(' + '|'.join(MIES) + r')\s+(20\d\d)', re.I)
def data_w_tytule(t):
    m = R1.search(t or '')
    try:
        if m: return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        m = R2.search(t or '')
        if m: return datetime.date(int(m.group(3)), MIES[m.group(2).lower()], int(m.group(1))).isoformat()
    except ValueError: pass
    return None
ETY = {'wza': 'WZA', 'dywidenda': 'Dywidenda', 'termin_raportu': 'Termin raportu'}

@router.get('')
def kalendarz(od: str = '', do: str = '', kat: str = ''):
    od = od or (datetime.date.today() - datetime.timedelta(days=3)).isoformat(); do = do or (datetime.date.today() + datetime.timedelta(days=90)).isoformat()
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); c.row_factory = sqlite3.Row; out = []
    cats = [kat] if kat in ETY else list(ETY)
    for r in c.execute(f"select r.geru_id, r.published_at, r.isin, r.title, co.ticker, co.short, co.name from reports r join klasa k using(geru_id) left join companies co on co.isin=r.isin where k.cat in ({','.join('?' * len(cats))}) and r.published_at >= date(?, '-120 day') order by r.published_at desc", (*cats, od)):
        k = c.execute('select cat from klasa where geru_id=?', (r['geru_id'],)).fetchone()['cat']; dt = data_w_tytule(r['title'])
        data = dt or r['published_at'][:10]
        if data < od or data > do: continue
        out.append({'data': data, 'z_tytulu': bool(dt), 'kat': ETY[k], 'isin': r['isin'], 'ticker': r['ticker'], 'name': r['short'] or r['name'] or r['isin'], 'tytul': r['title'], 'opublikowano': r['published_at'][:16]})
    out.sort(key=lambda x: (x['data'], x['ticker'] or '')); c.close(); return out

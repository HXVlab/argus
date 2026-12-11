"""Kolektor raportow ESPI/EBI z publicznej listy GPW (https://www.gpw.pl/komunikaty).

Zasady: tylko publiczne dane emitentow, 1 zapytanie na ~1,5 s, jawny User-Agent,
bez omijania zabezpieczen. Wyniki lokalnie w SQLite (dane/gielda.db)."""
import re, html, time, sqlite3, sys, os, urllib.request, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
BASE = 'https://www.gpw.pl/'
NCB = 'https://newconnect.pl/'   # komunikaty spolek NewConnect (ten sam endpoint, osobna numeracja geru_id, ok. 245 tys.)
def base_for(gid): return NCB if int(gid) < 300000 else BASE
UA = 'gielda-research/0.1 (nekomercyjne badanie publicznych komunikatow ESPI/EBI)'
PAUSE = 1.5

def db():
    c = sqlite3.connect(DB, timeout=180); c.execute('pragma busy_timeout=180000')
    c.executescript('''
    create table if not exists reports(
      geru_id integer primary key, published_at text, kind text, system text, number text,
      issuer text, isin text, title text, price real, change_pct real,
      body text, detail_at real, fetched_at real);
    create table if not exists attachments(report_id integer, name text, url text, primary key(report_id, url));
    create index if not exists ix_rep_isin on reports(isin);
    create index if not exists ix_rep_pub on reports(published_at);
    ''')
    return c

def get(url, tries=4, base=None):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'X-Requested-With': 'XMLHttpRequest', 'Referer': (base or BASE) + 'komunikaty'})
            with urllib.request.urlopen(req, timeout=30) as r: return r.read().decode('utf-8', 'ignore')
        except Exception as e:
            time.sleep(3 * (i + 1))
    raise RuntimeError('fetch failed: ' + url)

def num(s):
    try: return float(s.replace(' ', '').replace('\xa0', '').replace(',', '.').replace('%', ''))
    except Exception: return None

def parse_list(t):
    out = []
    for it in re.findall(r'<li style=.*?</li>', t, re.S):
        d = re.search(r'class="date">([^<]*)<', it); a = re.search(r'<a href="(komunikat\?geru_id=(\d+))[^"]*">\s*(.*?)\s*</a>', it, re.S)
        if not d or not a: continue
        parts = [p.strip() for p in d.group(1).split('|')]
        if len(parts) < 4: continue
        issuer = re.sub(r'\s+', ' ', html.unescape(a.group(3)))
        isin = re.search(r'\(([A-Z]{2}[A-Z0-9]{9}\d)\)', issuer)
        k = re.search(r'Kurs</small>\s*([^<]*)', it); z = re.search(r'Zmiana</small>\s*([^<]*)', it)
        ts = re.match(r'(\d\d)-(\d\d)-(\d{4}) (\d\d:\d\d:\d\d)', parts[0])
        pub = f'{ts.group(3)}-{ts.group(2)}-{ts.group(1)} {ts.group(4)}' if ts else parts[0]
        tt = re.search(r'title=([^&"]*)', a.group(1) + '&')  # tytul bywa w URL
        title = urllib.parse.unquote_plus(re.search(r'title=([^&]*)', html.unescape(re.search(r'href="([^"]+)"', it).group(1))).group(1)) if re.search(r'title=', it) else ''
        out.append((int(a.group(2)), pub, parts[1], parts[2], parts[3], re.sub(r'\s*\(.*$', '', issuer), isin.group(1) if isin else None, title, num(k.group(1)) if k else None, num(z.group(1)) if z else None))
    return out

def collect_list(limit_total=300, page=50, start=0, base=None):
    base = base or BASE
    c = db(); n_new = 0
    for off in range(start, limit_total, page):
        q = urllib.parse.urlencode([('action', 'GPWEspiReportUnion'), ('start', 'ajaxSearch'), ('page', 'komunikaty'), ('format', 'html'), ('lang', 'PL'), ('letter', ''), ('offset', off), ('limit', page), ('categoryRaports[]', 'EBI'), ('categoryRaports[]', 'ESPI'), ('typeRaports[]', 'RB'), ('typeRaports[]', 'O'), ('typeRaports[]', 'P'), ('qs', '')])
        rows = parse_list(get(base + 'ajaxindex.php?' + q, base=base))
        if not rows: break
        for r in rows:
            cur = c.execute('insert or ignore into reports(geru_id,published_at,kind,system,number,issuer,isin,title,price,change_pct,fetched_at) values(?,?,?,?,?,?,?,?,?,?,?)', r + (time.time(),)); n_new += cur.rowcount
        c.commit(); print(f'offset {off}: {len(rows)} rows, new total {n_new}', flush=True); time.sleep(PAUSE)
    return n_new

def collect_detail(where="title like '%transakcj%'", limit=50):
    c = db(); ids = [r[0] for r in c.execute(f"select geru_id from reports where detail_at is null and ({where}) order by published_at desc limit ?", (limit,))]
    for gid in ids:
        try: b0 = base_for(gid); t = get(b0 + f'komunikat?geru_id={gid}', base=b0)
        except RuntimeError as e: print('detail blad', gid, flush=True); time.sleep(5); continue
        txt = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<script.*?</script>|<style.*?</style>|<[^>]+>', ' ', t))).strip()
        i = txt.find('Treść raportu:'); body = txt[i:i + 6000] if i >= 0 else ''
        c.execute('update reports set body=?, detail_at=? where geru_id=?', (body, time.time(), gid))
        for m in re.finditer(r'href="(attachment/[^"]+)"', t): c.execute('insert or ignore into attachments values(?,?,?)', (gid, m.group(1).split(',')[0].replace('attachment/', ''), b0 + m.group(1)))
        c.commit(); print('detail', gid, len(body), flush=True); time.sleep(PAUSE)

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'list': collect_list(int(sys.argv[2]) if len(sys.argv) > 2 else 300, start=int(sys.argv[3]) if len(sys.argv) > 3 else 0)
    elif cmd == 'nc': collect_list(int(sys.argv[2]) if len(sys.argv) > 2 else 300, start=int(sys.argv[3]) if len(sys.argv) > 3 else 0, base=NCB)
    elif cmd == 'detail': collect_detail(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 50)

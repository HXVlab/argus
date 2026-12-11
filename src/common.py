import re, html, time, sqlite3, os, urllib.request, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, '..', 'dane', 'gielda.db')
BASE = 'https://www.gpw.pl/'
UA = 'gielda-research/0.1 (nekomercyjne badanie publicznych danych GPW)'
PAUSE = 1.5

def db():
    c = sqlite3.connect(DB)
    c.executescript('''
    create table if not exists companies(isin text primary key, name text, ticker text, short text, full_name text, sector text, segment text, listed_since text,
      shares integer, market_cap_mln real, book_value_mln real, pb real, pe real, div_yield real, address text, voivodeship text, ceo text, www text, email text, updated_at real);
    create table if not exists snapshots(isin text, taken_at real, last real, change_abs real, change_pct real, bid real, ask real, low real, high real, volume integer, turnover real,
      hi52 real, lo52 real, indices text, primary key(isin, taken_at));
    create table if not exists quotes(isin text, date text, open real, high real, low real, close real, change_pct real, turnover_k real, primary key(isin, date));
    create index if not exists ix_quotes_date on quotes(date);
    ''')
    return c

def get(url, tries=4, ajax=True, post=None):
    for i in range(tries):
        try:
            h = {'User-Agent': UA, 'Referer': BASE}
            if ajax: h['X-Requested-With'] = 'XMLHttpRequest'
            req = urllib.request.Request(url, headers=h, data=post)
            with urllib.request.urlopen(req, timeout=40) as r: return r.read().decode('utf-8', 'ignore')
        except Exception:
            time.sleep(3 * (i + 1))
    raise RuntimeError('fetch failed: ' + url)

def text(t):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<script.*?</script>|<style.*?</style>|<[^>]+>', ' ', t))).strip()

def num(s):
    if s is None: return None
    s = str(s).replace('\xa0', '').replace(' ', '').replace(',', '.').replace('%', '')
    m = re.search(r'-?\d+(\.\d+)?', s)
    try: return float(m.group(0)) if m else None
    except Exception: return None

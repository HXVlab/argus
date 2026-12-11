"""Codzienna kopia gielda.db i intraday.db (sqlite backup API, spojna przy dzialajacych kolektorach), rotacja 7 dni, kompresja gzip."""
import sqlite3, os, gzip, shutil, datetime, glob
HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, '..', 'dane'); B = os.path.join(HERE, '..', 'backup')
os.makedirs(B, exist_ok=True); dzien = datetime.date.today().isoformat()
for nm in ('gielda', 'intraday'):
    tmp = os.path.join(B, f'{nm}-{dzien}.db'); out = tmp + '.gz'
    if os.path.exists(tmp): os.remove(tmp)
    src = sqlite3.connect(os.path.join(D, nm + '.db'), timeout=300); dst = sqlite3.connect(tmp)
    src.backup(dst, pages=2000, sleep=0.05); dst.close(); src.close()
    ok = sqlite3.connect(tmp).execute('pragma quick_check').fetchone()[0]
    if ok != 'ok': print('BLAD quick_check', nm, ok); os.remove(tmp); continue
    with open(tmp, 'rb') as f, gzip.open(out, 'wb', 5) as g: shutil.copyfileobj(f, g)
    os.remove(tmp)
    for ext in ('-wal', '-shm'):
        if os.path.exists(tmp + ext): os.remove(tmp + ext)
    print(nm, out, round(os.path.getsize(out) / 2**20), 'MB')
    for old in sorted(glob.glob(os.path.join(B, nm + '-*.db.gz')))[:-7]: os.remove(old)

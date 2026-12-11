"""Sygnaly z komunikatow: transakcje osob zarzadzajacych (art. 19 MAR) - kierunek nabycie/zbycie, rola, z tresci komunikatu.
Cena i wolumen sa w zalaczniku PDF (nie parsujemy), wiec liczymy zdarzenia i kierunek. Uruchamiac po pobraniu tresci (gpw_espi.py detail)."""
import re, sqlite3, os
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
ROLES = [('prezes', r'prezes'), ('czlonek_zarzadu', r'członk\w* zarządu|wiceprezes'), ('rada_nadzorcza', r'rad\w* nadzorcz'), ('osoba_blisko_zwiazana', r'blisko związan'), ('prokurent', r'prokurent')]

def run():
    c = sqlite3.connect(DB, timeout=60)
    c.execute('create table if not exists insider(geru_id integer primary key, isin text, date text, direction text, role text, issuer text)')
    n = 0
    for gid, isin, pub, issuer, title, body in c.execute("select geru_id, isin, published_at, issuer, title, body from reports where (title like '%art. 19%' or title like '%MAR%' or title like '%transakcj%') and body is not null and body!=''").fetchall():
        b = (body or '').lower(); nab = bool(re.search(r'nabyci|zakup|obj[eę]ci', b)); zby = bool(re.search(r'zbyci|sprzeda', b))
        d = 'mieszane' if nab and zby else 'nabycie' if nab else 'zbycie' if zby else 'nieznane'
        role = next((k for k, rx in ROLES if re.search(rx, b)), 'inna')
        c.execute('insert or replace into insider values(?,?,?,?,?,?)', (gid, isin, pub[:10], d, role, issuer)); n += 1
    c.commit(); print('insider', n)

if __name__ == '__main__': run()

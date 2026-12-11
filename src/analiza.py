"""Zestawienia z bazy komunikatow ESPI/EBI."""
import sqlite3, os, re, collections
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'gielda.db')
c = sqlite3.connect(DB)
CAT = [('Transakcje osób zarządzających (MAR 19)', r'transakcj|art\. ?19'), ('Dywidenda', r'dywiden'), ('Skup akcji własnych', r'skup|nabyci[ea] akcji własnych'),
       ('Raport okresowy / wyniki', r'raport (roczny|okresowy|półroczny|kwartalny)|wyniki|przychod|sprawozdani'), ('Zmiany we władzach', r'rezygnac|powołani|odwołani|zarząd|rada nadzorcza'),
       ('Walne zgromadzenie', r'walne|zwołani|uchwał'), ('Emisja / kapitał', r'emisj|kapitał|obligacj|podwyższeni'), ('Umowy', r'umow|zamówieni|kontrakt')]
def cat(t):
    for n, rx in CAT:
        if re.search(rx, t or '', re.I): return n
    return 'Inne'
rows = c.execute('select published_at, issuer, isin, title, price, change_pct, system from reports').fetchall()
print(f'Raportów: {len(rows)}, od {min(r[0] for r in rows)} do {max(r[0] for r in rows)}, spółek: {len({r[2] for r in rows if r[2]})}')
print('\nWedług kategorii:')
cn = collections.Counter(cat(r[3]) for r in rows)
for k, v in cn.most_common(): print(f'  {v:5d}  {k}')
print('\nNajaktywniejsze spółki (liczba komunikatów):')
for k, v in collections.Counter(r[1] for r in rows).most_common(10): print(f'  {v:4d}  {k[:60]}')
print('\nKomunikaty na dzień (ostatnie 10 dni):')
d = collections.Counter(r[0][:10] for r in rows)
for k in sorted(d)[-10:]: print(f'  {k}  {d[k]}')
print('\nSpółki z komunikatami i największą zmianą kursu w chwili pobrania (zmiana z listy GPW dotyczy ostatniej sesji, nie dnia raportu):')
last = {}
for r in sorted(rows): last[r[2]] = r
mv = sorted(((abs(r[5]), r) for r in last.values() if r[5] is not None), reverse=True)[:8]
for _, r in mv: print(f'  {r[5]:+6.2f}%  kurs {r[4]}  {r[1][:50]}  ({r[0][:10]})')

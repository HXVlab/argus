"""Losowy blizniak konta demo (krok 12 planu): te same pieniadze, ta sama liczba spolek, ten sam prog plynnosci i rytm rebalansu, ale spolki LOSOWE.
Tylko wycena, bez transakcji. Liczone deterministycznie (seed = konto + data rebalansu) z notowan, wiec kazdy moze to odtworzyc.
Pokazuje mediane 25 losowych portfeli i pasmo 10-90%: czy konto bije przypadek."""
import numpy as np, datetime
import radar
KOSZT = 0.004   # prowizja 0,3% + pol spreadu, na strone (uproszczenie, jak w karcie strategii dla plynnych)

def krzywa(c, pid, p, spec, rebal_dni, ile=25):
    pr = radar.PROFILE.get(spec.get('radar_profil', '100k'), radar.PROFILE['100k']); n = int(spec.get('top_n', pr['n'])); obrot = pr['obrot']
    t0 = datetime.date.fromtimestamp(p['created_at']).isoformat()
    dates = [r['date'] for r in c.execute('select distinct date from quotes where date>=? order by date', (t0,))]
    if not dates: return None
    depo = sum(r['amount'] for r in c.execute("select amount from cash_moves where portfolio_id=? and kind in ('deposit','withdraw')", (pid,)))
    allq = {}
    for r in c.execute('select isin, date, close from quotes where date>=? and close>0', (dates[0],)): allq.setdefault(r['isin'], {})[r['date']] = r['close']
    # plynnosc: srednia 60 sesji do dnia zakupu
    def uni(d):
        rows = c.execute('select isin, avg(turnover_k) a from (select isin, turnover_k, date from quotes where date<=? and date>=date(?, "-100 day")) group by isin having a>=? and count(*)>=30', (d, d, obrot)).fetchall()
        return sorted(r['isin'] for r in rows if r['isin'] in allq and d in allq[r['isin']] and allq[r['isin']][d] >= 1)
    reb = dates[::max(1, rebal_dni)]; U = {d: uni(d) for d in reb}; runs = []
    for k in range(ile):
        val = depo; hold = {}; eq = []
        for i, d in enumerate(dates):
            if d in U:    # rebalans: sprzedaz wszystkiego i zakup losowych n (koszt obu stron)
                if hold: val = sum(q * allq[s].get(d, allq[s].get(max((x for x in allq[s] if x <= d), default=None), 0)) for s, q in hold.items()) * (1 - KOSZT)
                rng = np.random.default_rng(int(pid) * 100000 + int(d.replace('-', '')) % 100000 + k); pool = U[d]
                pick = list(rng.choice(pool, size=min(n, len(pool)), replace=False)) if pool else []
                hold = {s: (val * (1 - KOSZT) / len(pick)) / allq[s][d] for s in pick} if pick else {}
                if not pick: eq.append(val); continue
            v = sum(q * (allq[s].get(d) or allq[s][max(x for x in allq[s] if x <= d)]) for s, q in hold.items()) if hold else val
            eq.append(v)
        runs.append(eq)
    A = np.array(runs)
    return [{'x': d, 'y': round(float(np.median(A[:, i])), 2), 'lo': round(float(np.percentile(A[:, i], 10)), 2), 'hi': round(float(np.percentile(A[:, i], 90)), 2)} for i, d in enumerate(dates)]

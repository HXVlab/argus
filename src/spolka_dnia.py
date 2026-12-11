"""Spolka dnia: z minutowych tikow (intraday.db) + notowan dziennych + komunikatow wybiera najciekawsze momenty sesji.
Typy: noz (spadek w ciagu dnia przy duzym obrocie), rakieta (szybki wzrost w oknie 20 min z obrotem), komunikat (ruch kursu w 30 min po komunikacie, obrot ponad norme).
Wynik: dane/spolka_dnia_RRRR-MM-DD.json + wydruk. Progi na gorze pliku. Nie wnioskuje przyczyny: pokazuje tylko zbieznosc w czasie.
CLI: python3 spolka_dnia.py [RRRR-MM-DD]"""
import sys, os, json, sqlite3, datetime, math
from zoneinfo import ZoneInfo
HERE = os.path.dirname(os.path.abspath(__file__)); TZ = ZoneInfo('Europe/Warsaw')
MIN_OBROT_DNIA_K = 300       # tys. zl obrotu w dniu, zeby spolka w ogole liczyla sie do filmu
MIN_OBROT_OKNA_K = 60        # tys. zl obrotu w oknie ruchu
OKNO_MIN = 20                # okno rakiety/spadku
PO_KOM_MIN = 30              # okno po komunikacie
SKIP_START_MIN = 9 * 60 + 25 # ruchy z pierwszych minut po otwarciu (kojarzenie) pomijamy
MIN_RUCH_NOZ = 5.0; MIN_RUCH_RAKIETA = 5.0; MIN_RUCH_KOM = 2.0; MIN_RAZY_KOM = 3.0

def hm(ts): d = datetime.datetime.fromtimestamp(ts, TZ); return d.hour * 60 + d.minute + d.second / 60
def fmt(m): return f'{int(m // 60)}:{int(m % 60):02d}'

def run(day=None):
    ci = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "intraday.db")}?mode=ro', uri=True)
    cg = sqlite3.connect(f'file:{os.path.join(HERE, "..", "dane", "gielda.db")}?mode=ro', uri=True)
    if not day:
        mx = ci.execute('select max(ts) from ticks').fetchone()[0]; day = datetime.datetime.fromtimestamp(mx, TZ).date().isoformat()
    d0 = datetime.datetime.fromisoformat(day).replace(tzinfo=TZ); t0 = int(d0.timestamp()); t1 = t0 + 86400
    nm = {r[0]: (r[1], r[2], r[3] or 'GPW') for r in cg.execute("select isin, ticker, coalesce(short, name), rynek from companies")}
    ticks = {}
    for isin, ts, last, turn in ci.execute('select isin, ts, last, turn_k from ticks where ts>=? and ts<? and last>0 order by isin, ts', (t0, t1)):
        ticks.setdefault(isin, []).append((hm(ts), last, turn or 0))
    kom = {}
    for gid, isin, pa, ti, cat in cg.execute("select r.geru_id, r.isin, r.published_at, r.title, coalesce(k.cat,'inne') from reports r left join klasa k using(geru_id) where substr(r.published_at,1,10)=? order by r.published_at", (day,)):
        d = datetime.datetime.fromisoformat(pa); kom.setdefault(isin, []).append((d.hour * 60 + d.minute + d.second / 60, ti, cat, pa, gid))
    out = {'dzien': day, 'noz': [], 'rakieta': [], 'komunikat': [], 'komunikatow_dzis': sum(len(v) for v in kom.values()), 'spolek_z_tikami': len(ticks)}
    for isin, s in ticks.items():
        if isin not in nm or len(s) < 8: continue
        tk, name, rynek = nm[isin]
        pc = cg.execute('select close from (select date, close from quotes where isin=? union all select date, close from daily where isin=?) where date<? and close is not null order by date desc limit 1', (isin, isin, day)).fetchone()
        if not pc or not pc[0]: continue
        pc = pc[0]; last = s[-1][1]; obrot = s[-1][2]
        if obrot < MIN_OBROT_DNIA_K: continue
        avg = cg.execute('select avg(t) from (select coalesce(turnover_k, volume*close/1000.0) t from quotes where isin=? and date<? order by date desc limit 20)', (isin, day)).fetchone()[0]
        razy = obrot / avg if avg and avg > 0 else None
        base = {'tk': tk, 'nazwa': name, 'rynek': rynek, 'isin': isin, 'kurs': last, 'zm_dnia': round((last / pc - 1) * 100, 2), 'obrot_k': round(obrot), 'razy_obrot': round(razy, 1) if razy else None, 'poprz_zamkn': pc}
        # noz: dzien na minusie, tendencja w dol
        if base['zm_dnia'] <= -MIN_RUCH_NOZ:
            lo = min(s, key=lambda p: p[1]); out['noz'].append({**base, 'wynik': round(abs(base['zm_dnia']) * math.log10(1 + obrot), 2), 'minimum': lo[1], 'godz_min': fmt(lo[0])})
        # rakieta: najwiekszy wzrost w oknie
        best = None; j = 0
        for k in range(len(s)):
            while s[k][0] - s[j][0] > OKNO_MIN: j += 1
            seg = [p for p in s[j:k + 1] if p[0] >= SKIP_START_MIN]
            if len(seg) < 2: continue
            lo = min(seg, key=lambda p: p[1])
            if lo[0] < s[k][0] and s[k][1] > lo[1]:
                up = (s[k][1] / lo[1] - 1) * 100; ob = s[k][2] - lo[2]
                if ob >= MIN_OBROT_OKNA_K and (not best or up > best[0]): best = (up, lo, s[k], ob)
        if best and best[0] >= MIN_RUCH_RAKIETA:
            up, lo, hi, ob = best; out['rakieta'].append({**base, 'wynik': round(up * math.log10(1 + ob), 2), 'ruch_proc': round(up, 1), 'od': fmt(lo[0]), 'do': fmt(hi[0]), 'cena_od': lo[1], 'cena_do': hi[1], 'obrot_okna_k': round(ob)})
        # komunikat -> ruch w 30 min
        for t, ti, cat, pa, gid in kom.get(isin, []):
            if t < 9 * 60 or t > 17 * 60 + 5: continue
            before = [p for p in s if p[0] <= t]; after = [p for p in s if t < p[0] <= t + PO_KOM_MIN]
            if not before or len(after) < 1: continue
            p0 = before[-1]; ex = max(after, key=lambda p: abs(p[1] / p0[1] - 1)); ruch = (ex[1] / p0[1] - 1) * 100
            ob = after[-1][2] - p0[2]; norm = (avg / 480 * PO_KOM_MIN) if avg else None; r = ob / norm if norm else None
            if abs(ruch) >= MIN_RUCH_KOM and r is not None and r >= MIN_RAZY_KOM and ob >= MIN_OBROT_OKNA_K:
                out['komunikat'].append({**base, 'wynik': round(abs(ruch) * math.log10(1 + ob), 2), 'geru_id': gid, 'godz_kom': fmt(t), 'tytul': ti, 'kategoria': cat, 'cena_kom': p0[1], 'ruch_proc': round(ruch, 1), 'godz_ruchu': fmt(ex[0]), 'cena_ruchu': ex[1], 'obrot_okna_k': round(ob), 'razy_norma': round(r, 1), 'po_min': round(ex[0] - t, 1)})
    for k in ('noz', 'rakieta', 'komunikat'): out[k].sort(key=lambda x: -x['wynik'])
    p = os.path.join(HERE, '..', 'dane', f'spolka_dnia_{day}.json'); json.dump(out, open(p, 'w'), ensure_ascii=False, indent=1)
    return out

if __name__ == '__main__':
    o = run(sys.argv[1] if len(sys.argv) > 1 else None)
    print(o['dzien'], 'tikow dla', o['spolek_z_tikami'], 'spolek, komunikatow', o['komunikatow_dzis'])
    for k, t in (('noz', 'NOZ'), ('rakieta', 'RAKIETA'), ('komunikat', 'PO KOMUNIKACIE')):
        print('==', t)
        for x in o[k][:5]: print(' ', x['tk'], x['rynek'], f"dnia {x['zm_dnia']:+}%", f"obrot {x['obrot_k']} tys", f"x{x['razy_obrot']}" if x['razy_obrot'] else '', {a: x[a] for a in ('ruch_proc', 'od', 'do', 'godz_kom', 'godz_ruchu', 'razy_norma', 'tytul') if a in x})

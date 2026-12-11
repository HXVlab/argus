"""Tworzy puste bazy Argusa (schemat bez danych): dane/gielda.db i dane/intraday.db.
Uruchom raz: python3 src/init_db.py. Potem uruchom kolektory (gpw_espi.py, notowania.py, intraday.py ...), zeby wypelnic tabele.
Dane pobierasz sam z wlasnych zrodel, przestrzegajac ich warunkow uzycia (GPW wymaga licencji na redystrybucje danych)."""
import os, sqlite3
HERE = os.path.dirname(os.path.abspath(__file__))
DANE = os.path.join(HERE, '..', 'dane')
SCHEMAT = {
    'gielda': [
        'CREATE TABLE IF NOT EXISTS ai_portfele(pid integer primary key, strategia text, spec text, rebalans_dni integer, ostatni_rebalans text, opis text)',
        'CREATE TABLE IF NOT EXISTS akcjonariat(isin text, grupa text, nazwa text, udzial real, liczba_akcji real, udzial_wza real, glosy real, data text, pobrano text)',
        'CREATE TABLE IF NOT EXISTS alerty(id integer primary key autoincrement, isin text, typ text, wartosc real, aktywny integer default 1, utworzono text, odpalono text)',
        'CREATE TABLE IF NOT EXISTS attachments(report_id integer, name text, url text, primary key(report_id, url))',
        'CREATE TABLE IF NOT EXISTS br_stan(isin text primary key, pobrano text)',
        'CREATE TABLE IF NOT EXISTS cash_moves(id integer primary key, portfolio_id integer, ts real, amount real, kind text, note text)',
        "CREATE TABLE IF NOT EXISTS companies(isin text primary key, name text, ticker text, short text, full_name text, sector text, segment text, listed_since text,\n      shares integer, market_cap_mln real, book_value_mln real, pb real, pe real, div_yield real, address text, voivodeship text, ceo text, www text, email text, updated_at real, rynek text default 'GPW')",
        'CREATE TABLE IF NOT EXISTS daily(date text, isin text, ticker text, open real, high real, low real, close real, change_pct real, bid real, ask real, volume integer, trades integer, turnover_k real, last_time text, primary key(date, isin))',
        'CREATE TABLE IF NOT EXISTS filtry(id integer primary key autoincrement, preset text, rynek text default "GPW", alert integer default 1, znane text, utworzono text, ostatnia_ocena text)',
        'CREATE TABLE IF NOT EXISTS finanse(isin text, okres text, pozycja text, wartosc real, pobrano text, primary key(isin, okres, pozycja))',
        'CREATE TABLE IF NOT EXISTS hist(isin text, typ text, okres text, pozycja text, wartosc real, pobrano text, primary key(isin, typ, okres, pozycja))',
        'CREATE TABLE IF NOT EXISTS hist2(isin text, strona text, typ text, okres text, klucz text, wartosc real, primary key(isin, strona, typ, okres, klucz))',
        'CREATE TABLE IF NOT EXISTS hist2_et(strona text, klucz text, etykieta text, primary key(strona, klucz))',
        'CREATE TABLE IF NOT EXISTS hist_slug(isin text primary key, slug text)',
        'CREATE TABLE IF NOT EXISTS index_quotes(name text, date text, open real, high real, low real, close real, change_pct real, turnover_k real, primary key(name, date))',
        'CREATE TABLE IF NOT EXISTS insider(geru_id integer primary key, isin text, date text, direction text, role text, issuer text)',
        'CREATE TABLE IF NOT EXISTS insider_pdf(sha text primary key, geru_id integer, powiazanie text, isin text, osoba text, rola text, charakter text, data_od text, data_do text, ilosc real, cena real, wartosc real, waluta text, zmiana integer, powod text, transakcje text, plik text, ts real)',
        'CREATE TABLE IF NOT EXISTS insider_tx(spolka text, osoba text, kier text, ilosc real, cena real, wartosc real, data text, pub text, isin text, pobrano text, primary key(spolka, osoba, kier, data, ilosc, cena))',
        'CREATE TABLE IF NOT EXISTS klasa(geru_id integer primary key, cat text, dir integer, metoda text, uwaga text)',
        'CREATE TABLE IF NOT EXISTS makro(seria text, date text, value real, primary key(seria, date))',
        'CREATE TABLE IF NOT EXISTS orders(id integer primary key, portfolio_id integer, created_at real, isin text, side text, type text, qty integer, limit_price real, trigger_price real, trail_pct real, hwm real, triggered integer default 0, valid text, grp integer, status text, note text, closed_at real, fill_price real, reason text)',
        'CREATE TABLE IF NOT EXISTS plany(id integer primary key, pid integer, isin text, created_at real, kwota real, poziom real, transza integer, valid_until text, status text, order_id integer, powod text, closed_at real, aktywacja text)',
        'CREATE TABLE IF NOT EXISTS portfolios(id integer primary key, name text, created_at real, fee_pct real, fee_min real, borrow_pct real default 6.0, margin_pct real default 50.0)',
        'CREATE TABLE IF NOT EXISTS powiadomienia(id integer primary key autoincrement, ts text, isin text, rodzaj text, tekst text, geru_id integer, przeczytane integer default 0)',
        'CREATE TABLE IF NOT EXISTS prognozy(isin text primary key, dane text, pobrano text)',
        'CREATE TABLE IF NOT EXISTS quotes(isin text, date text, open real, high real, low real, close real, change_pct real, turnover_k real, volume real, primary key(isin, date))',
        'CREATE TABLE IF NOT EXISTS quotes_raw(name text, date text, open real, high real, low real, close real, change_pct real, turnover_k real, primary key(name, date))',
        'CREATE TABLE IF NOT EXISTS radar_log(data text, profil text, isin text, wynik real, pozycja integer, skladowe text, o5 real, o10 real, o20 real, o60 real, primary key(data, profil, isin))',
        'CREATE TABLE IF NOT EXISTS rekom_sys(id integer primary key, pid integer, isin text, created_at real, akcja text, regula text, tresc text, qty integer, cena_wtedy real, status text, decided_at real, decyzja text, order_id integer, o5 real, o10 real, o20 real, kluczowa text)',
        'CREATE TABLE IF NOT EXISTS rekomendacje(isin text, rodzaj text, cena_docelowa real, kurs_wydania real, data text, autor text, plik text, pobrano text, primary key(isin, data, autor))',
        'CREATE TABLE IF NOT EXISTS reports(\n      geru_id integer primary key, published_at text, kind text, system text, number text,\n      issuer text, isin text, title text, price real, change_pct real,\n      body text, detail_at real, fetched_at real)',
        'CREATE TABLE IF NOT EXISTS snapshots(isin text, taken_at real, last real, change_abs real, change_pct real, bid real, ask real, low real, high real, volume integer, turnover real,\n      hi52 real, lo52 real, indices text, primary key(isin, taken_at))',
        'CREATE TABLE IF NOT EXISTS stan(k text primary key, v text)',
        'CREATE TABLE IF NOT EXISTS trades(id integer primary key, portfolio_id integer, ts real, isin text, side text, qty integer, price real, fee real, price_src text, note text)',
        'CREATE TABLE IF NOT EXISTS watch(isin text primary key, note text default "", added_at text, price_added real, tag text default "")',
        'CREATE TABLE IF NOT EXISTS wyciag(geru_id integer primary key, typ text, dane text)',
        'CREATE INDEX IF NOT EXISTS ix_quotes_date on quotes(date)',
        'CREATE INDEX IF NOT EXISTS ix_rep_isin on reports(isin)',
        'CREATE INDEX IF NOT EXISTS ix_rep_pub on reports(published_at)',
    ],
    'intraday': [
        'CREATE TABLE IF NOT EXISTS state(isin text primary key, last real, bid real, ask real, vol integer)',
        'CREATE TABLE IF NOT EXISTS ticks(ts integer, isin text, last real, bid real, ask real, vol integer, trades integer, turn_k real)',
        'CREATE INDEX IF NOT EXISTS ix_t on ticks(isin, ts)',
    ],
}

def main():
    os.makedirs(DANE, exist_ok=True)
    for nazwa, instrukcje in SCHEMAT.items():
        c = sqlite3.connect(os.path.join(DANE, nazwa + '.db'), timeout=30)
        for s in instrukcje: c.execute(s)
        c.commit(); c.close(); print('OK', nazwa + '.db', len(instrukcje), 'obiektow')

if __name__ == '__main__':
    main()

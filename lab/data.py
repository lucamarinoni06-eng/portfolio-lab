"""Accesso ai dati di mercato (Yahoo Finance): tentativi, errori, cache, ricerca delle quotazioni, classificazione ed esposizione geografica."""
import numpy as np
import pandas as pd
import streamlit as st
import time
import yfinance as yf
from lab.catalog import CATALOG_BY_TICKER, GEO_EN2IT, GEO_INDEX_PROFILES, GEO_TICKER_PROFILE, KNOWN_ASSET_TYPES, _profile_from_name
from lab.storage import load_prefs


@st.cache_data(ttl=86400, show_spinner=False)
def _ticker_currency_cached(ticker):
    t = yf.Ticker(ticker)
    c = None
    try:
        c = t.fast_info.get("currency")
    except Exception:
        c = None
    if not c:
        c = (t.info or {}).get("currency")
    if not c:
        raise ValueError("valuta non disponibile")  # l'assenza non va memorizzata in cache
    return c

def get_ticker_currency(ticker):
    try:
        return _ticker_currency_cached(ticker)
    except Exception:
        return None

def _pick_listing(cands, isin=""):
    """Sceglie la quotazione preferita tra quelle restituite da Yahoo: per gli ISIN americani il
    ticker USA senza suffisso, altrimenti la borsa più comune per un investitore in euro."""
    if isin.startswith("US"):
        plain = [c for c in cands if "." not in c["symbol"]]
        if plain:
            return plain[0]
    for suffix in (".MI", ".DE", ".AS", ".PA", ".L"):
        for c in cands:
            if c["symbol"].upper().endswith(suffix):
                return c
    return cands[0]

@st.cache_data(ttl=86400, show_spinner=False)
def _yahoo_search_cached(query):
    """Cerca su Yahoo Finance un ISIN o un nome. Gli errori NON vengono memorizzati in cache."""
    try:
        res = yf.Search(query, max_results=10, news_count=0).quotes
    except TypeError:  # versioni di yfinance senza il parametro news_count
        res = yf.Search(query, max_results=10).quotes
    out = []
    for q in res or []:
        sym = q.get("symbol")
        if sym and (q.get("quoteType") or "").upper() in ("EQUITY", "ETF", "MUTUALFUND", "INDEX", "CRYPTOCURRENCY", "FUTURE"):
            out.append({"symbol": sym, "name": q.get("shortname") or q.get("longname") or "", "exchange": q.get("exchange") or ""})
    return out

def resolve_to_yahoo_ticker(isin, name):
    """Converte un ISIN (preferito) o un nome di titolo nel ticker Yahoo Finance.
    Restituisce (ticker, nome_yahoo) oppure None."""
    for query in (isin, name):
        if not query:
            continue
        try:
            cands = _yahoo_search_cached(query)
        except Exception:
            continue
        if cands:
            c = _pick_listing(cands, isin or "")
            return c["symbol"], c["name"]
    return None

class TickerNotFound(LookupError):
    """Yahoo Finance ha risposto, ma il ticker non esiste o non ha quel dato."""

class YahooUnavailable(RuntimeError):
    """Yahoo Finance non ha risposto (limite di richieste, rete, autenticazione momentanea)."""

# ---------- Correzione automatica di ticker senza borsa o con la borsa sbagliata ----------
# Lo stesso strumento ha ticker diversi a seconda della borsa (VWCE.DE, VWCE.MI, VWCE.AS…) e molti file riportano il
# ticker senza suffisso o con quello di un'altra borsa. Se Yahoo non trova il simbolo, si cerca lo STESSO ticker di base
# (la parte prima del punto) su altre borse, dando la precedenza a quelle in euro.
LISTING_SUFFIXES = ["", ".MI", ".DE", ".AS", ".PA", ".L", ".SW", ".MC", ".F", ".VI", ".BR", ".LS", ".HE", ".ST", ".CO", ".OL", ".TO"]

LISTING_RANK = {".MI": 0, ".DE": 1, ".AS": 2, ".PA": 3, "": 4, ".F": 5, ".VI": 6, ".BR": 7, ".LS": 8, ".HE": 9, ".MC": 10,
                ".SW": 11, ".L": 12, ".ST": 13, ".CO": 14, ".OL": 15, ".TO": 16}

def _suffix_of(sym):
    return "." + sym.split(".", 1)[1] if "." in sym else ""

@st.cache_data(ttl=86400, show_spinner=False)
def _symbols_with_prices(symbols):
    """Tra i simboli indicati, quelli per cui Yahoo ha davvero prezzi recenti (una sola richiesta)."""
    data = yf.download(list(symbols), period="1mo", auto_adjust=True, progress=False)
    close = data["Close"] if "Close" in data else data
    if isinstance(close, pd.Series):
        close = close.to_frame(symbols[0])
    return tuple(c_ for c_ in close.columns if close[c_].notna().sum() >= 3)

@st.cache_data(ttl=86400, show_spinner=False)
def _find_listing_cached(raw):
    """(ticker Yahoo funzionante, nome) per un ticker che non risulta su Yahoo. Solleva TickerNotFound se non c'è."""
    raw = raw.strip().upper()
    base = raw.split(".")[0]
    # Prima di sostituire un ticker si ricontrolla (senza cache) che davvero Yahoo non abbia i suoi prezzi: un
    # errore momentaneo non deve trasformare un simbolo giusto in un altro.
    try:
        again = yf.download(raw, period="1mo", auto_adjust=True, progress=False)
        col_ = again["Close"] if "Close" in again else again
        if isinstance(col_, pd.DataFrame):
            col_ = col_.iloc[:, 0] if col_.shape[1] else pd.Series(dtype=float)
        if col_.notna().sum() >= 3:
            raise YahooUnavailable(f"{raw} ha prezzi: il problema era momentaneo")
    except YahooUnavailable:
        raise
    except Exception:
        pass
    names, from_search = {}, set()
    for q_ in dict.fromkeys([raw, base]):
        try:
            for c_ in _yahoo_search_cached(q_):
                sym_ = c_["symbol"].upper()
                if sym_.split(".")[0] == base:
                    from_search.add(sym_)
                    names[sym_] = c_["name"]
        except Exception:
            pass
    cands = list(dict.fromkeys(list(from_search) + [base + suf_ for suf_ in LISTING_SUFFIXES]))
    cands = [c_ for c_ in cands if c_ != raw][:30]
    if not cands:
        raise TickerNotFound(raw)
    ok = _symbols_with_prices(tuple(cands))
    if not ok:
        raise TickerNotFound(raw)
    best = sorted(ok, key=lambda c_: (c_ not in from_search, LISTING_RANK.get(_suffix_of(c_), 99)))[0]
    return best, names.get(best, "")

def find_listing(raw):
    """Come _find_listing_cached ma restituisce None se non trovato; ricorda gli insuccessi nella sessione."""
    fails = st.session_state.setdefault("_listing_fails", set())
    if raw in fails:
        return None
    try:
        return _find_listing_cached(raw)
    except TickerNotFound:
        fails.add(raw)
    except Exception:
        pass
    return None

def suggest_symbols(raw, n=3):
    """Simboli simili proposti dalla ricerca di Yahoo (solo come suggerimento, mai applicati da soli)."""
    try:
        return [c_["symbol"] for c_ in _yahoo_search_cached(raw)][:n]
    except Exception:
        return []

@st.cache_data(ttl=86400, show_spinner=False)
def _classify_ticker_live_cached(ticker):
    """Classifica un ticker non presente nel catalogo curato, interrogando Yahoo Finance.
    Usato come ripiego dallo Screener del Portafoglio quando il titolo non è tra quelli noti."""
    try:
        info = get_stock_info(ticker)
        quote_type = info.get('quoteType', 'N/D')
        if quote_type == 'EQUITY':
            sector = info.get('sector') or 'Non Specificato'
            country = info.get('country') or 'N/D'
            return {"Categoria": f"Azionario - {sector}", "Area Geografica": country, "Tipologia": "Azione"}
        elif quote_type in ('ETF', 'MUTUALFUND'):
            category = info.get('category') or 'ETF/Fondo'
            return {"Categoria": category, "Area Geografica": "N/D", "Tipologia": "ETF"}
        elif quote_type != 'N/D':
            return {"Categoria": quote_type, "Area Geografica": "N/D", "Tipologia": quote_type}
        else:
            return {"Categoria": "Non Classificato", "Area Geografica": "N/D", "Tipologia": "N/D"}
    except Exception:
        raise  # gli errori transitori (rete, rate-limit) non vanno memorizzati in cache

def classify_ticker_live(ticker):
    try:
        return dict(_classify_ticker_live_cached(ticker))
    except Exception:
        return {"Categoria": "Non Classificato", "Area Geografica": "N/D", "Tipologia": "N/D"}

def classify_portfolio_ticker(ticker):
    """Classificazione di un ticker, con l'eventuale categoria personalizzata dall'utente."""
    out = _classify_portfolio_ticker(ticker)
    custom = (load_prefs().get("categories") or {}).get(ticker)
    if custom:
        out.update({"Categoria": custom, "Fonte": "Personalizzata"})
    return out

def _classify_portfolio_ticker(ticker):
    """Classifica un ticker del portafoglio: usa prima il catalogo curato (etichette più
    consistenti), e solo se il titolo non è presente ricorre a Yahoo Finance in tempo reale."""
    if ticker in CATALOG_BY_TICKER:
        info = CATALOG_BY_TICKER[ticker]
        return {"Categoria": info["Categoria"], "Area Geografica": info["Area Geografica"], "Tipologia": info["Tipologia"], "Fonte": "Catalogo"}
    live = classify_ticker_live(ticker)
    live["Fonte"] = "Rilevato automaticamente"
    return live

@st.cache_data(ttl=300, show_spinner=False)
def _get_current_price_cached(ticker):
    fi = yf.Ticker(ticker).fast_info
    price = fi.get("lastPrice") if fi else None
    return float(price) if price else None

def get_current_price(ticker):
    try:
        return _get_current_price_cached(ticker)
    except Exception:
        return None

@st.cache_data(ttl=86400, show_spinner=False)
def _geo_cached(ticker, depth=0):
    """→ (esposizione {paese: %}, metodo, copertura %). Ordine: profilo noto del ticker, sede della società (azioni),
    profilo riconosciuto dal nome del fondo, prime posizioni del fondo (con ETF annidati risolti un livello sotto)."""
    if ticker in GEO_TICKER_PROFILE:
        name, prof = GEO_INDEX_PROFILES[GEO_TICKER_PROFILE[ticker]]
        return dict(prof), f"Composizione dell'indice ({name}, stima)", 100.0
    info = get_stock_info(ticker) or {}
    qt = info.get("quoteType")
    if qt == "EQUITY":
        c_ = GEO_EN2IT.get(info.get("country") or "", None)
        if c_:
            return {c_: 100.0}, "Sede della società", 100.0
        return {"Non classificato": 100.0}, "Paese non disponibile", 0.0
    if qt in ("ETF", "MUTUALFUND"):
        prof = _profile_from_name(info.get("longName"), info.get("shortName"), info.get("category"))
        if prof:
            name, comp = GEO_INDEX_PROFILES[prof]
            return dict(comp), f"Riconosciuto dal nome: {name} (stima)", 100.0
        if depth == 0:
            hold, h_status = get_top_holdings_pct(ticker, with_status=True)
            if h_status == "error":
                raise YahooUnavailable(f"posizioni di {ticker} non scaricate")   # da non memorizzare in cache
            exp, covered = {}, 0.0
            for sym, w_ in hold.items():
                try:
                    sub, _m, cov_ = _geo_cached(sym, depth + 1)
                except TickerNotFound:
                    continue
                if cov_ <= 0:
                    continue
                covered += w_
                for c_, p_ in sub.items():
                    exp[c_] = exp.get(c_, 0.0) + w_ * p_ / 100.0
            if covered > 0:
                # il resto del fondo si assume distribuito come le posizioni principali
                return {c_: v_ / covered * 100.0 for c_, v_ in exp.items()}, f"Prime {len(hold)} posizioni ({covered:.0f}% del fondo), resto stimato in proporzione", covered
    return {"Non classificato": 100.0}, "Nessun dato geografico", 0.0

def geo_exposure(ticker):
    try:
        exp, method, cov = _geo_cached(ticker)
        return dict(exp), method, cov
    except Exception:
        return {"Non classificato": 100.0}, "Dati non disponibili", 0.0

# --- SCARICAMENTO DATI ---
@st.cache_data(ttl=1800, show_spinner=False)
def load_data(tickers, years):
    end_date = pd.Timestamp.now()
    start_date = end_date - pd.DateOffset(years=years)
    data = yf.download(list(tickers), start=start_date, end=end_date, auto_adjust=True, progress=False)
    if 'Close' in data:
        prices = data['Close']
    elif 'Adj Close' in data:
        prices = data['Adj Close']
    else:
        prices = data
    return prices

@st.cache_data(ttl=1800, show_spinner=False)
def load_benchmark_data(ticker, years):
    end_date = pd.Timestamp.now()
    start_date = end_date - pd.DateOffset(years=years)
    data = yf.download(ticker, start=start_date, end=end_date, auto_adjust=True, progress=False)
    if 'Close' in data:
        s = data['Close']
    elif 'Adj Close' in data:
        s = data['Adj Close']
    else:
        s = data
    if isinstance(s, pd.DataFrame):
        s = s.iloc[:, 0]
    return s

# ---------- Accesso robusto a Yahoo Finance ----------
# Yahoo limita spesso le richieste (soprattutto da server cloud condivisi) e in quei casi yfinance a volte solleva
# un errore, a volte restituisce semplicemente un risultato VUOTO. Un vuoto non va mai memorizzato in cache come
# "nessun dato", altrimenti il problema resta bloccato per ore: le funzioni in cache sollevano un errore e i wrapper
# lo traducono in un esito esplicito ("non trovato" oppure "Yahoo non risponde").
def _is_transient(err):
    msg = f"{type(err).__name__} {err}".lower()
    return any(k in msg for k in ("ratelimit", "too many requests", "429", "401", "crumb", "unauthorized", "timeout",
                                  "timed out", "connection", "temporarily", "502", "503", "504", "curl", "ssl", "reset"))

def yahoo_retry(fn, attempts=3, base_delay=1.0):
    """Esegue fn() ritentando con attesa crescente sugli errori momentanei di Yahoo."""
    last = None
    for k_ in range(attempts):
        try:
            return fn()
        except TickerNotFound:
            raise
        except Exception as e_:
            last = e_
            if not _is_transient(e_) or k_ == attempts - 1:
                break
            time.sleep(base_delay * (2 ** k_))
    if last is not None and _is_transient(last):
        raise YahooUnavailable(str(last)) from last
    raise last if last is not None else YahooUnavailable("nessuna risposta")

@st.cache_data(ttl=21600, show_spinner=False)
def get_stock_info(ticker):
    """Dizionario info di Yahoo Finance (in cache). Se l'endpoint delle anagrafiche è limitato o incompleto,
    ricava almeno tipo, valuta e nome dai metadati dei prezzi (endpoint diverso e più tollerante).
    Solleva TickerNotFound / YahooUnavailable invece di restituire un dizionario vuoto."""
    tk = yf.Ticker(ticker)
    info, info_err = {}, None
    try:
        info = yahoo_retry(lambda: tk.info) or {}
    except Exception as e_:
        info_err = e_
    if info.get("quoteType"):
        return info
    try:
        meta = yahoo_retry(lambda: tk.get_history_metadata(), attempts=2) or {}
    except Exception as e_:
        meta = {}
        info_err = info_err or e_
    qt = meta.get("instrumentType")
    if qt:
        merged = dict(info)
        merged.update({"quoteType": qt, "currency": meta.get("currency") or info.get("currency"),
                       "longName": info.get("longName") or meta.get("longName"),
                       "shortName": info.get("shortName") or meta.get("shortName"),
                       "regularMarketPrice": info.get("regularMarketPrice") or meta.get("regularMarketPrice"),
                       "_partial": True})
        return merged
    if info_err is not None and _is_transient(info_err):
        raise YahooUnavailable(str(info_err))
    if isinstance(info_err, YahooUnavailable):
        raise info_err
    raise TickerNotFound(ticker)

def yahoo_reset_cache():
    """Svuota le cache dei dati anagrafici di Yahoo, per riprovare dopo un blocco momentaneo."""
    for f_ in (get_stock_info, _get_asset_type_cached, _get_top_holdings_cached,
               _classify_ticker_live_cached, _geo_cached):
        try:
            f_.clear()
        except Exception:
            pass

# Le funzioni seguenti sono divise in una versione "cached" che lascia propagare gli errori
# (st.cache_data non memorizza le eccezioni) e un wrapper che li converte in un valore neutro:
# così un errore di rete momentaneo non resta "bloccato" in cache.
@st.cache_data(ttl=86400, show_spinner=False)
def _get_asset_type_cached(ticker):
    return get_stock_info(ticker)["quoteType"]

def get_asset_type(ticker):
    """Tipo di strumento (EQUITY, ETF, MUTUALFUND...). 'N/D' = ticker non trovato; 'ERR' = Yahoo non ha risposto."""
    if ticker in KNOWN_ASSET_TYPES:
        return KNOWN_ASSET_TYPES[ticker]
    cat_ = CATALOG_BY_TICKER.get(ticker, {}).get("Tipologia")
    if cat_ in ("ETF", "Azione"):
        return "ETF" if cat_ == "ETF" else "EQUITY"
    try:
        return _get_asset_type_cached(ticker)
    except TickerNotFound:
        return 'N/D'
    except Exception:
        return 'ERR'

@st.cache_data(ttl=86400, show_spinner=False)
def _get_top_holdings_cached(ticker):
    t = yf.Ticker(ticker)
    fd = yahoo_retry(lambda: t.funds_data)
    holdings_df = yahoo_retry(lambda: getattr(fd, "top_holdings", None)) if fd is not None else None
    if holdings_df is None or holdings_df.empty:
        # un vuoto può essere un blocco momentaneo di Yahoo: non va memorizzato in cache
        raise TickerNotFound(f"nessuna posizione per {ticker}")
    d = holdings_df.reset_index()
    weight_col = next((c for c in d.columns if 'percent' in str(c).lower() or 'weight' in str(c).lower()), None)
    if weight_col is None:
        return {}
    name_col = next((c for c in d.columns if c != weight_col), d.columns[0])
    raw = {}
    for _, row in d.iterrows():
        key = str(row[name_col]).strip().upper()
        try:
            val = float(row[weight_col])
        except Exception:
            continue
        if key and key not in ('NAN', 'NONE', '') and np.isfinite(val):
            raw[key] = val
    # La scala (frazione 0-1 oppure percentuale) si decide sull'INTERA colonna, non valore per valore
    if raw and max(raw.values()) <= 1.0:
        raw = {k: v * 100.0 for k, v in raw.items()}
    return raw

def get_top_holdings_pct(ticker, with_status=False):
    """Restituisce un dizionario {titolo: peso%} con le prime posizioni note a Yahoo Finance.
    Copertura parziale e non garantita, specialmente per ETF UCITS europei.
    Con with_status=True restituisce (dizionario, esito) con esito 'ok' | 'nodata' | 'error'."""
    try:
        out, status = dict(_get_top_holdings_cached(ticker)), "ok"
    except TickerNotFound:
        out, status = {}, "nodata"
    except Exception:
        out, status = {}, "error"
    return (out, status) if with_status else out

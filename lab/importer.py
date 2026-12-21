"""Importazione: lettura robusta di file CSV/Excel (portafoglio, operazioni, storico) e registro delle operazioni."""
import datetime as _dt
import csv
import io
import json
import numpy as np
import pandas as pd
import re
import streamlit as st
import unicodedata
from lab.data import resolve_to_yahoo_ticker
from lab.storage import TRANSACTIONS_FILE


# ======================================================
# IMPORT AUTOMATICO DA BROKER — mappature colonne note
# ======================================================
ISIN_PATTERN = re.compile(r'^[A-Z]{2}[A-Z0-9]{9}\d$')

def parse_number(val):
    """Converte in float numeri scritti sia in formato italiano ("1.234,56", "5,2%", "€ 1.000")
    sia internazionale ("1,234.56", "1234.56"). Restituisce NaN se non interpretabile.
    Un valore con un solo separatore e nessun altro ("1,234" / "1.234") viene letto come
    decimale (1,234), coerentemente con il formato italiano usato dai broker."""
    if isinstance(val, pd.Series):
        val = val.iloc[0] if len(val) else np.nan
    if val is None:
        return np.nan
    if isinstance(val, (int, float, np.number)):
        return float(val)
    s_ = str(val).strip()
    if not s_ or s_.lower() in ("nan", "none", "-", "n/d"):
        return np.nan
    negative = s_.startswith("(") and s_.endswith(")")
    # "€ 1.000": con il simbolo di valuta il punto seguito da tre cifre è il separatore delle migliaia
    if "€" in s_ and re.fullmatch(r"\(?[€\s+\-]*\d{1,3}\.\d{3}[€\s]*\)?", s_):
        s_ = s_.replace(".", "")
    s_ = re.sub(r"[^\d,.\-+]", "", s_)
    if not s_ or s_ in ("-", "+", ".", ","):
        return np.nan
    if "," in s_ and "." in s_:
        if s_.rfind(",") > s_.rfind("."):
            s_ = s_.replace(".", "").replace(",", ".")
        else:
            s_ = s_.replace(",", "")
    elif "," in s_:
        if s_.count(",") > 1:
            s_ = s_.replace(",", "")
        else:
            s_ = s_.replace(",", ".")
    elif s_.count(".") > 1:
        s_ = s_.replace(".", "")
    try:
        out = float(s_)
    except ValueError:
        return np.nan
    return -abs(out) if negative else out

# ======================================================
# IMPORTAZIONE AUTOMATICA DEL PORTAFOGLIO DA FILE (CSV / Excel)
# ======================================================
# Il file viene analizzato senza chiedere nulla all'utente: si sceglie da soli il foglio, la riga
# di intestazione, le colonne (ticker, valore, quantità, prezzo, prezzo di carico, data, ...) e le
# righe valide (esclusi totali, liquidità, sottototali, note). Il riconoscimento usa SIA le
# intestazioni SIA il contenuto delle celle, così funziona anche con intestazioni insolite.

CASH_CODES = {"EUR", "USD", "GBP", "CHF", "JPY", "CAD", "AUD", "CASH"}

SKIP_ROW_PREFIXES = (
    "totale", "total", "subtotal", "sub-total", "sub total", "liquidit", "cash", "disponibil",
    "riepilogo", "patrimonio", "summary", "saldo", "conto", "note", "fonte", "source",
    "disclaimer", "generato", "aggiornat", "ultimo aggiorn",
)

TICKER_RE = re.compile(r"^[A-Z0-9^][A-Z0-9]{0,9}(?:[.\-=][A-Z0-9]{1,6})?$")

_DATE_RE = re.compile(r"^\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$")

_NUM_STR_RE = re.compile(r"^\(?[+\-]?\s*\d[\d.,' \u00a0]*\)?$|^\(?[+\-]?\s*[.,]\d+\)?$")

ROLE_LABELS = {
    "ticker": "Ticker", "value": "Valore di mercato", "quantity": "Quantità", "price": "Prezzo",
    "date": "Data apertura", "cost_price": "Prezzo di carico", "cost_total": "Costo totale / investito",
    "pnl_amount": "Utile/perdita (importo)", "pct_change": "Variazione %", "weight": "Peso %",
}

EXCHANGE_SUFFIX = {"MIL": ".MI", "BIT": ".MI", "MI": ".MI", "AMS": ".AS", "EAM": ".AS", "EPA": ".PA", "PAR": ".PA", "ETR": ".DE",
                   "FRA": ".F", "XETRA": ".DE", "LON": ".L", "LSE": ".L", "SWX": ".SW", "VTX": ".SW", "BME": ".MC", "TSE": ".TO",
                   "NASDAQ": "", "NYSE": "", "NYSEARCA": "", "NYSEMKT": "", "AMEX": "", "NMS": "", "NYQ": "", "ARCA": "", "BATS": ""}

_EXCH_PREFIX_RE = re.compile(r"^([A-Za-z]{2,8})\s*[:/]\s*([A-Za-z0-9^][A-Za-z0-9.\-=]{0,11})$")

def _strip_exchange_prefix(v):
    """'MIL:ENI' → 'ENI.MI', 'NASDAQ:AAPL' → 'AAPL'; qualsiasi altro valore resta invariato."""
    if not isinstance(v, str):
        return v
    m = _EXCH_PREFIX_RE.match(v.strip())
    if not m or m.group(1).upper() not in EXCHANGE_SUFFIX:
        return v
    tk = m.group(2).upper()
    return tk if "." in tk else tk + EXCHANGE_SUFFIX[m.group(1).upper()]

def _is_blank(v):
    if v is None:
        return True
    if isinstance(v, str):
        return not v.strip()
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False

def _norm_text(v):
    """Testo minuscolo, senza accenti, con spazi normalizzati (per confrontare le intestazioni)."""
    if _is_blank(v):
        return ""
    s = unicodedata.normalize("NFKD", str(v))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s.replace("_", " ")).strip().lower()

def _num(v):
    """float oppure NaN. A differenza di parse_number è rigoroso: 'SPY5', 'A2PKXG', '01/03/2024'
    o 'VWCE.DE' NON sono numeri (parse_number toglierebbe le lettere e li leggerebbe come tali)."""
    if isinstance(v, (bool, np.bool_, _dt.date, _dt.datetime, pd.Timestamp)):
        return np.nan
    if isinstance(v, (int, float, np.number)):
        return float(v)
    if _is_blank(v):
        return np.nan
    s = re.sub(r"(?i)\b(eur|usd|gbp|chf)\b|[€$£%]", "", str(v)).strip()
    if "€" in str(v) and re.fullmatch(r"\(?[+\-]?\s*\d{1,3}\.\d{3}\)?", s):
        s = s.replace(".", "")
    if not s or _DATE_RE.match(s) or not _NUM_STR_RE.match(s):
        return np.nan
    return parse_number(s)

def _to_date(v, allow_serial=False):
    if _is_blank(v):
        return None
    if isinstance(v, pd.Timestamp):
        return v.date()
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, _dt.date):
        return v
    if isinstance(v, (bool, np.bool_)):
        return None
    if isinstance(v, (int, float, np.number)):
        if allow_serial and 20000 < float(v) < 80000:  # numero seriale di Excel
            return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(v))).date()
        return None
    s = str(v).strip()
    if not _DATE_RE.match(s):
        return None
    iso = bool(re.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", s))   # 2024-06-10 è anno-mese-giorno, non giorno-mese
    d = pd.to_datetime(s, errors="coerce", dayfirst=not iso)
    return d.date() if pd.notna(d) else None

def _col_letter(i):
    s, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s

def _looks_ticker(s, strict=True):
    if not s or " " in s or len(s) > 14:
        return False
    if strict and s != s.upper():
        return False
    u = s.upper()
    if ISIN_PATTERN.match(u) or not TICKER_RE.match(u):
        return False
    return any(ch.isalpha() for ch in u)

def _header_roles(h):
    """h = intestazione normalizzata. Restituisce {ruolo: forza} in base alle parole presenti."""
    r = {}
    if not h:
        return r

    def has(*ks):
        return any(k in h for k in ks)

    pct = "%" in h or "perc" in h
    costish = has("carico", "acquisto", "purchase", "cost", "investit", "book", "avg", "average", "medio", "pmc", "basis")
    perf = has("var", "perf", "rendim", "p/l", "p&l", "return", "gain", "utile", "plus", "minus", "profit",
               "delta", "change", "risultato", "pnl", "perdita", "unrealized") and not has("exchange")
    daily = has("giorn", "daily", "oggi", "today")
    weightish = has("peso", "weight", "alloc", "incidenz", "composiz", "ptf", "% port", "portafoglio %") \
        or bool(re.search(r"\bquota\b", h))

    if "isin" in h:
        r["isin"] = 3
    if has("ticker", "simbolo", "symbol", "sigla", "epic", "codice titolo"):
        r["ticker"] = 3
    if has("titolo", "strumento", "descrizion", "nome", "name", "description", "security", "prodotto",
           "denominazion", "instrument") and not has("class", "tipo", "type", "categoria"):
        r["name"] = 2
    elif h in ("asset", "assets"):
        r["name"] = 1
    if has("quantit", "qta", "q.ta", "qty", "shares", "azioni", "pezzi", "units", "n. titoli", "numero titoli"):
        r["quantity"] = 3
    if re.search(r"\b(data|date)\b", h) and not has("scadenza", "maturity", "expir", "nascita", "aggiorn", "update"):
        r["date"] = 2
    if has("valuta", "currency", "divisa", "ccy"):
        r["currency"] = 3
    if h in ("borsa", "mercato", "exchange", "market", "listing", "piazza"):
        r["exchange"] = 3

    if pct and perf and not weightish:
        if not daily:
            r["pct_change"] = 3
    elif weightish and not perf:
        r["weight"] = 3
    elif h in ("%", "perc", "perc."):
        r["pct_unknown"] = 2
    elif pct and not perf:
        r["pct_unknown"] = 1

    if perf and not pct and not weightish and not costish and not daily:
        r["pnl_amount"] = 2

    if costish and not perf:
        unit_words = has("prezzo", "price", "pmc", "medio", "avg", "average", "unit")
        total_words = has("valore", "controvalore", "investit", "totale", "total", "importo", "capital", "basis", "book", "costo", "cost")
        if has("pmc") or (unit_words and not has("totale", "total", "valore", "controvalore", "investit", "importo")):
            r["cost_price"] = 3
        elif total_words:
            r["cost_total"] = 2

    if has("prezzo", "price", "ultimo", "last", "close", "quotazione", "corso") and not costish and not pct and not perf:
        r["price"] = 2

    if not costish and not pct and not perf and not has("prezzo", "price", "unitari", "quantit", "qty", "peso", "weight"):
        s = 0
        if has("controvalore", "valore di mercato", "val. mercato", "val mercato", "market value", "mkt value", "valore mercato", "ctv", "valorizzazione"):
            s = 3
        elif has("valore", "value"):
            s = 2
        elif has("importo", "amount", "capitale", "totale", "total", "saldo", "equity", "esposizione", "exposure"):
            s = 1
        if s:
            r["value"] = s + (0.5 if has("eur", "€") else 0)
    return r

def _column_features(vals):
    nz = [v for v in vals if not _is_blank(v)]
    n = len(nz)
    f = {"n": n, "num": 0.0, "date": 0.0, "text": 0.0, "uniq": 0.0, "isin": 0.0, "ticker_strict": 0.0,
         "ticker_loose": 0.0, "ticker_strong": 0.0, "neg": False, "nums": []}
    if n == 0:
        return f
    nums = [_num(v) for v in nz]
    valid = [x for x in nums if not np.isnan(x)]
    f["num"] = len(valid) / n
    f["nums"] = valid
    f["neg"] = any(x < 0 for x in valid)
    f["date"] = sum(1 for v in nz if _to_date(v) is not None) / n
    f["text"] = sum(1 for v, x in zip(nz, nums) if np.isnan(x) and _to_date(v) is None) / n
    # Le righe di totale/liquidità non devono abbassare le percentuali "somiglia a un ticker"
    strs = [str(v).strip() for v in nz]
    strs = [x for x in strs if not (x.upper() in CASH_CODES or _norm_text(x).startswith(SKIP_ROW_PREFIXES))] or strs
    m = len(strs)
    f["uniq"] = len(set(x.upper() for x in strs)) / m
    f["isin"] = sum(1 for x in strs if ISIN_PATTERN.match(x.upper())) / m
    strict = [x for x in strs if _looks_ticker(x, True)]
    f["ticker_strict"] = len(strict) / m
    f["ticker_loose"] = sum(1 for x in strs if _looks_ticker(x, False)) / m
    f["ticker_strong"] = sum(1 for x in strict if len(x) <= 4 or any(ch.isdigit() for ch in x) or any(ch in ".-=^" for ch in x)) / m
    return f

def _detect_header(raw, max_scan=40):
    """Individua la riga di intestazione: tante celle di testo con parole riconoscibili e, sotto,
    righe con numeri. Restituisce l'indice di riga oppure None (file senza intestazione)."""
    idxs = list(raw.index[:max_scan])
    best_i, best_score = None, 0.0
    fallback_i = None
    for pos, i in enumerate(idxs):
        cells = [v for v in raw.loc[i].tolist() if not _is_blank(v)]
        if len(cells) < 2:
            continue
        texts = [v for v in cells if np.isnan(_num(v)) and _to_date(v) is None]
        text_ratio = len(texts) / len(cells)
        if text_ratio < 0.6:
            continue
        roles = set()
        for v in texts:
            roles |= set(_header_roles(_norm_text(v)).keys())
        below = idxs[pos + 1: pos + 6]
        numeric_below = 0.0
        if below:
            numeric_below = sum(1 for j in below if any(not np.isnan(_num(v)) for v in raw.loc[j].tolist())) / len(below)
        if fallback_i is None and text_ratio >= 0.8 and numeric_below >= 0.5:
            fallback_i = i
        score = len(roles) * 3 + text_ratio * 2 + numeric_below * 2 + min(len(cells), 8) * 0.2
        if roles and score > best_score:
            best_i, best_score = i, score
    return best_i if best_i is not None else fallback_i

def _median(xs):
    xs = [x for x in xs if np.isfinite(x)]
    return float(np.median(xs)) if xs else np.nan

def _parse_sheet(raw, sheet_name="", header_row=None, col_overrides=None, capital=10000.0, resolver=None):
    """Analizza un foglio. header_row (1 = prima riga) e col_overrides ({'ticker': i, 'value': i},
    indici di colonna) sono correzioni manuali facoltative: se assenti tutto è automatico."""
    out = {"ok": False, "sheet": sheet_name, "rows": [], "roles": {}, "skipped": [], "warnings": [],
           "resolved": [], "unresolved": [], "columns": [], "header_row": None, "weights_only": False,
           "computed_value": False, "ticker_kind": None, "score": 0.0}
    col_overrides = col_overrides or {}
    if raw is None or raw.empty:
        out["warnings"].append("Il foglio è vuoto.")
        return out
    raw = raw.map(_strip_exchange_prefix) if hasattr(raw, "map") else raw.applymap(_strip_exchange_prefix)
    cols = list(raw.columns)

    if header_row is not None and (header_row - 1) in raw.index:
        hdr_idx = header_row - 1
    elif header_row is not None:
        hdr_idx = None
    else:
        hdr_idx = _detect_header(raw)

    if hdr_idx is not None:
        header_cells = raw.loc[hdr_idx]
        data = raw.loc[raw.index > hdr_idx]
        out["header_row"] = hdr_idx + 1
    else:
        header_cells, data = None, raw
    data = data[data.apply(lambda r: any(not _is_blank(v) for v in r), axis=1)] if len(data) else data
    if data.empty:
        out["warnings"].append("Nessuna riga di dati sotto l'intestazione.")
        return out

    labels, norm = {}, {}
    for c in cols:
        h = header_cells[c] if header_cells is not None else None
        labels[c] = str(h).strip().replace("\n", " ") if not _is_blank(h) else f"Colonna {_col_letter(c)}"
        norm[c] = _norm_text(h)
    out["columns"] = [(c, labels[c], _col_letter(c)) for c in cols]

    feats = {c: _column_features(data[c].tolist()) for c in cols}
    roles = {c: _header_roles(norm[c]) for c in cols}

    # Colonne con "%" generico: peso se somma ~100 (o ~1) e nessun negativo, altrimenti variazione
    for c in cols:
        if "pct_unknown" in roles[c] and feats[c]["num"] >= 0.6:
            s = sum(feats[c]["nums"])
            if not feats[c]["neg"] and (95 <= s <= 105 or 0.95 <= s <= 1.05):
                roles[c]["weight"] = 2
            else:
                roles[c]["pct_change"] = 2

    used = set()

    def pick(role, ok=lambda f: True):
        cands = [(roles[c][role], -c, c) for c in cols
                 if role in roles[c] and c not in used and feats[c]["n"] > 0 and ok(feats[c])]
        return max(cands)[2] if cands else None

    how = {}

    # ---------- TICKER ----------
    t_col, t_kind = None, None
    if "ticker" in col_overrides and col_overrides["ticker"] in cols:
        t_col = col_overrides["ticker"]
        f = feats[t_col]
        t_kind = "ticker" if f["ticker_loose"] >= 0.6 else ("isin" if f["isin"] >= 0.6 else "name")
        how["ticker"] = "scelta manuale"
    else:
        c = pick("ticker", lambda f: f["num"] < 0.5)
        if c is not None:
            f = feats[c]
            t_col = c
            t_kind = "ticker" if f["ticker_loose"] >= 0.6 else ("isin" if f["isin"] >= 0.6 else "name")
            how["ticker"] = "intestazione + contenuto"
        if t_col is None:
            blocked = ("currency", "exchange", "isin", "quantity", "date", "price", "value", "cost_price",
                       "cost_total", "pnl_amount", "pct_change", "weight", "pct_unknown")
            cands = []
            for c in cols:
                f, r = feats[c], roles[c]
                if f["n"] == 0 or any(k in r for k in blocked):
                    continue
                if f["ticker_strict"] >= 0.7 and f["uniq"] >= 0.8:
                    if "name" in r and f["ticker_strong"] < 0.5:
                        continue
                    cands.append((f["ticker_strong"], -c, c))
            if cands:
                t_col, t_kind = max(cands)[2], "ticker"
                how["ticker"] = "contenuto (codici tipo ticker)"
        if t_col is None:
            c = pick("isin", lambda f: f["isin"] >= 0.6)
            if c is None:
                c = next((c for c in cols if feats[c]["isin"] >= 0.6), None)
            if c is not None:
                t_col, t_kind = c, "isin"
                how["ticker"] = "codici ISIN"
        if t_col is None:
            c = pick("name", lambda f: f["text"] >= 0.6)
            if c is None:
                c = next((c for c in cols if feats[c]["n"] > 1 and feats[c]["text"] >= 0.8 and feats[c]["uniq"] >= 0.8), None)
            if c is not None:
                t_col, t_kind = c, "name"
                how["ticker"] = "nomi dei titoli"
    if t_col is None:
        out["warnings"].append("Non ho trovato una colonna con ticker, ISIN o nomi di titoli.")
        return out
    used.add(t_col)
    out["ticker_kind"] = t_kind

    isin_col = name_col = None
    if t_kind in ("isin", "name"):
        isin_col = t_col if t_kind == "isin" else next((c for c in cols if c not in used and feats[c]["isin"] >= 0.6), None)
        name_col = t_col if t_kind == "name" else pick("name", lambda f: f["text"] >= 0.6)

    # ---------- VALORE ----------
    mode, v_col, qty_col, price_col, w_col = None, None, None, None, None
    if "value" in col_overrides and col_overrides["value"] in cols:
        v_col, mode = col_overrides["value"], "col"
        how["value"] = "scelta manuale"
    else:
        v_col = pick("value", lambda f: f["num"] >= 0.6)
        if v_col is not None:
            mode = "col"
            how["value"] = "intestazione + contenuto"
    if v_col is not None:
        used.add(v_col)

    qty_col = pick("quantity", lambda f: f["num"] >= 0.6)
    if qty_col is not None:
        used.add(qty_col)
    price_col = pick("price", lambda f: f["num"] >= 0.6)
    if price_col is not None:
        used.add(price_col)

    if mode is None and qty_col is not None and price_col is not None:
        mode = "qxp"
        how["value"] = "quantità × prezzo"
        out["computed_value"] = True
    if mode is None:
        w_col = pick("weight", lambda f: f["num"] >= 0.6)
        if w_col is not None:
            used.add(w_col)
            mode = "weight"
            how["value"] = "pesi percentuali"
            out["weights_only"] = True
    if mode is None:
        cands = []
        for c in cols:
            f = feats[c]
            if c in used or f["n"] == 0 or f["num"] < 0.8 or roles[c]:
                continue
            cands.append((_median(f["nums"]), -c, c))
        if cands:
            v_col = max(cands)[2]
            used.add(v_col)
            mode = "col"
            how["value"] = "stima: colonna numerica più grande"
            out["warnings"].append(f"Nessuna colonna di valore riconosciuta dall'intestazione: ho usato «{labels[v_col]}» (controlla).")
    if mode is None:
        out["warnings"].append("Non ho trovato una colonna di valore, di prezzo o di peso.")
        return out

    # ---------- COLONNE OPZIONALI ----------
    date_col = pick("date", lambda f: f["date"] >= 0.5 or f["num"] >= 0.5)
    if date_col is not None and feats[date_col]["date"] < 0.5:
        # un numero senza formato data è un seriale Excel solo se compreso in un intervallo plausibile
        if not all(20000 < x < 80000 for x in feats[date_col]["nums"]):
            date_col = None
    if date_col is not None:
        used.add(date_col)
    cp_col = pick("cost_price", lambda f: f["num"] >= 0.5)
    if cp_col is not None:
        used.add(cp_col)
    ct_col = pick("cost_total", lambda f: f["num"] >= 0.5)
    if ct_col is not None:
        used.add(ct_col)
    pnl_col = pick("pnl_amount", lambda f: f["num"] >= 0.5)
    if pnl_col is not None:
        used.add(pnl_col)
    pct_col = pick("pct_change", lambda f: f["num"] >= 0.5)
    if pct_col is not None:
        used.add(pct_col)

    # Controllo sul contenuto: una colonna "costo" può essere unitaria o totale a prescindere
    # dall'intestazione (es. "Cost Basis" di IBKR è totale). Si sceglie l'interpretazione coerente.
    if mode == "col" and qty_col is not None:
        def ratios(col, per_unit):
            xs = []
            for _, rr in data.iterrows():
                cv, vv, qq = _num(rr[col]), _num(rr[v_col]), _num(rr[qty_col])
                if np.isfinite(cv) and np.isfinite(vv) and np.isfinite(qq) and vv > 0 and cv > 0:
                    xs.append(cv * qq / vv if per_unit else cv / vv)
            return _median(xs)
        plausible = lambda x: np.isfinite(x) and 0.2 <= x <= 5
        if cp_col is not None and ct_col is None and not plausible(ratios(cp_col, True)) and plausible(ratios(cp_col, False)):
            cp_col, ct_col = None, cp_col
        elif ct_col is not None and cp_col is None and not plausible(ratios(ct_col, False)) and plausible(ratios(ct_col, True)):
            ct_col, cp_col = None, ct_col

    for role, col in (("ticker", t_col), ("value", v_col if mode == "col" else (w_col if mode == "weight" else None)),
                      ("quantity", qty_col), ("price", price_col), ("date", date_col), ("cost_price", cp_col),
                      ("cost_total", ct_col), ("pnl_amount", pnl_col), ("pct_change", pct_col)):
        if col is None:
            continue
        key = "weight" if (role == "value" and mode == "weight") else role
        out["roles"][key] = {"col": col, "label": labels[col], "letter": _col_letter(col),
                             "how": how.get(role, "intestazione + contenuto")}
    if mode == "qxp":
        out["roles"]["value"] = {"col": None, "label": f"{labels[qty_col]} × {labels[price_col]}", "letter": f"{_col_letter(qty_col)}×{_col_letter(price_col)}", "how": how["value"]}

    # ---------- RIGHE ----------
    cand_rows = []
    ticker_col_loose = feats[t_col]["ticker_loose"] >= 0.6
    for i, r in data.iterrows():
        t_raw = r[t_col]
        if _is_blank(t_raw):
            continue
        t_txt = str(t_raw).strip()
        if t_txt.upper() in CASH_CODES or _norm_text(t_txt).startswith(SKIP_ROW_PREFIXES):
            out["skipped"].append((i + 1, t_txt, "totale / liquidità"))
            skip_val = _num(r[v_col]) if (mode == "col" and v_col is not None) else np.nan
            if np.isfinite(skip_val) and skip_val > 0:
                kind_ = _norm_text(t_txt)
                if kind_.startswith(("totale", "total", "patrimonio", "summary", "riepilogo")) and "declared_total" not in out:
                    out["declared_total"] = float(skip_val)
                elif kind_.startswith(("liquidit", "cash", "disponibil", "saldo", "conto")) or t_txt.upper() in CASH_CODES:
                    out["cash"] = out.get("cash", 0.0) + float(skip_val)
            continue
        if mode == "col":
            val = _num(r[v_col])
        elif mode == "qxp":
            val = _num(r[qty_col]) * _num(r[price_col])
        else:
            val = _num(r[w_col])
        if not np.isfinite(val) or val <= 0:
            continue
        if t_kind == "ticker" and ticker_col_loose and not _looks_ticker(t_txt, False):
            out["skipped"].append((i + 1, t_txt, "non sembra un ticker (riga di sezione?)"))
            continue
        qty = _num(r[qty_col]) if qty_col is not None else np.nan
        cost_unit = _num(r[cp_col]) if cp_col is not None else np.nan
        cost_total = _num(r[ct_col]) if ct_col is not None else np.nan
        pnl = _num(r[pnl_col]) if pnl_col is not None else np.nan
        pct = _num(r[pct_col]) if pct_col is not None else np.nan
        invested = None
        if np.isfinite(cost_total) and cost_total > 0:
            invested = cost_total
        elif np.isfinite(pnl):
            invested = val - pnl
        elif np.isfinite(cost_unit) and cost_unit > 0 and np.isfinite(qty) and qty > 0:
            invested = cost_unit * qty            # esatto: la variazione % è quasi sempre arrotondata
        elif np.isfinite(pct) and pct > -100:
            invested = val / (1 + pct / 100)
        if invested is not None and not invested > 0:
            invested = None
        if not (np.isfinite(cost_unit) and cost_unit > 0):
            cost_unit = cost_total / qty if (np.isfinite(cost_total) and cost_total > 0 and np.isfinite(qty) and qty > 0) else None
        cand_rows.append({
            "_row": i + 1, "_n_filled": sum(1 for v in r.tolist() if not _is_blank(v)),
            "_isin": str(r[isin_col]).strip().upper() if isin_col is not None and not _is_blank(r[isin_col]) else "",
            "_name": str(r[name_col]).strip() if name_col is not None and not _is_blank(r[name_col]) else "",
            "Ticker": t_txt.upper(), "Valore_Mercato": round(float(val), 2),
            "Data_Apertura": _to_date(r[date_col], allow_serial=True) if date_col is not None else None,
            "Prezzo_Carico": round(float(cost_unit), 4) if cost_unit is not None and np.isfinite(cost_unit) else None,
            "Valore_Investito": round(float(invested), 2) if invested is not None else None,
        })

    # Righe di sezione/sottototale: molte meno celle compilate della riga tipica
    if len(cand_rows) >= 4:
        med = float(np.median([x["_n_filled"] for x in cand_rows]))
        keep = []
        for x in cand_rows:
            if med >= 4 and x["_n_filled"] < 0.5 * med and t_kind != "ticker":
                out["skipped"].append((x["_row"], x["Ticker"], "riga di sezione / sottototale"))
            else:
                keep.append(x)
        cand_rows = keep

    if mode == "weight" and cand_rows:
        tot = sum(x["Valore_Mercato"] for x in cand_rows)
        for x in cand_rows:
            x["Valore_Mercato"] = round(x["Valore_Mercato"] / tot * float(capital), 2)
        out["warnings"].append(
            f"Nel file ci sono solo pesi percentuali: li ho convertiti in importi su un capitale di {capital:,.0f} € (modificabile)."
        )

    # ---------- ISIN / NOMI -> TICKER YAHOO ----------
    if t_kind in ("isin", "name") and resolver is not None:
        for x in cand_rows:
            isin_q = x["_isin"] if x["_isin"] else (x["Ticker"] if t_kind == "isin" else "")
            name_q = x["_name"] if x["_name"] else (x["Ticker"] if t_kind == "name" else "")
            hit = None
            try:
                hit = resolver(isin_q, name_q)
            except Exception:
                hit = None
            if hit:
                out["resolved"].append((isin_q or name_q, hit[0], hit[1]))
                x["Ticker"] = hit[0].upper()
            else:
                out["unresolved"].append(isin_q or name_q)

    rows = [{k: v for k, v in x.items() if not k.startswith("_")} for x in cand_rows]
    out["rows"] = rows
    out["ok"] = len(rows) > 0
    out["score"] = len(rows) + (3 if "intestazione" in how.get("ticker", "") else 0) + (3 if "intestazione" in how.get("value", "") else 0)
    if not rows:
        out["warnings"].append("Ho individuato le colonne ma nessuna riga ha un valore positivo.")
    return out

def _rows_to_df(rows):
    rows = [list(r) for r in rows]
    width = max((len(r) for r in rows), default=0)
    if width == 0:
        return pd.DataFrame()
    rows = [r + [None] * (width - len(r)) for r in rows]
    df = pd.DataFrame(rows, dtype=object)
    nonblank_cols = [c for c in df.columns if any(not _is_blank(v) for v in df[c])]
    return df.loc[:, : max(nonblank_cols)] if nonblank_cols else pd.DataFrame()

def _read_csv_rows(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    lines = [ln for ln in text.splitlines() if ln.strip()]
    best_d, best_score = ";", -1.0
    for d in (";", "\t", "|", ","):
        parsed = list(csv.reader(lines[:60], delimiter=d))
        lens = [len(r) for r in parsed if len(r) >= 2]
        if not lens:
            continue
        mode_len = max(set(lens), key=lens.count)
        score = (lens.count(mode_len) / max(1, len(parsed))) * mode_len
        if score > best_score:
            best_d, best_score = d, score
    return list(csv.reader(io.StringIO(text), delimiter=best_d))

def read_workbook_raw(data, filename):
    """Restituisce {nome_foglio: DataFrame grezzo} senza assumere nulla sulla posizione della
    tabella. Per .xlsx le celle formattate come percentuale (es. 5,2%) vengono riportate in
    unità percentuali (5.2) invece che come frazione (0.052)."""
    name = filename.lower()
    if name.endswith((".csv", ".txt")):
        df = _rows_to_df(_read_csv_rows(data))
        return {"CSV": df} if not df.empty else {}
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), data_only=True)
        out = {}
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            rows = []
            for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row or 0, 5000), max_col=min(ws.max_column or 0, 60)):
                row = []
                for cell in r:
                    v = cell.value
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and "%" in (cell.number_format or ""):
                        v = v * 100
                    if isinstance(v, str) and v.startswith("#"):
                        v = None
                    row.append(v)
                rows.append(row)
            df = _rows_to_df(rows)
            if not df.empty:
                out[ws.title] = df
        return out
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, engine="xlrd")
    return {k: _rows_to_df(v.astype(object).where(v.notna(), None).values.tolist()) for k, v in sheets.items() if not v.empty}

def auto_parse_workbook(sheets, sheet_override=None, header_override=None, col_overrides=None,
                        capital=10000.0, resolver=None):
    """Sceglie da solo il foglio che contiene il portafoglio (quello con più posizioni valide e
    colonne riconosciute dall'intestazione) e lo analizza."""
    names = list(sheets)
    candidates = [sheet_override] if sheet_override in sheets else names
    manual = len(candidates) == 1
    best_name, best_res = None, None
    summary = {}
    for n in candidates:
        res = _parse_sheet(sheets[n], n, header_row=header_override if manual else None,
                           col_overrides=col_overrides if manual else None, capital=capital, resolver=None)
        summary[n] = len(res["rows"])
        if best_res is None or res["score"] > best_res["score"]:
            best_name, best_res = n, res
    if best_res is None:
        return {"ok": False, "rows": [], "warnings": ["Il file non contiene dati leggibili."], "sheet": None,
                "sheet_names": names, "other_sheets": [], "roles": {}, "skipped": [], "resolved": [],
                "unresolved": [], "columns": [], "header_row": None, "weights_only": False,
                "computed_value": False, "ticker_kind": None, "score": 0.0}
    final = best_res
    has_manual = bool(header_override or col_overrides)
    if (resolver is not None and best_res["ticker_kind"] in ("isin", "name")) or (has_manual and not manual):
        final = _parse_sheet(sheets[best_name], best_name, header_row=header_override, col_overrides=col_overrides,
                             capital=capital, resolver=resolver)
    final["sheet_names"] = names
    final["other_sheets"] = [(n, k) for n, k in summary.items() if n != best_name and k > 0]
    return final

def parse_history_file(data, filename):
    """Importa uno storico da CSV/Excel con colonne Data, Valore e (facoltativa) Versamento."""
    sheets = read_workbook_raw(data, filename)
    if not sheets:
        raise ValueError("Il file non contiene dati leggibili.")
    raw = next(iter(sheets.values()))
    hdr = None
    for i_ in raw.index[:30]:
        cells = [_norm_text(v_) for v_ in raw.loc[i_].tolist()]
        if any(c_ in ("data", "date") or c_.startswith(("data ", "date ")) for c_ in cells) and any(
                k_ in c_ for c_ in cells for k_ in ("valor", "value", "total", "patrimonio", "controvalore")):
            hdr = i_
            break
    if hdr is None:
        raise ValueError("Servono le colonne «Data» e «Valore» (e, se vuoi, «Versamento»).")
    names = {c_: _norm_text(raw.loc[hdr, c_]) for c_ in raw.columns}
    c_date = next(c_ for c_, n_ in names.items() if n_ in ("data", "date") or n_.startswith(("data ", "date ")))
    c_val = next(c_ for c_, n_ in names.items() if any(k_ in n_ for k_ in ("valor", "value", "total", "patrimonio", "controvalore")) and c_ != c_date)
    c_flow = next((c_ for c_, n_ in names.items() if any(k_ in n_ for k_ in ("versament", "flusso", "flow", "contribut", "prelievo", "deposit")) and c_ not in (c_date, c_val)), None)
    snaps, bad = [], 0
    for i_ in raw.index[raw.index > hdr]:
        d_, v_ = _to_date(raw.at[i_, c_date], allow_serial=True), _num(raw.at[i_, c_val])
        if d_ is None or not np.isfinite(v_) or v_ <= 0:
            bad += 1 if any(not _is_blank(x_) for x_ in raw.loc[i_].tolist()) else 0
            continue
        f_ = _num(raw.at[i_, c_flow]) if c_flow is not None else 0.0
        snaps = [x_ for x_ in snaps if x_["date"] != d_.isoformat()] + [
            {"date": d_.isoformat(), "total": round(float(v_), 2), "flow": round(float(f_) if np.isfinite(f_) else 0.0, 2), "positions": {}}]
    return sorted(snaps, key=lambda x_: x_["date"]), bad

# ---------- Registro delle operazioni ----------
TX_COLUMNS = ["Data", "Ticker", "Tipo", "Quantità", "Prezzo (€)", "Commissioni (€)"]

BUY_WORDS = ("acquist", "compra", "buy", "bought", "purchase", "acq", "deposit")

SELL_WORDS = ("vend", "sell", "sold", "cessione", "prelievo")

def tx_type_from_text(v, qty=None):
    t = _norm_text(v)
    if t.startswith(BUY_WORDS) or t in ("b", "c", "a"):
        return "Acquisto"
    if t.startswith(SELL_WORDS) or t in ("s", "v"):
        return "Vendita"
    if qty is not None and np.isfinite(qty) and qty < 0:
        return "Vendita"
    return "Acquisto"

def normalize_tx(df):
    """DataFrame pulito del registro: colonne e tipi fissi, ticker maiuscoli, righe incomplete scartate. → (df, scartate)"""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=TX_COLUMNS), 0
    d = df.reindex(columns=TX_COLUMNS).copy()
    d["Data"] = [_to_date(v_, allow_serial=True) if not isinstance(v_, str) else _to_date(v_) for v_ in d["Data"]]
    d["Ticker"] = d["Ticker"].astype(str).str.strip().str.upper().replace({"NAN": "", "NONE": ""})
    d["Quantità"] = pd.to_numeric(d["Quantità"], errors="coerce")
    d["Prezzo (€)"] = pd.to_numeric(d["Prezzo (€)"], errors="coerce")
    d["Commissioni (€)"] = pd.to_numeric(d["Commissioni (€)"], errors="coerce").fillna(0.0).abs()
    d["Tipo"] = [tx_type_from_text(t_, q_) for t_, q_ in zip(d["Tipo"], d["Quantità"])]
    d["Quantità"] = d["Quantità"].abs()
    ok = d["Data"].notna() & (d["Ticker"] != "") & (d["Quantità"] > 0) & (d["Prezzo (€)"] >= 0)
    dropped = int((~ok & d.notna().any(axis=1)).sum())
    d = d[ok].copy()
    d["_o"] = (d["Tipo"] == "Vendita").astype(int)   # nello stesso giorno gli acquisti vengono prima delle vendite
    d = d.sort_values(["Data", "_o"], kind="stable").drop(columns="_o").reset_index(drop=True)
    return d, dropped

def load_transactions(key):
    if key == "demo":
        d, _ = normalize_tx(st.session_state.get("demo_tx"))
        return d
    try:
        if TRANSACTIONS_FILE.exists():
            payload = json.loads(TRANSACTIONS_FILE.read_text(encoding="utf-8"))
            return normalize_tx(pd.DataFrame(payload.get("transactions", [])))[0]
    except Exception:
        pass
    return pd.DataFrame(columns=TX_COLUMNS)

def save_transactions(key, df):
    d, _ = normalize_tx(df)
    if key == "demo":
        st.session_state["demo_tx"] = d
        return True
    try:
        rec = d.assign(Data=d["Data"].map(lambda x_: x_.isoformat())).to_dict(orient="records")
        TRANSACTIONS_FILE.write_text(json.dumps({"transactions": rec, "saved_at": pd.Timestamp.now().isoformat()}, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except Exception as e_:
        st.error(f"Errore nel salvataggio del registro: {e_}")
        return False

def parse_transactions_file(data, filename):
    """Importa operazioni da CSV/Excel: colonne Data, Ticker (o ISIN), Tipo, Quantità, Prezzo (o Importo), Commissioni.
    → (DataFrame, righe scartate, ticker non risolti)"""
    sheets = read_workbook_raw(data, filename)
    if not sheets:
        raise ValueError("Il file non contiene dati leggibili.")
    raw = next(iter(sheets.values()))
    raw = raw.map(_strip_exchange_prefix) if hasattr(raw, "map") else raw.applymap(_strip_exchange_prefix)

    def role(n):
        if n in ("data", "date") or n.startswith(("data ", "date ", "trade date")):
            return "date"
        if any(k in n for k in ("ticker", "simbolo", "symbol", "isin", "titolo", "strumento", "prodotto", "security", "instrument")):
            return "ticker"
        if any(k in n for k in ("quantit", "qta", "qty", "shares", "pezzi", "numero")):
            return "qty"
        if any(k in n for k in ("commission", "fee", "costi", "spese", "competenze")):
            return "fee"
        if any(k in n for k in ("tipo", "operazione", "type", "side", "segno", "buy", "azione", "causale")):
            return "type"
        if any(k in n for k in ("prezzo", "price", "corso", "quotazione")):
            return "price"
        if any(k in n for k in ("importo", "controvalore", "amount", "valore", "total", "netto", "lordo")):
            return "amount"
        return None
    hdr = None
    for i_ in raw.index[:40]:
        roles_ = {role(_norm_text(v_)) for v_ in raw.loc[i_].tolist() if not _is_blank(v_)} - {None}
        if {"date", "ticker", "qty"} <= roles_:
            hdr = i_
            break
    if hdr is None:
        raise ValueError("Servono almeno le colonne «Data», «Ticker» (o ISIN) e «Quantità»; poi «Tipo», «Prezzo» e «Commissioni».")
    col = {}
    for c_ in raw.columns:
        r_ = role(_norm_text(raw.at[hdr, c_]))
        if r_ and r_ not in col:
            col[r_] = c_
    if "price" not in col and "amount" not in col:
        raise ValueError("Manca la colonna del prezzo (o dell'importo).")
    rows, unresolved = [], []
    for i_ in raw.index[raw.index > hdr]:
        row = raw.loc[i_]
        if all(_is_blank(v_) for v_ in row.tolist()):
            continue
        tk = str(row[col["ticker"]]).strip() if not _is_blank(row[col["ticker"]]) else ""
        if tk and ISIN_PATTERN.match(tk.upper()):
            hit = resolve_to_yahoo_ticker(tk.upper(), "")
            if hit:
                tk = hit[0]
            else:
                unresolved.append(tk)
        qty = _num(row[col["qty"]])
        price = _num(row[col["price"]]) if "price" in col else np.nan
        if not np.isfinite(price) and "amount" in col and np.isfinite(qty) and qty != 0:
            price = abs(_num(row[col["amount"]])) / abs(qty)
        rows.append({"Data": row[col["date"]], "Ticker": tk, "Tipo": row[col["type"]] if "type" in col else None, "Quantità": qty,
                     "Prezzo (€)": price, "Commissioni (€)": _num(row[col["fee"]]) if "fee" in col else 0.0})
    d, dropped = normalize_tx(pd.DataFrame(rows))
    return d, dropped, unresolved

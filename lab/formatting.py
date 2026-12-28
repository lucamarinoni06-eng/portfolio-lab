"""Formattazione di numeri, percentuali e valute in stile italiano."""


import threading

_local = threading.local()   # per sessione: in inglese migliaia con la virgola e decimali con il punto


def set_lang(lang):
    _local.en = lang == "en"


def _is_en():
    return getattr(_local, "en", False)


def _swap(s):
    return s if _is_en() else s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_eur(x, decimals=0):
    if round(x, decimals) == 0:
        x = 0.0  # evita "-0"
    return _swap(f"€ {x:,.{decimals}f}")

def fmt_pct(x, decimals=1, sign=False):
    s = f"{x:+.{decimals}f}%" if sign else f"{x:.{decimals}f}%"
    return s if _is_en() else s.replace(".", ",")

# ======================================================
# TEST DEL PORTAFOGLIO: motore (flussi di cassa, valuta, tasse, costi) e metriche
# ======================================================
# Il motore tiene il conto, titolo per titolo, di valore di mercato e COSTO FISCALE. Per questo può:
#  - gestire versamenti e prelievi periodici, anche indicizzati all'inflazione (flussi di cassa);
#  - lavorare nella valuta del portafoglio, con cambi storici e copertura (hedging) facoltativa;
#  - applicare l'imposta sulle plusvalenze solo quando si VENDE (ribilanciamenti e prelievi), con zainetto fiscale
#    delle minusvalenze (scadenza a 4 anni), regola ETF, aliquote 26% / 12,5%, bollo annuo, imposta sui dividendi
#    dei titoli singoli, costi di transazione; e stimare l'imposta latente su quanto resta.
# Semplificazioni dichiarate nell'interfaccia: dividendi reinvestiti al lordo (prezzi rettificati) e tassati a parte
# solo per i titoli singoli; bollo prelevato dal portafoglio senza realizzare plusvalenze; regime amministrato.
CCY_SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF "}

def fmt_num(x, decimals=0):
    return _swap(f"{x:,.{decimals}f}")

def fmt_cur(x, ccy="EUR", decimals=0):
    sign = "-" if x < 0 and round(x, decimals) != 0 else ""
    return f"{sign}{CCY_SYMBOLS.get(ccy, ccy + ' ')}{fmt_num(abs(x), decimals)}"

def fmt_cur_signed(x, ccy="EUR", decimals=0):
    if round(x, decimals) == 0:
        return fmt_cur(0, ccy, decimals)
    return ("+" if x > 0 else "-") + f"{CCY_SYMBOLS.get(ccy, ccy + ' ')}{fmt_num(abs(x), decimals)}"

def _it(x, dec=1, sign=False):
    s = f"{x:+.{dec}f}" if sign else f"{x:.{dec}f}"
    return s if _is_en() else s.replace(".", ",")

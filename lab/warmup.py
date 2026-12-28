"""Riscaldamento della cache all'avvio dell'app (solo online).

Il primo visitatore, o chi arriva dopo che l'app si è riavviata, aspetterebbe 10-15 secondi (e fino a 30 aprendo Screener o
Overlap ETF) per scaricare da Yahoo Finance i dati della demo. Qui un thread in background richiama le stesse funzioni che
usa la demo, con gli stessi argomenti, così i risultati finiscono nella cache condivisa prima che arrivi qualcuno, e li
rinnova prima che scadano (i prezzi durano 30 minuti). Non tocca i dati degli utenti e non scrive nulla su disco.

L'elenco DEMO_CALLS è stato ricavato registrando le chiamate della demo (portafoglio dimostrativo, 3 anni, indice MSCI World):
se cambi la demo, va rifatto (vedi tests/README.md).
"""
import logging
import os
import threading
import time

_started = False
_lock = threading.Lock()
REFRESH_SECONDS = 25 * 60          # la cache dei prezzi dura 30 minuti
log = logging.getLogger("portfolio.warmup")

DEMO_CALLS = [
    ("load_data", (['EURUSD=X'], 3)),
    ("load_data", (['VWCE.DE', 'VOO', 'QQQ', 'EIMI.MI', 'VFIAX', 'FCNTX', 'VBTLX', 'AGGH.MI', 'IEF', 'SGLD.MI', 'VNQ', 'AAPL', 'MSFT', 'ASML.AS', 'ENI.MI'], 3)),
    ("load_benchmark_data", ('URTH', 3)),
    ("_ticker_currency_cached", ('AAPL',)),
    ("_ticker_currency_cached", ('AGGH.MI',)),
    ("_ticker_currency_cached", ('ASML.AS',)),
    ("_ticker_currency_cached", ('EIMI.MI',)),
    ("_ticker_currency_cached", ('ENI.MI',)),
    ("_ticker_currency_cached", ('FCNTX',)),
    ("_ticker_currency_cached", ('IEF',)),
    ("_ticker_currency_cached", ('MSFT',)),
    ("_ticker_currency_cached", ('QQQ',)),
    ("_ticker_currency_cached", ('SGLD.MI',)),
    ("_ticker_currency_cached", ('URTH',)),
    ("_ticker_currency_cached", ('VBTLX',)),
    ("_ticker_currency_cached", ('VFIAX',)),
    ("_ticker_currency_cached", ('VNQ',)),
    ("_ticker_currency_cached", ('VOO',)),
    ("_ticker_currency_cached", ('VWCE.DE',)),
    ("_geo_cached", ('AAPL', 1)),
    ("_geo_cached", ('AAPL',)),
    ("_geo_cached", ('AGGH.MI',)),
    ("_geo_cached", ('AMZN', 1)),
    ("_geo_cached", ('ASML.AS',)),
    ("_geo_cached", ('EIMI.MI',)),
    ("_geo_cached", ('ENI.MI',)),
    ("_geo_cached", ('FCNTX',)),
    ("_geo_cached", ('GOOGL', 1)),
    ("_geo_cached", ('IEF',)),
    ("_geo_cached", ('LLY', 1)),
    ("_geo_cached", ('META', 1)),
    ("_geo_cached", ('MSFT', 1)),
    ("_geo_cached", ('MSFT',)),
    ("_geo_cached", ('NVDA', 1)),
    ("_geo_cached", ('QQQ',)),
    ("_geo_cached", ('SGLD.MI',)),
    ("_geo_cached", ('SPCX', 1)),
    ("_geo_cached", ('V', 1)),
    ("_geo_cached", ('VBTLX',)),
    ("_geo_cached", ('VFIAX',)),
    ("_geo_cached", ('VNQ',)),
    ("_geo_cached", ('VOO',)),
    ("_geo_cached", ('VWCE.DE',)),
    ("_get_top_holdings_cached", ('AGGH.MI',)),
    ("_get_top_holdings_cached", ('EIMI.MI',)),
    ("_get_top_holdings_cached", ('FCNTX',)),
    ("_get_top_holdings_cached", ('IEF',)),
    ("_get_top_holdings_cached", ('QQQ',)),
    ("_get_top_holdings_cached", ('SGLD.MI',)),
    ("_get_top_holdings_cached", ('VBTLX',)),
    ("_get_top_holdings_cached", ('VFIAX',)),
    ("_get_top_holdings_cached", ('VNQ',)),
    ("_get_top_holdings_cached", ('VOO',)),
    ("_get_top_holdings_cached", ('VWCE.DE',)),
]


def _warm_once():
    from lab import data
    # prima i prezzi (servono a tutte le pagine), poi le anagrafiche e le posizioni dei fondi
    ordered = sorted(DEMO_CALLS, key=lambda c: c[0] not in ("load_data", "load_benchmark_data"))
    for name, args in ordered:
        try:
            getattr(data, name)(*args)
        except Exception as e:      # una richiesta fallita non deve fermare le altre
            log.warning("warm-up: %s%s non riuscita: %s", name, args, e)
        time.sleep(0.15)            # non martellare Yahoo


def _loop():
    while True:
        t0 = time.time()
        try:
            _warm_once()
            log.info("warm-up completato in %.0f s", time.time() - t0)
        except Exception as e:
            log.warning("warm-up non riuscito: %s", e)
        time.sleep(REFRESH_SECONDS)


def start(enabled=True):
    """Avvia il riscaldamento una sola volta per processo (e solo se l'app gira su un vero server)."""
    global _started
    if not enabled or os.environ.get("PORTFOLIO_WARMUP", "1") == "0":
        return
    import streamlit as st
    if not st.runtime.exists():
        return          # test automatici o esecuzione senza server
    with _lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_loop, daemon=True, name="portfolio-warmup").start()

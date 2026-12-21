"""Dati di riferimento: catalogo degli strumenti e profili geografici degli indici (stime editoriali, da aggiornare)."""


# ======================================================
# CATALOGO CURATO PER LA CLASSIFICAZIONE DEL PORTAFOGLIO (dati editoriali, non esaustivi)
# ======================================================
ASSET_CATALOG = [
    {"Ticker": "VWCE.DE", "Nome": "Vanguard FTSE All-World UCITS ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Globale"},
    {"Ticker": "IWDA.AS", "Nome": "iShares Core MSCI World UCITS ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Globale"},
    {"Ticker": "URTH", "Nome": "iShares MSCI World ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Globale"},
    {"Ticker": "VOO", "Nome": "Vanguard S&P 500 ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "USA"},
    {"Ticker": "SPY", "Nome": "SPDR S&P 500 ETF Trust", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "USA"},
    {"Ticker": "VTI", "Nome": "Vanguard Total Stock Market ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "USA"},
    {"Ticker": "QQQ", "Nome": "Invesco QQQ Trust (Nasdaq 100)", "Tipologia": "ETF", "Categoria": "Azionario Tech/Settoriale", "Area Geografica": "USA"},
    {"Ticker": "XLK", "Nome": "Technology Select Sector SPDR", "Tipologia": "ETF", "Categoria": "Azionario Tech/Settoriale", "Area Geografica": "USA"},
    {"Ticker": "SMH", "Nome": "VanEck Semiconductor ETF", "Tipologia": "ETF", "Categoria": "Azionario Tech/Settoriale", "Area Geografica": "USA"},
    {"Ticker": "EXSA.DE", "Nome": "iShares STOXX Europe 600 UCITS ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Europa"},
    {"Ticker": "VGK", "Nome": "Vanguard FTSE Europe ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Europa"},
    {"Ticker": "XMIB.MI", "Nome": "Amundi FTSE MIB UCITS ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Italia"},
    {"Ticker": "VWO", "Nome": "Vanguard FTSE Emerging Markets ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Mercati Emergenti"},
    {"Ticker": "EIMI.L", "Nome": "iShares Core MSCI EM IMI UCITS ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Mercati Emergenti"},
    {"Ticker": "AAXJ", "Nome": "iShares MSCI All Country Asia ex Japan ETF", "Tipologia": "ETF", "Categoria": "Azionario Large Cap", "Area Geografica": "Asia"},
    {"Ticker": "TLT", "Nome": "iShares 20+ Year Treasury Bond ETF", "Tipologia": "ETF", "Categoria": "Obbligazionario Governativo", "Area Geografica": "USA"},
    {"Ticker": "IEF", "Nome": "iShares 7-10 Year Treasury Bond ETF", "Tipologia": "ETF", "Categoria": "Obbligazionario Governativo", "Area Geografica": "USA"},
    {"Ticker": "EUNA.DE", "Nome": "iShares Euro Government Bond ETF", "Tipologia": "ETF", "Categoria": "Obbligazionario Governativo", "Area Geografica": "Europa"},
    {"Ticker": "LQD", "Nome": "iShares iBoxx Investment Grade Corporate Bond ETF", "Tipologia": "ETF", "Categoria": "Obbligazionario Corporate", "Area Geografica": "USA"},
    {"Ticker": "VCIT", "Nome": "Vanguard Intermediate-Term Corporate Bond ETF", "Tipologia": "ETF", "Categoria": "Obbligazionario Corporate", "Area Geografica": "USA"},
    {"Ticker": "GLD", "Nome": "SPDR Gold Shares", "Tipologia": "ETF", "Categoria": "Materie Prime", "Area Geografica": "Globale"},
    {"Ticker": "IAU", "Nome": "iShares Gold Trust", "Tipologia": "ETF", "Categoria": "Materie Prime", "Area Geografica": "Globale"},
    {"Ticker": "SLV", "Nome": "iShares Silver Trust", "Tipologia": "ETF", "Categoria": "Materie Prime", "Area Geografica": "Globale"},
    {"Ticker": "VNQ", "Nome": "Vanguard Real Estate ETF", "Tipologia": "ETF", "Categoria": "Immobiliare (REIT)", "Area Geografica": "USA"},
    {"Ticker": "SCHH", "Nome": "Schwab US REIT ETF", "Tipologia": "ETF", "Categoria": "Immobiliare (REIT)", "Area Geografica": "USA"},
    {"Ticker": "AOR", "Nome": "iShares Core Growth Allocation ETF", "Tipologia": "ETF", "Categoria": "Multi-Asset/Bilanciato", "Area Geografica": "USA"},
]

for _tk, _nome, _tipo, _cat, _area in (
    ("EIMI.MI", "iShares Core MSCI EM IMI UCITS ETF", "ETF", "Azionario Large Cap", "Mercati Emergenti"),
    ("AGGH.MI", "iShares Core Global Aggregate Bond UCITS ETF", "ETF", "Obbligazionario Aggregato", "Globale"),
    ("SGLD.MI", "Invesco Physical Gold ETC", "ETC", "Materie Prime", "Globale"),
    ("VFIAX", "Vanguard 500 Index Fund Admiral", "Fondo", "Azionario Large Cap", "USA"),
    ("FCNTX", "Fidelity Contrafund", "Fondo", "Azionario Large Cap", "USA"),
    ("VBTLX", "Vanguard Total Bond Market Index Admiral", "Fondo", "Obbligazionario Aggregato", "USA"),
    ("AAPL", "Apple Inc.", "Azione", "Azionario - Technology", "USA"),
    ("MSFT", "Microsoft Corporation", "Azione", "Azionario - Technology", "USA"),
    ("ASML.AS", "ASML Holding N.V.", "Azione", "Azionario - Technology", "Europa"),
    ("ENI.MI", "Eni S.p.A.", "Azione", "Azionario - Energy", "Italia"),
):
    ASSET_CATALOG.append({"Ticker": _tk, "Nome": _nome, "Tipologia": _tipo, "Categoria": _cat, "Area Geografica": _area})

CATALOG_BY_TICKER = {a["Ticker"]: a for a in ASSET_CATALOG}

# ======================================================
# ESPOSIZIONE GEOGRAFICA REALE (look-through di ETF e fondi)
# ======================================================
# Paese → (codice ISO-3 per la mappa, macro-area). Le voci "Altri ..." raccolgono i paesi minori degli indici.
GEO_COUNTRIES = {
    "Stati Uniti": ("USA", "Nord America"), "Canada": ("CAN", "Nord America"),
    "Regno Unito": ("GBR", "Europa"), "Francia": ("FRA", "Europa"), "Germania": ("DEU", "Europa"), "Svizzera": ("CHE", "Europa"),
    "Paesi Bassi": ("NLD", "Europa"), "Italia": ("ITA", "Europa"), "Spagna": ("ESP", "Europa"), "Svezia": ("SWE", "Europa"),
    "Danimarca": ("DNK", "Europa"), "Belgio": ("BEL", "Europa"), "Irlanda": ("IRL", "Europa"), "Finlandia": ("FIN", "Europa"),
    "Norvegia": ("NOR", "Europa"), "Austria": ("AUT", "Europa"), "Portogallo": ("PRT", "Europa"), "Lussemburgo": ("LUX", "Europa"),
    "Giappone": ("JPN", "Giappone"), "Australia": ("AUS", "Pacifico sviluppato"), "Hong Kong": ("HKG", "Pacifico sviluppato"),
    "Singapore": ("SGP", "Pacifico sviluppato"), "Nuova Zelanda": ("NZL", "Pacifico sviluppato"), "Israele": ("ISR", "Pacifico sviluppato"),
    "Cina": ("CHN", "Mercati emergenti"), "India": ("IND", "Mercati emergenti"), "Taiwan": ("TWN", "Mercati emergenti"),
    "Corea del Sud": ("KOR", "Mercati emergenti"), "Brasile": ("BRA", "Mercati emergenti"), "Arabia Saudita": ("SAU", "Mercati emergenti"),
    "Sudafrica": ("ZAF", "Mercati emergenti"), "Messico": ("MEX", "Mercati emergenti"), "Thailandia": ("THA", "Mercati emergenti"),
    "Indonesia": ("IDN", "Mercati emergenti"), "Malesia": ("MYS", "Mercati emergenti"), "Emirati Arabi Uniti": ("ARE", "Mercati emergenti"),
    "Polonia": ("POL", "Mercati emergenti"), "Turchia": ("TUR", "Mercati emergenti"), "Cile": ("CHL", "Mercati emergenti"),
    "Altri Europa": (None, "Europa"), "Altri sviluppati": (None, "Pacifico sviluppato"), "Altri emergenti": (None, "Mercati emergenti"),
    "Non geografico (oro, materie prime)": (None, "Non geografico"), "Non classificato": (None, "Non classificato"),
}

GEO_EN2IT = {
    "United States": "Stati Uniti", "USA": "Stati Uniti", "Canada": "Canada", "United Kingdom": "Regno Unito", "France": "Francia",
    "Germany": "Germania", "Switzerland": "Svizzera", "Netherlands": "Paesi Bassi", "Italy": "Italia", "Spain": "Spagna", "Sweden": "Svezia",
    "Denmark": "Danimarca", "Belgium": "Belgio", "Ireland": "Irlanda", "Finland": "Finlandia", "Norway": "Norvegia", "Austria": "Austria",
    "Portugal": "Portogallo", "Luxembourg": "Lussemburgo", "Japan": "Giappone", "Australia": "Australia", "Hong Kong": "Hong Kong",
    "Singapore": "Singapore", "New Zealand": "Nuova Zelanda", "Israel": "Israele", "China": "Cina", "India": "India", "Taiwan": "Taiwan",
    "South Korea": "Corea del Sud", "Korea": "Corea del Sud", "Brazil": "Brasile", "Saudi Arabia": "Arabia Saudita", "South Africa": "Sudafrica",
    "Mexico": "Messico", "Thailand": "Thailandia", "Indonesia": "Indonesia", "Malaysia": "Malesia", "United Arab Emirates": "Emirati Arabi Uniti",
    "Poland": "Polonia", "Turkey": "Turchia", "Chile": "Cile", "Bermuda": "Stati Uniti", "Cayman Islands": "Cina", "Jersey": "Regno Unito", "Uruguay": "Altri emergenti",
}

# Composizione per paese (in %) degli indici più comuni: valori APPROSSIMATI, da aggiornare periodicamente.
GEO_INDEX_PROFILES = {
    "ACWI": ("FTSE All-World / MSCI ACWI", {"Stati Uniti": 62, "Giappone": 5.5, "Regno Unito": 3.5, "Cina": 3, "Canada": 2.8, "Francia": 2.5,
                                             "Svizzera": 2.2, "Germania": 2.2, "Taiwan": 2.2, "India": 2, "Australia": 1.8, "Corea del Sud": 1.2,
                                             "Paesi Bassi": 1.1, "Altri Europa": 3.5, "Altri sviluppati": 1.5, "Altri emergenti": 3}),
    "WORLD": ("MSCI World", {"Stati Uniti": 72, "Giappone": 5.5, "Regno Unito": 3.5, "Canada": 3, "Francia": 2.6, "Svizzera": 2.4, "Germania": 2.3,
                              "Australia": 1.7, "Paesi Bassi": 1.1, "Svezia": 0.9, "Danimarca": 0.7, "Italia": 0.7, "Spagna": 0.8,
                              "Altri Europa": 1.6, "Altri sviluppati": 1.2}),
    "DEV_EXUS": ("Paesi sviluppati esclusi USA", {"Giappone": 21, "Regno Unito": 13, "Canada": 11, "Francia": 9, "Svizzera": 8.5, "Germania": 8,
                                                  "Australia": 6.5, "Paesi Bassi": 4, "Svezia": 3, "Danimarca": 2.5, "Italia": 2.5, "Spagna": 2.5,
                                                  "Altri Europa": 4.5, "Altri sviluppati": 4}),
    "USA": ("Azioni / obbligazioni USA", {"Stati Uniti": 100}),
    "EM": ("Mercati emergenti", {"Cina": 27, "India": 20, "Taiwan": 19, "Corea del Sud": 10, "Brasile": 4.5, "Arabia Saudita": 3.5, "Sudafrica": 3,
                                 "Messico": 2, "Thailandia": 1.3, "Indonesia": 1.3, "Malesia": 1.3, "Emirati Arabi Uniti": 1.3, "Altri emergenti": 5.8}),
    "EUROPE": ("Europa", {"Regno Unito": 22, "Francia": 15, "Svizzera": 14, "Germania": 13.5, "Paesi Bassi": 7, "Svezia": 5.5, "Danimarca": 4,
                          "Italia": 4.5, "Spagna": 4.5, "Finlandia": 1.5, "Belgio": 1.5, "Altri Europa": 7}),
    "EUROZONE": ("Area euro", {"Francia": 31, "Germania": 28, "Paesi Bassi": 13, "Spagna": 9, "Italia": 8, "Finlandia": 3, "Belgio": 3, "Altri Europa": 5}),
    "JAPAN": ("Giappone", {"Giappone": 100}), "ITALY": ("Italia", {"Italia": 100}), "CHINA": ("Cina", {"Cina": 100}), "INDIA": ("India", {"India": 100}),
    "ASIA_EXJ": ("Asia escluso Giappone", {"Cina": 28, "Taiwan": 23, "India": 20, "Corea del Sud": 12, "Hong Kong": 5, "Singapore": 4, "Altri emergenti": 8}),
    "GLOBAL_AGG": ("Obbligazioni globali aggregate", {"Stati Uniti": 42, "Giappone": 10, "Cina": 9, "Francia": 5, "Germania": 4.5, "Regno Unito": 4.5,
                                                      "Italia": 3.5, "Canada": 3, "Spagna": 2.5, "Altri Europa": 6, "Altri sviluppati": 5, "Altri emergenti": 5}),
    "EURO_GOV": ("Titoli di Stato area euro", {"Francia": 25, "Italia": 23, "Germania": 18, "Spagna": 14, "Belgio": 4, "Paesi Bassi": 4, "Altri Europa": 12}),
    "NONGEO": ("Oro e materie prime", {"Non geografico (oro, materie prime)": 100}),
}

GEO_TICKER_PROFILE = {
    "VWCE.DE": "ACWI", "VWCE.MI": "ACWI", "VWRL.AS": "ACWI", "VWRA.L": "ACWI", "VT": "ACWI", "ACWI": "ACWI", "SSAC.L": "ACWI",
    "IWDA.AS": "WORLD", "IWDA.L": "WORLD", "SWDA.MI": "WORLD", "SWDA.L": "WORLD", "URTH": "WORLD", "XDWD.DE": "WORLD", "EUNL.DE": "WORLD",
    "IDEV": "DEV_EXUS", "EFA": "DEV_EXUS", "VEA": "DEV_EXUS",
    "VOO": "USA", "SPY": "USA", "IVV": "USA", "VTI": "USA", "QQQ": "USA", "XLK": "USA", "CSPX.L": "USA", "SXR8.DE": "USA", "VUSA.AS": "USA",
    "VFIAX": "USA", "VTSAX": "USA", "FXAIX": "USA", "VBTLX": "USA", "IEF": "USA", "TLT": "USA", "LQD": "USA", "VCIT": "USA", "AGG": "USA",
    "BND": "USA", "IUSB": "USA", "VNQ": "USA", "SCHH": "USA",
    "EIMI.MI": "EM", "EIMI.L": "EM", "EIMI.AS": "EM", "IEMG": "EM", "VWO": "EM", "EEM": "EM", "VFEM.AS": "EM",
    "VGK": "EUROPE", "EXSA.DE": "EUROPE", "IMEU.AS": "EUROPE", "MEUD.PA": "EUROPE", "EXW1.DE": "EUROZONE", "FEZ": "EUROZONE",
    "XMIB.MI": "ITALY", "FTSEMIB.MI": "ITALY", "AAXJ": "ASIA_EXJ", "EWJ": "JAPAN", "MCHI": "CHINA", "INDA": "INDIA",
    "AGGH.MI": "GLOBAL_AGG", "AGGH.L": "GLOBAL_AGG", "IAGG": "GLOBAL_AGG", "EUNA.DE": "EURO_GOV", "IEGA.MI": "EURO_GOV",
    "GLD": "NONGEO", "IAU": "NONGEO", "SLV": "NONGEO", "SGLD.MI": "NONGEO", "SGLD.L": "NONGEO", "PHAU.MI": "NONGEO", "4GLD.DE": "NONGEO",
}

GEO_NAME_RULES = [   # (parole nel nome o nella categoria del fondo, profilo): la prima che corrisponde vince
    (("gold", "silver", "precious", "commodit", "physical", "oro"), "NONGEO"),
    (("all-world", "all world", "acwi", "all country world", "total world"), "ACWI"),
    (("emerging", "emergent", "em imi", "msci em"), "EM"),
    (("ex-us", "ex us", "international developed", "developed markets ex", "eafe"), "DEV_EXUS"),
    (("msci world", "developed world", "world"), "WORLD"),
    (("asia ex japan", "asia ex-japan"), "ASIA_EXJ"),
    (("japan", "nikkei", "topix"), "JAPAN"), (("china",), "CHINA"), (("india",), "INDIA"), (("ftse mib", "italy", "italia"), "ITALY"),
    (("euro government", "eurozone government", "euro govt"), "EURO_GOV"), (("eurozone", "euro stoxx", "emu"), "EUROZONE"),
    (("europe", "stoxx", "european"), "EUROPE"), (("global aggregate", "global bond"), "GLOBAL_AGG"),
    (("s&p 500", "s&p500", "nasdaq", "russell", "total stock market", "total market", "u.s.", "usa", " us ", "treasury", "dow jones",
      "large blend", "large growth", "large value", "intermediate core", "real estate"), "USA"),
]

def _profile_from_name(*texts):
    t = " " + " ".join(str(x_ or "").lower() for x_ in texts) + " "
    for words, prof in GEO_NAME_RULES:
        if any(w_ in t for w_ in words):
            return prof
    return None

# Tipi noti senza chiedere a Yahoo: meno richieste = meno blocchi sui server cloud
KNOWN_ASSET_TYPES = {**{t_: "ETF" for t_ in GEO_TICKER_PROFILE},
                     "VFIAX": "MUTUALFUND", "VTSAX": "MUTUALFUND", "FXAIX": "MUTUALFUND", "FCNTX": "MUTUALFUND", "VBTLX": "MUTUALFUND",
                     "AAPL": "EQUITY", "MSFT": "EQUITY", "ASML.AS": "EQUITY", "ENI.MI": "EQUITY"}

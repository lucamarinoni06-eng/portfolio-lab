"""Salvataggio: file su disco o nella sessione dell'utente, preferenze, backup, portafoglio salvato e storico."""
from pathlib import Path
import json
import os
import pandas as pd
import streamlit as st


# ======================================================
# SALVATAGGIO PERSISTENTE SU DISCO (portafoglio + registro operazioni)
# ======================================================
# Modalità di archiviazione:
#  - "session": i dati restano SOLO nella sessione del browser di chi usa l'app (default online, es. Streamlit Cloud):
#    ogni utente vede solo i propri dati, il server non conserva nulla; si salvano/ripristinano con un file di backup.
#  - "disk": file JSON nella cartella data/ (default in locale, comodo per uso personale).
# Si può forzare con la variabile d'ambiente PORTFOLIO_STORAGE=session|disk.
_storage_env = os.environ.get("PORTFOLIO_STORAGE", "").strip().lower()

STORAGE_MODE = _storage_env if _storage_env in ("session", "disk") else (
    "session" if Path("/mount/src").exists() else "disk")

SAVE_DIR = Path("data")

if STORAGE_MODE == "disk":
    SAVE_DIR.mkdir(exist_ok=True)

class StoreFile:
    """File JSON con la stessa interfaccia minima di Path (exists/read_text/write_text/unlink),
    salvato su disco oppure nella sessione dell'utente a seconda di STORAGE_MODE."""

    def __init__(self, name):
        self.name = name
        self.path = SAVE_DIR / name

    def _bucket(self):
        return st.session_state.setdefault("_session_store", {})

    def exists(self):
        return self.name in self._bucket() if STORAGE_MODE == "session" else self.path.exists()

    def read_text(self, encoding="utf-8"):
        if STORAGE_MODE == "session":
            if self.name not in self._bucket():
                raise FileNotFoundError(self.name)
            return self._bucket()[self.name]
        return self.path.read_text(encoding=encoding)

    def write_text(self, text, encoding="utf-8"):
        if STORAGE_MODE == "session":
            self._bucket()[self.name] = text
        else:
            self.path.write_text(text, encoding=encoding)

    def unlink(self):
        if STORAGE_MODE == "session":
            self._bucket().pop(self.name, None)
        elif self.path.exists():
            self.path.unlink()

SAVE_FILE = StoreFile("portfolio_save.json")

TRANSACTIONS_FILE = StoreFile("transactions_save.json")

HISTORY_FILE = StoreFile("history.json")

PREFS_FILE = StoreFile("preferences.json")

STORE_FILES = (SAVE_FILE, TRANSACTIONS_FILE, HISTORY_FILE, PREFS_FILE)

def load_prefs():
    """Preferenze dell'utente (dashboard, avvisi, categorie personalizzate)."""
    try:
        data = json.loads(PREFS_FILE.read_text(encoding="utf-8")) if PREFS_FILE.exists() else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def save_prefs(prefs):
    try:
        PREFS_FILE.write_text(json.dumps(prefs, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e_:
        st.warning(f"Preferenze non salvate: {e_}")

BACKUP_FORMAT = "portfolio-lab-backup"

def export_backup():
    """Tutti i dati dell'utente (portafoglio salvato, registro, storico) in un unico JSON scaricabile."""
    files = {}
    for f_ in STORE_FILES:
        if f_.exists():
            try:
                files[f_.name] = json.loads(f_.read_text(encoding="utf-8"))
            except Exception:
                pass
    return json.dumps({"format": BACKUP_FORMAT, "version": 1,
                       "exported_at": pd.Timestamp.now().isoformat(), "files": files},
                      ensure_ascii=False, indent=1).encode("utf-8")

def import_backup(raw):
    """Ripristina un backup creato da export_backup. Ritorna il numero di sezioni ripristinate."""
    payload = json.loads(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
    if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT:
        raise ValueError("il file non è un backup di Portfolio Lab")
    known = {f_.name: f_ for f_ in STORE_FILES}
    n = 0
    for name, content in (payload.get("files") or {}).items():
        if name in known and isinstance(content, dict):
            known[name].write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
            n += 1
    st.session_state["_prefs_gen"] = st.session_state.get("_prefs_gen", 0) + 1   # i controlli rileggono le preferenze
    return n

def save_portfolio_to_disk(df, targets, benchmark_ticker):
    try:
        df_to_save = df.copy()
        if "Data_Apertura" in df_to_save.columns:
            df_to_save["Data_Apertura"] = df_to_save["Data_Apertura"].apply(
                lambda x: str(x) if pd.notnull(x) else None
            )
        payload = {
            "portfolio": df_to_save.to_dict(orient="records"),
            "targets": targets,
            "benchmark": benchmark_ticker if benchmark_ticker else "",
            "saved_at": pd.Timestamp.now().isoformat()
        }
        SAVE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception as e:
        st.sidebar.error(f"Errore nel salvataggio: {e}")
        return False

def load_portfolio_from_disk():
    if SAVE_FILE.exists():
        try:
            payload = json.loads(SAVE_FILE.read_text(encoding="utf-8"))
            df = pd.DataFrame(payload.get("portfolio", []))
            if not df.empty and "Data_Apertura" in df.columns:
                df["Data_Apertura"] = pd.to_datetime(df["Data_Apertura"], errors="coerce").dt.date
            targets = payload.get("targets", {})
            benchmark = payload.get("benchmark", "")
            saved_at = payload.get("saved_at")
            return df, targets, benchmark, saved_at
        except Exception as e:
            st.sidebar.error(f"Errore nel caricamento del salvataggio: {e}")
    return None, {}, "", None

def load_history(key):
    if key == "demo":
        return list(st.session_state.get("demo_history", []))
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8")) if HISTORY_FILE.exists() else {}
        return sorted(data.get(key, []), key=lambda x_: x_["date"])
    except Exception:
        return []

def save_history(key, snaps):
    snaps = sorted(snaps, key=lambda x_: x_["date"])
    if key == "demo":
        st.session_state["demo_history"] = snaps
        return True
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8")) if HISTORY_FILE.exists() else {}
        data[key] = snaps
        HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except Exception as e_:
        st.error(f"Errore nel salvataggio dello storico: {e_}")
        return False

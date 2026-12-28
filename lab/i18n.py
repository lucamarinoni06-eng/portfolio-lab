"""Lingua dell'interfaccia (italiano / inglese).

Il codice dell'app è scritto in italiano. Quando si sceglie l'inglese, i testi vengono tradotti al momento di
mostrarli (etichette, titoli, messaggi, tabelle, grafici, PDF): la logica dei calcoli non cambia mai e i valori
scelti nei menu restano quelli italiani, così salvataggi e file importati funzionano allo stesso modo nelle due lingue.
"""
import functools
import hashlib
import re
import threading

import streamlit as st

from lab.i18n_en import EN

LANGS = {"it": "Italiano", "en": "English"}
_local = threading.local()   # ogni sessione gira nel proprio thread: la lingua di un utente non deve toccare quella di un altro

_LETTER = "A-Za-zÀ-ÿ"
# le etichette tipo «6 mesi» servono solo come corrispondenza esatta (altrimenti "6 mesi reali…" verrebbe spezzato)
_keys = sorted((k for k in EN if len(k) >= 2 and not re.fullmatch(r"\d+ (mesi|anni|anno|mese|giorni)", k)), key=len, reverse=True)


def _alt(k):
    p = re.escape(k)
    if k[0].isalpha():
        p = rf"(?<![{_LETTER}]){p}"
    if k[-1].isalpha():
        p = rf"{p}(?![{_LETTER}])"
    return p


_PATTERN = re.compile("|".join(_alt(k) for k in _keys))


def set_lang(lang):
    _local.lang = lang if lang in LANGS else "it"


def get_lang():
    """Lingua della sessione corrente (letta dallo stato della sessione, così vale anche nelle riesecuzioni parziali)."""
    try:
        choice = st.session_state.get("lang_ui")
        if choice in ("IT", "EN"):
            return "en" if choice == "EN" else "it"
    except Exception:
        pass
    return getattr(_local, "lang", "it")


@functools.lru_cache(maxsize=50000)
def _tr_en(s):
    hit = EN.get(s)
    if hit is not None:
        return hit
    if s.isupper() and len(s) > 3:   # titoli in maiuscolo (es. nella testata): traduce la versione normale e rimette le maiuscole
        base = s.capitalize()
        t = _PATTERN.sub(lambda m: EN[m.group(0)], EN.get(base, base))
        if t != base:
            return t.upper()
    return _PATTERN.sub(lambda m: EN[m.group(0)], s)


def tr(s):
    """Traduce una stringa (o la restituisce così com'è in italiano)."""
    if get_lang() != "en" or not isinstance(s, str) or len(s) < 2:
        return s
    return _tr_en(s)


# ---------------------------------------------------------------- installazione sui componenti di Streamlit

_TEXT_KW = ("label", "help", "placeholder", "body", "text", "delta", "caption", "title", "value_label")
_FORMAT_FUNC = {"radio", "selectbox", "multiselect", "select_slider", "segmented_control", "pills"}
_FIRST_TEXT = ["markdown", "caption", "write", "info", "warning", "error", "success", "subheader", "header", "title", "html",
               "toast", "spinner", "expander", "popover", "button", "download_button", "checkbox", "toggle", "radio", "selectbox",
               "multiselect", "select_slider", "slider", "number_input", "text_input", "text_area", "date_input", "time_input",
               "file_uploader", "metric", "progress", "form_submit_button", "link_button", "page_link", "segmented_control",
               "pills", "status", "text", "exception", "tabs"]
_COL_CLASSES = ["Column", "TextColumn", "NumberColumn", "SelectboxColumn", "CheckboxColumn", "DateColumn", "DatetimeColumn",
                "TimeColumn", "LinkColumn", "ProgressColumn", "ImageColumn", "LineChartColumn", "BarChartColumn",
                "AreaChartColumn", "ListColumn"]


def _tr_any(x):
    if isinstance(x, str):
        return tr(x)
    if isinstance(x, (list, tuple)) and x and all(isinstance(i, str) for i in x):
        return type(x)(tr(i) for i in x)
    return x


_STATEFUL = {"radio", "selectbox", "multiselect", "select_slider", "slider", "number_input", "text_input", "text_area", "checkbox",
             "toggle", "date_input", "time_input", "segmented_control", "pills", "file_uploader"}
_IDENTITY_SKIP = {"on_change", "args", "kwargs", "format_func", "help", "placeholder", "label_visibility", "width", "disabled",
                  "horizontal", "key", "icon", "type"}


def _stable_key(name, args, kwargs):
    """Chiave fissa ricavata dal testo italiano originale: così un widget senza chiave mantiene il suo valore anche
    quando cambia la lingua (altrimenti Streamlit lo vedrebbe come un widget nuovo e lo azzererebbe)."""
    ident = repr((name, [a for a in args if not callable(a)],
                  sorted((k, repr(v)) for k, v in kwargs.items() if k not in _IDENTITY_SKIP and not callable(v))))
    return "i18n_" + hashlib.md5(ident.encode("utf-8")).hexdigest()[:12]


def _wrap(name, orig, has_self):
    @functools.wraps(orig)
    def inner(*args, **kwargs):
        if name in _STATEFUL and "key" not in kwargs:
            kwargs["key"] = _stable_key(name, args[1:] if has_self else args, kwargs)
        if get_lang() != "en":
            return orig(*args, **kwargs)
        args = list(args)
        i0 = 1 if has_self else 0
        if len(args) > i0:
            if name == "progress":
                pass
            elif name in _FORMAT_FUNC | {"slider", "number_input", "text_input", "checkbox", "toggle", "text_area", "date_input",
                                         "file_uploader"} and kwargs.get("label_visibility") == "collapsed":
                pass
            else:
                args[i0] = _tr_any(args[i0])
        if name == "metric":
            for j in (i0 + 2,):   # delta passato come argomento posizionale
                if len(args) > j:
                    args[j] = _tr_any(args[j])
        if name == "write":
            args = [(_tr_any(a) if isinstance(a, str) else a) for a in args]
        if name == "text_input" and isinstance(kwargs.get("value"), str):
            kwargs["value"] = tr(kwargs["value"])   # testo predefinito (es. titolo del report)
        for k in _TEXT_KW:
            if k in kwargs:
                if k == "label" and kwargs.get("label_visibility") == "collapsed":
                    continue   # etichetta nascosta: lasciarla uguale mantiene stabile il widget (e la sua scelta) al cambio di lingua
                kwargs[k] = _tr_any(kwargs[k])
        if name in _FORMAT_FUNC:
            base = kwargs.get("format_func") or str
            kwargs["format_func"] = lambda x, _b=base: tr(_b(x)) if isinstance(_b(x), str) else _b(x)
        return orig(*args, **kwargs)
    return inner


def _tr_columns(data, kwargs, editable):
    """Traduce i titoli delle colonne (e, nelle tabelle di sola lettura, anche i valori testuali)."""
    import pandas as pd
    df = data.data if type(data).__name__ == "Styler" else data
    if not isinstance(df, pd.DataFrame):
        return data, kwargs
    cfg = dict(kwargs.get("column_config") or {})
    for c in df.columns:
        if isinstance(c, str) and c not in cfg and tr(c) != c:
            cfg[c] = st.column_config.Column(label=tr(c))
    if cfg:
        kwargs["column_config"] = cfg
    if not editable and df is not data:   # tabella formattata (Styler): traduce solo la visualizzazione dei testi
        obj_cols = [c for c in df.columns if df[c].dtype == object]
        if obj_cols:
            try:
                data = data.format(lambda v: tr(v) if isinstance(v, str) else v, subset=obj_cols)
            except Exception:
                pass
    if not editable and df is data:
        out = df.copy()
        for c in out.columns:
            if out[c].dtype == object:
                out[c] = out[c].map(lambda v: tr(v) if isinstance(v, str) else v)
        data = out
    return data, kwargs


def _wrap_table(name, orig, has_self):
    editable = name == "data_editor"

    @functools.wraps(orig)
    def inner(*args, **kwargs):
        if get_lang() != "en":
            return orig(*args, **kwargs)
        args = list(args)
        i0 = 1 if has_self else 0
        if len(args) > i0:
            args[i0], kwargs = _tr_columns(args[i0], kwargs, editable)
        elif "data" in kwargs:
            kwargs["data"], kwargs = _tr_columns(kwargs["data"], kwargs, editable)
        return orig(*args, **kwargs)
    return inner


def _tr_array(v):
    try:
        seq = list(v)
    except TypeError:
        return v
    if seq and all(isinstance(i, str) for i in seq):
        return tuple(tr(i) for i in seq)
    return v


def translate_figure(fig):
    """Copia di un grafico Plotly con testi, assi e legende tradotti."""
    import plotly.graph_objects as go
    f = go.Figure(fig)
    try:
        lay = f.layout
        if lay.title is not None and lay.title.text:
            lay.title.text = tr(lay.title.text)
        f.for_each_xaxis(lambda a: a.update(title_text=tr(a.title.text)) if a.title.text else None)
        f.for_each_yaxis(lambda a: a.update(title_text=tr(a.title.text)) if a.title.text else None)
        f.for_each_annotation(lambda a: a.update(text=tr(a.text)) if isinstance(a.text, str) else None)
        if lay.legend is not None and lay.legend.title is not None and lay.legend.title.text:
            lay.legend.title.text = tr(lay.legend.title.text)
        lay.separators = ".,"

        def one(t):
            if getattr(t, "name", None):
                t.name = tr(t.name)
            if getattr(t, "hovertemplate", None) and isinstance(t.hovertemplate, str):
                t.hovertemplate = tr(t.hovertemplate)
            if getattr(t, "legendgroup", None):
                t.legendgroup = tr(t.legendgroup)
            for attr in ("x", "y", "labels", "parents", "ids", "text"):
                try:
                    v = getattr(t, attr)
                except Exception:
                    continue
                if isinstance(v, str):
                    if attr == "text":
                        setattr(t, attr, tr(v))
                elif v is not None:
                    nv = _tr_array(v)
                    if nv is not v:
                        setattr(t, attr, nv)
            cb = getattr(t, "colorbar", None)
            if cb is not None and cb.title is not None and cb.title.text:
                cb.title.text = tr(cb.title.text)
        f.for_each_trace(one)
    except Exception:
        return fig
    return f


def _wrap_plotly(orig, has_self):
    @functools.wraps(orig)
    def inner(*args, **kwargs):
        if get_lang() == "en":
            args = list(args)
            i0 = 1 if has_self else 0
            if len(args) > i0:
                args[i0] = translate_figure(args[i0])
            elif "figure_or_data" in kwargs:
                kwargs["figure_or_data"] = translate_figure(kwargs["figure_or_data"])
        return orig(*args, **kwargs)
    return inner


_installed = False


def install():
    """Collega la traduzione ai componenti di Streamlit (una sola volta per processo)."""
    global _installed
    if _installed:
        return
    _installed = True
    from streamlit.delta_generator import DeltaGenerator
    for name in _FIRST_TEXT:
        if hasattr(st, name):
            setattr(st, name, _wrap(name, getattr(st, name), False))
        if hasattr(DeltaGenerator, name):
            setattr(DeltaGenerator, name, _wrap(name, getattr(DeltaGenerator, name), True))
    for name in ("dataframe", "data_editor", "table"):
        if hasattr(st, name):
            setattr(st, name, _wrap_table(name, getattr(st, name), False))
        if hasattr(DeltaGenerator, name):
            setattr(DeltaGenerator, name, _wrap_table(name, getattr(DeltaGenerator, name), True))
    if hasattr(st, "plotly_chart"):
        st.plotly_chart = _wrap_plotly(st.plotly_chart, False)
    # PDF: i testi disegnati da matplotlib passano dalla traduzione (nessun effetto in italiano)
    import textwrap
    from matplotlib.text import Text
    _o_set, _o_wrap, _o_fill = Text.set_text, textwrap.wrap, textwrap.fill
    Text.set_text = lambda self, t: _o_set(self, tr(t) if isinstance(t, str) else t)
    textwrap.wrap = lambda text, *a, **k: _o_wrap(tr(text), *a, **k)
    textwrap.fill = lambda text, *a, **k: _o_fill(tr(text), *a, **k)
    if hasattr(DeltaGenerator, "plotly_chart"):
        DeltaGenerator.plotly_chart = _wrap_plotly(DeltaGenerator.plotly_chart, True)
    # tabelle: etichette di colonna
    for cname in _COL_CLASSES:
        orig = getattr(st.column_config, cname, None)
        if orig is None:
            continue

        def make(o):
            @functools.wraps(o)
            def col(*args, **kwargs):
                if get_lang() == "en":
                    args = list(args)
                    if args and isinstance(args[0], str):
                        args[0] = tr(args[0])
                    for k in ("label", "help"):
                        if isinstance(kwargs.get(k), str):
                            kwargs[k] = tr(kwargs[k])
                return o(*args, **kwargs)
            return col
        setattr(st.column_config, cname, make(orig))

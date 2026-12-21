"""Calcoli: motore di simulazione (backtest, Monte Carlo, tasse), stress test, metriche, storico, registro, ribilanciamento, avvisi."""
from statistics import NormalDist
import numpy as np
import pandas as pd
import streamlit as st
from lab.formatting import _it, fmt_num


def base100(returns):
    """Serie base 100 che parte da 100 il giorno prima del primo rendimento."""
    cum = (1 + returns).cumprod() * 100
    start = pd.Series([100.0], index=[returns.index[0] - pd.Timedelta(days=1)])
    return pd.concat([start, cum])

TAX_CLASS_LABELS = {"ORD": "Ordinario 26%", "ETF": "ETF 26% (senza compensazione)", "GOV": "Titolo di Stato 12,5%"}

ASSET_CLASSES = ["Azionario", "Obbligazionario", "Materie prime", "Monetario/Altro"]

# ---------- Valuta ----------
def normalize_currency(c):
    """('GBp' → ('GBP', 0.01)): Yahoo quota in pence alcuni titoli di Londra."""
    if not c:
        return None, 1.0
    c = str(c)
    if c in ("GBp", "GBX"):
        return "GBP", 0.01
    if c == "ZAc":
        return "ZAR", 0.01
    if c == "ILA":
        return "ILS", 0.01
    return c.upper(), 1.0

def convert_prices_to_base(prices, ccy_map, fx_df, base):
    """Converte i prezzi di ogni titolo nella valuta del portafoglio. ccy_map: {ticker: (valuta, scala)}.
    fx_df ha colonne tipo 'EURUSD=X' (unità di USD per 1 EUR). Restituisce (prezzi, non_convertiti)."""
    out = prices.copy()
    missing = []
    for t in prices.columns:
        ccy, scale = ccy_map.get(t, (None, 1.0))
        p = prices[t] * scale
        if ccy is None:
            missing.append(t)
        elif ccy != base:
            col = f"{base}{ccy}=X"
            if fx_df is not None and col in fx_df.columns and fx_df[col].notna().any():
                fx = fx_df[col].reindex(prices.index.union(fx_df.index)).ffill().reindex(prices.index).bfill()
                p = p / fx
            else:
                missing.append(t)
        out[t] = p
    return out, missing

def hedge_returns(R_loc, foreign_mask, carry_annual, td=252):
    """Rendimenti con copertura del cambio: si elimina l'effetto FX e si paga il costo di copertura (carry)."""
    R = np.array(R_loc, dtype=float, copy=True)
    daily = carry_annual / td
    R[:, foreign_mask] = (1.0 + R[:, foreign_mask]) * (1.0 - daily) - 1.0
    return R

# ---------- Classi fiscali e pesi ----------
def tax_vectors(regime, tax_classes, ordinary=0.26, gov=0.125):
    """Aliquote per titolo e maschera dei titoli le cui minusvalenze compensano le plusvalenze.
    Regola ETF: nel regime amministrato le plusvalenze degli ETF sono redditi di capitale, quindi non si compensano."""
    rates = np.array([gov if c == "GOV" else ordinary for c in tax_classes], dtype=float)
    comp = np.array([(c != "ETF") or regime == "ITALY_COMPENSABILE" for c in tax_classes], dtype=bool)
    if regime == "GROSS_NO_TAX":
        rates[:] = 0.0
    return rates, comp

def cap_weights(w, cap):
    """Porta al massimo 'cap' il peso di ogni titolo ridistribuendo l'eccedenza sugli altri (iterativo)."""
    w = np.asarray(w, dtype=float).copy()
    if cap >= 1.0 or len(w) * cap < 1.0 - 1e-9:
        return w
    for _ in range(50):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        room = ~over & (w < cap - 1e-12)
        if not room.any():
            break
        w[room] += excess * w[room] / w[room].sum()
    return w / w.sum()

# ---------- Imposte ----------
def _tax_on_gains(gains, pools, rates, comp, y):
    """Imposta su plusvalenze/minusvalenze REALIZZATE (una riga per percorso, una colonna per titolo).
    Titoli 'comp': le minusvalenze finiscono nello zainetto (un secchio per anno, valido 4 anni) e compensano
    le plusvalenze successive, dalle più vecchie. Titoli non 'comp' (ETF): plusvalenza tassata intera, minusvalenza persa.
    Restituisce (imposta, nuovi secchi)."""
    g_c = gains * comp[None, :]
    total_c = g_c.sum(axis=1)
    pos_c = np.maximum(g_c, 0.0)
    pos_sum = pos_c.sum(axis=1)
    mean_rate = float(rates[comp].mean()) if comp.any() else 0.0
    eff = np.where(pos_sum > 1e-12, (pos_c * rates[None, :]).sum(axis=1) / np.maximum(pos_sum, 1e-12), mean_rate)
    gain_net = np.maximum(total_c, 0.0)
    offset = np.minimum(pools.sum(axis=1), gain_net)
    cum = np.cumsum(pools, axis=1)
    consumed = np.clip(offset[:, None] - (cum - pools), 0.0, pools)
    new_pools = pools - consumed
    new_pools[:, y] += np.maximum(-total_c, 0.0)
    tax = (gain_net - offset) * eff
    if (~comp).any():
        tax = tax + (np.maximum(gains[:, ~comp], 0.0) * rates[~comp][None, :]).sum(axis=1)
    return tax, new_pools

def _withdraw(hold, basis, pools, d, rates, comp, y, cost_rate, w, cash_first):
    """Prelievo di d NETTO (contanti che arrivano all'investitore): si vende più di d per coprire imposta e costi
    (si risolve per iterazioni). Con cash_first si vendono prima i titoli sopra il peso target (meno tasse inutili),
    altrimenti pro-rata. Se il portafoglio non basta si vende tutto."""
    V = hold.sum(axis=1)
    gain_i = hold - basis
    Vs = np.maximum(V, 1e-12)

    def sale_fraction(G):
        G = np.minimum(G, V)
        if cash_first:
            over = np.maximum(hold - (V - G)[:, None] * w[None, :], 0.0)
            over_sum = over.sum(axis=1)
            take_over = np.minimum(G, over_sum)
            share_over = np.where(over_sum[:, None] > 1e-12, over / np.maximum(over_sum[:, None], 1e-12), 0.0)
            rest = G - take_over
            pro = hold / Vs[:, None]
            amount = share_over * take_over[:, None] + pro * rest[:, None]
            return np.where(hold > 1e-12, np.minimum(amount / np.maximum(hold, 1e-12), 1.0), 0.0)
        return np.repeat((G / Vs)[:, None], hold.shape[1], axis=1)

    G = np.full(V.shape, d / (1.0 - cost_rate))
    for _ in range(12):
        tax, _p = _tax_on_gains(sale_fraction(G) * gain_i, pools, rates, comp, y)
        G = (d + tax) / (1.0 - cost_rate)
    f = sale_fraction(G)
    f = np.where(V[:, None] <= 1e-12, 0.0, f)
    tax, new_pools = _tax_on_gains(f * gain_i, pools, rates, comp, y)
    sold = (f * hold).sum(axis=1)
    cost = cost_rate * sold
    net = sold - tax - cost
    return hold * (1 - f), basis * (1 - f), new_pools, tax, cost, net

def _rebalance(hold, basis, pools, w, rates, comp, y, cost_rate):
    """Riporta i pesi al target vendendo gli eccessi (si realizzano plusvalenze → imposta) e comprando il resto;
    imposta e costi sono pagati con il ricavato delle vendite."""
    V = hold.sum(axis=1)
    diff = V[:, None] * w[None, :] - hold
    sells = np.maximum(-diff, 0.0)
    buys = np.maximum(diff, 0.0)
    S_tot = sells.sum(axis=1)
    frac = np.where(hold > 1e-12, sells / np.maximum(hold, 1e-12), 0.0)
    tax, new_pools = _tax_on_gains(frac * (hold - basis), pools, rates, comp, y)
    cost = cost_rate * 2.0 * S_tot
    pay = tax + cost
    k = np.where(pay > S_tot, S_tot / np.maximum(pay, 1e-12), 1.0)   # non si può pagare più di quanto si incassa
    tax, cost = tax * k, cost * k
    scale = np.where(S_tot > 1e-12, np.maximum(S_tot - tax - cost, 0.0) / np.maximum(S_tot, 1e-12), 0.0)
    return hold - sells + buys * scale[:, None], basis * (1 - frac) + buys * scale[:, None], new_pools, tax, cost

def run_engine(ret_fn, S, P, w, rates, comp, initial, flows, reb, bollo, year_idx, cost_rate=0.0, bollo_rate=0.0,
               div_drag=None, cash_first=True, reb_threshold=None, loss_years=4, div_net=None):
    """Simula P percorsi su S passi. ret_fn(t) → rendimenti semplici del passo t, forma (P, n).
    flows[t]: flusso NETTO esterno a inizio passo (+ versamento, − prelievo netto desiderato).
    reb[t]: ribilanciare a inizio passo; reb_threshold: ribilancia anche quando un peso si scosta oltre la soglia.
    bollo[t]: frazione d'anno (0 = niente) addebitata a fine passo per bollo e imposta sui dividendi
    (div_drag = rendimento da dividendo × aliquota; div_net = rendimento × (1 − aliquota), cioè il dividendo netto
    reinvestito, che aumenta il costo fiscale e così non viene tassato una seconda volta come plusvalenza).
    cash_first: versamenti ai titoli sotto-pesati e prelievi dai sopra-pesati."""
    w = np.asarray(w, dtype=float)
    rates = np.asarray(rates, dtype=float)
    comp = np.asarray(comp, dtype=bool)
    n = len(w)
    div_drag = np.zeros(n) if div_drag is None else np.asarray(div_drag, dtype=float)
    div_net = np.zeros(n) if div_net is None else np.asarray(div_net, dtype=float)
    Y = int(np.max(year_idx)) + 1
    c0 = initial * cost_rate
    hold = np.tile((initial - c0) * w, (P, 1))
    basis = hold.copy()
    pools = np.zeros((P, Y))
    taxes, costs, bollo_paid, div_paid = np.zeros(P), np.full(P, c0), np.zeros(P), np.zeros(P)
    expired = np.zeros(P)
    V = np.empty((S + 1, P))
    V[0] = hold.sum(axis=1)
    twr = np.empty((S, P))
    ext_rec = np.zeros((S, P))
    tax_inc = np.zeros((S, P))
    ruin = np.zeros(P, dtype=bool)
    idx, peak, mdd = np.ones(P), np.ones(P), np.zeros(P)
    for t in range(S):
        y = int(year_idx[t])
        if t > 0 and y != year_idx[t - 1] and y - loss_years > 0:
            old = pools[:, : y - loss_years]
            expired += old.sum(axis=1)
            pools[:, : y - loss_years] = 0.0
        V0 = hold.sum(axis=1)
        ext = np.zeros(P)
        inc = np.zeros(P)
        f = float(flows[t])
        if f > 0:
            c_net = f * (1.0 - cost_rate)
            costs += f * cost_rate
            if cash_first:
                deficit = np.maximum((V0 + c_net)[:, None] * w[None, :] - hold, 0.0)
                ds = deficit.sum(axis=1)
                alloc = np.where(ds[:, None] > 1e-12, c_net * deficit / np.maximum(ds[:, None], 1e-12), c_net * w[None, :])
            else:
                alloc = np.tile(c_net * w, (P, 1))
            hold = hold + alloc
            basis = basis + alloc
            ext = np.full(P, f)
        elif f < 0:
            hold, basis, pools, tax, cost, net = _withdraw(hold, basis, pools, -f, rates, comp, y, cost_rate, w, cash_first)
            taxes += tax
            costs += cost
            inc += tax
            ext = -net
            ruin |= net < (-f - 1e-6)
        do_reb = bool(reb[t])
        if do_reb or reb_threshold is not None:
            Vc = hold.sum(axis=1)
            if do_reb:
                mask = np.ones(P, dtype=bool)
            else:
                drift = np.abs(hold / np.maximum(Vc, 1e-12)[:, None] - w[None, :]).max(axis=1)
                mask = drift > reb_threshold
            if mask.any():
                nh, nb, npl, tax, cost = _rebalance(hold, basis, pools, w, rates, comp, y, cost_rate)
                hold = np.where(mask[:, None], nh, hold)
                basis = np.where(mask[:, None], nb, basis)
                pools = np.where(mask[:, None], npl, pools)
                tax = np.where(mask, tax, 0.0)
                cost = np.where(mask, cost, 0.0)
                taxes += tax
                costs += cost
                inc += tax
        hold = hold * (1.0 + ret_fn(t))
        Vend = hold.sum(axis=1)
        frac_y = float(bollo[t])
        if frac_y > 0:
            if div_drag.any():
                dt_ = hold * div_drag[None, :] * frac_y
                basis = basis + hold * div_net[None, :] * frac_y
                hold = hold - dt_
                div_paid += dt_.sum(axis=1)
                inc += dt_.sum(axis=1)
                Vend = hold.sum(axis=1)
            if bollo_rate > 0:
                b = bollo_rate * frac_y * Vend
                sc = np.where(Vend > 1e-12, 1.0 - b / np.maximum(Vend, 1e-12), 1.0)
                hold = hold * sc[:, None]
                basis = basis * sc[:, None]
                bollo_paid += b
                inc += b
                Vend = hold.sum(axis=1)
        denom = V0 + ext
        r = np.where(denom > 1e-12, Vend / np.maximum(denom, 1e-12) - 1.0, 0.0)
        twr[t] = r
        ext_rec[t] = ext
        tax_inc[t] = inc
        idx = idx * (1.0 + r)
        peak = np.maximum(peak, idx)
        mdd = np.minimum(mdd, idx / peak - 1.0)
        V[t + 1] = Vend
    latent, _ = _tax_on_gains(hold - basis, pools, rates, comp, int(Y - 1))
    return {"V": V, "twr": twr, "ext": ext_rec, "tax_inc": tax_inc, "taxes": taxes, "costs": costs, "bollo": bollo_paid,
            "div_tax": div_paid, "latent": latent, "final": V[-1], "final_net": V[-1] - latent, "mdd": mdd, "ruin": ruin,
            "initial": initial, "pool_left": pools.sum(axis=1), "pool_expired": expired}

# ---------- Programmazione dei flussi ----------
def build_daily_schedule(index, flow_mode, monthly_amount, indexation, inflation, reb_mode):
    """Flussi mensili (primo giorno di borsa di ogni mese), ribilanciamenti e addebiti annuali su base giornaliera.
    flow_mode: 'NONE' | 'ACCUMULATION' | 'WITHDRAWAL'. reb_mode: 'QUARTERLY' | 'ANNUAL' | 'THRESHOLD_5' | 'NONE'."""
    T = len(index)
    yrs = index.year.values
    mon = index.month.values
    month_key = yrs * 12 + mon
    new_month = np.r_[False, month_key[1:] != month_key[:-1]]
    flows = np.zeros(T)
    if flow_mode != "NONE" and monthly_amount > 0:
        elapsed = np.floor((index - index[0]).days.values / 365.25)
        factor = (1.0 + inflation) ** elapsed if indexation else np.ones(T)
        sign = 1.0 if flow_mode == "ACCUMULATION" else -1.0
        flows[new_month] = sign * monthly_amount * factor[new_month]
    if reb_mode == "QUARTERLY":
        qk = yrs * 4 + (mon - 1) // 3
        reb = np.r_[False, qk[1:] != qk[:-1]]
    elif reb_mode == "ANNUAL":
        reb = np.r_[False, yrs[1:] != yrs[:-1]]
    else:
        reb = np.zeros(T, dtype=bool)
    # Addebito a fine di ogni anno solare (anche l'ultimo, parziale), in proporzione ai giorni di borsa coperti
    bollo = np.zeros(T)
    for y_ in np.unique(yrs):
        pos_ = np.nonzero(yrs == y_)[0]
        bollo[pos_[-1]] = min(len(pos_) / 252.0, 1.0)
    year_idx = yrs - yrs[0]
    return flows, reb, bollo, year_idx

# ---------- Metriche ----------
def xirr(days, amounts):
    """Tasso annuo che azzera il valore dei flussi (giorni dall'inizio, importi con segno)."""
    days = np.asarray(days, dtype=float)
    amounts = np.asarray(amounts, dtype=float)
    if not (np.any(amounts > 0) and np.any(amounts < 0)):
        return np.nan
    f = lambda r: float(np.sum(amounts / (1.0 + r) ** (days / 365.0)))
    lo, hi = -0.99, 10.0
    if f(lo) * f(hi) > 0:
        return np.nan
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(lo) * f(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2

def sharpe_daily(r, rf=0.02, td=252):
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 3 or r.std(ddof=1) == 0:
        return np.nan
    return float((r.mean() * td - rf) / (r.std(ddof=1) * np.sqrt(td)))

def deflated_sharpe(r, n_trials, rf=0.02, td=252):
    """Deflated Sharpe Ratio (Bailey & López de Prado): probabilità che lo Sharpe osservato sia davvero positivo
    una volta corretto per il numero di strategie provate (N) e per asimmetria e code della serie. Si assume che la
    dispersione degli Sharpe delle prove coincida con l'errore standard dello stimatore."""
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    T = len(r)
    if T < 30 or r.std(ddof=1) == 0:
        return np.nan
    nd = NormalDist()
    sr = (r.mean() - rf / td) / r.std(ddof=1)               # Sharpe giornaliero
    z = (r - r.mean()) / r.std(ddof=1)
    g3, g4 = float((z ** 3).mean()), float((z ** 4).mean())
    se = np.sqrt(max(1.0 - g3 * sr + (g4 - 1.0) / 4.0 * sr ** 2, 1e-12) / (T - 1))
    N = max(int(n_trials), 1)
    if N > 1:
        eg = 0.5772156649
        sr0 = se * ((1 - eg) * nd.inv_cdf(1 - 1.0 / N) + eg * nd.inv_cdf(1 - 1.0 / (N * np.e)))
    else:
        sr0 = 0.0
    return float(nd.cdf((sr - sr0) / se))

def drawdown_series(values):
    v = np.asarray(values, dtype=float)
    # il massimo parte dal capitale iniziale (indice 1): anche una perdita il primo giorno è drawdown
    return v / np.maximum(np.maximum.accumulate(v), 1.0) - 1.0

# ---------- Backtest: suite di 5 simulazioni per separare gli effetti ----------
def run_backtest_suite(R_loc, R_base, w, rates, comp, initial, flows, reb, bollo, year_idx, cost_rate, bollo_rate,
                       div_drag, cash_first=True, thr=None, div_net=None):
    """Stessa strategia, stessi flussi, stessi ribilanciamenti, aggiungendo un effetto alla volta:
    A = valuta locale senza attriti (il backtest «ingenuo»); B = + cambio; C = + costi; D = + imposte su
    plusvalenze e dividendi (con imposta latente); E = + bollo (risultato netto reale).
    Le differenze tra una simulazione e la successiva misurano il peso di ciascun effetto."""
    S, n = R_base.shape
    zeros = np.zeros(n)

    def run(R, costs=False, taxes=False, bollo_on=False):
        return run_engine(lambda t: R[t][None, :], S, 1, w, rates if taxes else zeros, comp, initial, flows, reb, bollo, year_idx,
                          cost_rate if costs else 0.0, bollo_rate if bollo_on else 0.0, div_drag if taxes else None, cash_first, thr,
                          div_net=div_net if taxes else None)

    return {"A": run(R_loc), "B": run(R_base), "C": run(R_base, True), "D": run(R_base, True, True), "E": run(R_base, True, True, True)}

def backtest_metrics(suite, dates, split_ratio, n_trials, inflation, rf=0.02, td=252):
    A, B, C, D, E = (suite[k] for k in "ABCDE")
    S = E["twr"].shape[0]
    r_net, r_gross = E["twr"][:, 0], A["twr"][:, 0]
    invested = float(E["initial"] + E["ext"].sum())
    final_liq = float(E["final_net"][0])
    days = (dates - dates[0]).days.values.astype(float)
    cf_days, cf_amt = [0.0], [-float(E["initial"])]
    for t in np.nonzero(E["ext"][:, 0])[0]:
        cf_days.append(days[t])
        cf_amt.append(-float(E["ext"][t, 0]))
    cf_days.append(days[-1])
    cf_amt.append(final_liq)
    k = int(S * split_ratio)
    sh_is, sh_oos = sharpe_daily(r_net[:k], rf, td), sharpe_daily(r_net[k:], rf, td)
    decay = (sh_is - sh_oos) / abs(sh_is) * 100 if np.isfinite(sh_is) and np.isfinite(sh_oos) and abs(sh_is) > 1e-9 else np.nan
    return {
        "twrr_net": float(np.prod(1 + r_net) ** (td / S) - 1), "twrr_gross": float(np.prod(1 + r_gross) ** (td / S) - 1),
        "xirr_net": xirr(cf_days, cf_amt), "invested": invested, "final_net": float(E["final"][0]), "final_liq": final_liq,
        "sharpe_is": sh_is, "sharpe_oos": sh_oos, "decay": decay, "dsr": deflated_sharpe(r_net, n_trials, rf, td),
        "local_value": float(A["final_net"][0] - invested), "fx_value": float(B["final_net"][0] - A["final_net"][0]),
        "costs_value": float(C["final_net"][0] - B["final_net"][0]), "tax_value": float(D["final_net"][0] - C["final_net"][0]),
        "bollo_value": float(E["final_net"][0] - D["final_net"][0]),
        "tax_paid": float(E["taxes"][0] + E["div_tax"][0] + E["bollo"][0]), "bollo_paid": float(E["bollo"][0]),
        "latent": float(E["latent"][0]), "costs_paid": float(E["costs"][0]),
        "pool_left": float(E["pool_left"][0]), "pool_expired": float(E["pool_expired"][0]),
        "mdd_net": float(E["mdd"][0]), "mdd_naive": float(A["mdd"][0]), "split": k,
    }

def backtest_yearly(suite, dates, split_k):
    A, B, E = suite["A"], suite["B"], suite["E"]
    yrs = dates.year.values
    rows = []
    for y in sorted(set(yrs)):
        m = yrs == y
        net = float(np.prod(1 + E["twr"][m, 0]) - 1)
        gross = float(np.prod(1 + A["twr"][m, 0]) - 1)
        fx = float(np.prod(1 + B["twr"][m, 0]) / np.prod(1 + A["twr"][m, 0]) - 1)
        rows.append({"Anno": int(y), "Finestra": "Out-of-sample" if np.nonzero(m)[0][0] >= split_k else "In-sample",
                     "Lordo ingenuo": gross * 100, "Netto reale": net * 100, "Contributo cambio": fx * 100,
                     "Flussi netti": float(E["ext"][m, 0].sum()), "Imposte e bollo": float(E["tax_inc"][m, 0].sum())})
    return pd.DataFrame(rows)

# ---------- Stress test multi-fattore ----------
STRESS_SCENARIOS = [
    {"id": "2008_gfc", "name": "2008 · Crisi finanziaria", "period": "Ott 2007 – Mar 2009",
     "description": "Crollo dei mercati azionari, tassi in forte calo (fuga verso i titoli di Stato), dollaro che si rafforza, materie prime in caduta. Valori stilizzati, non misure esatte.",
     "equity": -0.45, "rate_bps": -150, "fx_usd": 0.10, "commodity": -0.40, "inflation": -0.01, "months": 17, "corr": 0.85},
    {"id": "2020_covid", "name": "2020 · Crollo COVID-19", "period": "Feb – Mar 2020",
     "description": "Caduta rapidissima delle azioni, tassi giù, dollaro forte nel panico, petrolio e materie prime in calo.",
     "equity": -0.34, "rate_bps": -60, "fx_usd": 0.04, "commodity": -0.25, "inflation": 0.0, "months": 2, "corr": 0.90},
    {"id": "2022_inflation_rates", "name": "2022 · Inflazione e rialzo dei tassi", "period": "Gen – Ott 2022",
     "description": "Azioni e obbligazioni scendono insieme: i tassi salgono rapidamente, il dollaro si rafforza e le materie prime energetiche rincarano.",
     "equity": -0.25, "rate_bps": 250, "fx_usd": 0.12, "commodity": 0.20, "inflation": 0.06, "months": 10, "corr": 0.80},
    {"id": "2011_euro_debt", "name": "2011 · Crisi del debito sovrano euro", "period": "Lug – Ott 2011",
     "description": "Tensioni sul debito dei Paesi periferici: azioni giù, tassi dei titoli sicuri in calo, dollaro e franco forti.",
     "equity": -0.27, "rate_bps": -50, "fx_usd": 0.08, "commodity": -0.15, "inflation": 0.0, "months": 6, "corr": 0.80},
    {"id": "stagflation", "name": "Stagflazione (ipotetico)", "period": "24 mesi",
     "description": "Scenario ipotetico in stile anni Settanta: inflazione alta, tassi molto più alti, azioni deboli, materie prime in forte rialzo.",
     "equity": -0.35, "rate_bps": 400, "fx_usd": -0.05, "commodity": 0.40, "inflation": 0.08, "months": 24, "corr": 0.75},
]

def default_asset_class(category):
    c = (category or "").lower()
    if "obblig" in c or "bond" in c:
        return "Obbligazionario"
    if "oro" in c or "materie" in c or "commodit" in c:
        return "Materie prime"
    if "monet" in c or "money" in c or "liquid" in c:
        return "Monetario/Altro"
    return "Azionario"

def run_stress_scenario(sc, pos, base, hedged, carry, flow_mode, monthly, indexation, cost_rate, bollo_rate, regime, recovery_ret=0.06):
    """pos: DataFrame con ticker, value, basis, ccy, klass, beta, duration, tax_class.
    Shock per classe: azionario = ritorno di mercato × (beta·(1−c) + c), dove c è l'aumento di correlazione in crisi
    (tutti i titoli rischiosi si avvicinano al movimento del mercato); obbligazionario = −duration × Δtassi;
    materie prime = shock delle materie prime. Cambio: i titoli in dollari si muovono come il dollaro, le altre valute
    estere del 50% (semplificazione). Percorso lineare fino al punto più basso."""
    D = max(int(sc["months"]), 1)
    n = len(pos)
    vals = pos["value"].values.astype(float)
    basis = pos["basis"].values.astype(float)
    ccy = pos["ccy"].tolist()
    local = np.zeros(n)
    for i in range(n):
        k = pos["klass"].iloc[i]
        if k == "Azionario":
            local[i] = sc["equity"] * (pos["beta"].iloc[i] * (1 - sc["corr"]) + sc["corr"])
        elif k == "Obbligazionario":
            local[i] = -pos["duration"].iloc[i] * sc["rate_bps"] / 1e4
        elif k == "Materie prime":
            local[i] = sc["commodity"]
    local = np.clip(local, -0.95, 3.0)
    fx = np.zeros(n)
    foreign = np.array([bool(c) and c != base for c in ccy])
    for i in range(n):
        if foreign[i]:
            if base == "USD":
                fx[i] = 1.0 / (1.0 + sc["fx_usd"]) - 1.0
            elif ccy[i] == "USD":
                fx[i] = sc["fx_usd"]
            else:
                fx[i] = 0.5 * sc["fx_usd"]
    fx_hedge = np.where(foreign, -carry * D / 12.0, 0.0)
    fx_sel = fx_hedge if hedged else fx
    rates, comp = tax_vectors(regime, pos["tax_class"].tolist())
    V0 = float(vals.sum())
    w = vals / V0
    sign = 1.0 if flow_mode == "ACCUMULATION" else (-1.0 if flow_mode == "WITHDRAWAL" else 0.0)

    def timeline(fx_vec, with_flows):
        units = vals.copy()
        sold_units = np.zeros(n)
        realized = np.zeros(n)   # plus/minusvalenze al prezzo del mese in cui si vende
        unit_basis = np.where(vals > 0, basis / np.maximum(vals, 1e-12), 1.0)
        path = [float(vals.sum())]
        flow_total = 0.0
        traded = 0.0
        for m in range(1, D + 1):
            s = m / D
            price = (1 + local * s) * (1 + fx_vec * s)
            if with_flows and sign != 0.0 and monthly > 0:
                amt = monthly * (1 + sc["inflation"] * s if indexation else 1.0)
                if sign > 0:
                    units = units + amt * (1 - cost_rate) * w / price
                else:
                    tot = float((units * price).sum())
                    take = min(amt, tot)
                    f = take / tot if tot > 0 else 0.0
                    sold_units += units * f
                    realized += units * f * (price - unit_basis)
                    units = units * (1 - f)
                    amt = take   # non si può prelevare più di quanto resta
                flow_total += sign * amt
                traded += amt
            path.append(float((units * price).sum()))
        price_end = (1 + local) * (1 + fx_vec)
        return path, units, sold_units, price_end, flow_total, traded, realized

    path_real, units_r, sold_r, price_end, flow_total, traded, realized = timeline(fx_sel, True)
    path_noflow = timeline(fx, False)[0]
    path_hedged = timeline(fx_hedge, True)[0]
    V_end_local = float((vals * (1 + local)).sum())
    V_end_noflow = timeline(fx_sel, False)[0][-1]   # stessa copertura del percorso reale
    V_end_flow = path_real[-1]
    # sui versamenti il costo di transazione è già scalato dalle quote acquistate: si aggiunge solo sulle vendite
    bollo_costs = bollo_rate * V0 * D / 12.0 * (0.0 if regime == "GROSS_NO_TAX" else 1.0) + (cost_rate * traded if sign < 0 else 0.0)
    # imposta realizzata dalle vendite forzate (prelievi): plusvalenza/minusvalenza rispetto al costo fiscale
    tax_impact, realized_shield = 0.0, 0.0
    if sold_r.sum() > 0:
        gc = float((realized * comp).sum())
        eff = float(rates[comp].mean()) if comp.any() else 0.0
        tax_impact = -eff * max(gc, 0.0)
        # una minusvalenza realizzata non è denaro incassato: è un credito fiscale potenziale
        realized_shield = eff * max(-gc, 0.0)
        if (~comp).any():
            tax_impact -= float((np.maximum(realized[~comp], 0) * rates[~comp]).sum())
    net_end = V_end_flow - bollo_costs + tax_impact
    cap_base = V0 + flow_total
    value_after = units_r * price_end
    basis_left = basis * np.where(vals > 0, np.maximum(vals - sold_r, 0.0) / np.maximum(vals, 1e-12), 0.0)
    if sign > 0:
        basis_left = basis + np.maximum(units_r - vals, 0.0)
    shield = np.where(comp, rates * np.maximum(basis_left - value_after, 0.0), 0.0)
    loss_pct = 1.0 - net_end / cap_base if cap_base > 0 else 0.0
    recovery = int(np.ceil(12.0 * np.log(cap_base / net_end) / np.log(1.0 + recovery_ret))) if net_end > 0 and net_end < cap_base else 0
    return {
        "initial": V0, "net_end": net_end, "net_pct": net_end / cap_base - 1.0 if cap_base > 0 else 0.0,
        "naive_pct": V_end_local / V0 - 1.0, "gross_local_value": V_end_local - V0,
        "fx_value": V_end_noflow - V_end_local, "flow_value": V_end_flow - V_end_noflow, "bollo_costs": bollo_costs,
        "tax_impact": tax_impact, "realized_shield": realized_shield, "recovery_months": recovery, "flow_total": flow_total, "loss_pct": loss_pct,
        "timeline": {"month": list(range(D + 1)), "real": path_real, "noflow": path_noflow, "hedged": path_hedged},
        "assets": pd.DataFrame({
            "Ticker": pos["ticker"].values, "Valuta": ccy, "Regime": [TAX_CLASS_LABELS[c] for c in pos["tax_class"]],
            "Iniziale": vals, "Shock locale": local * 100, "Effetto cambio": fx_sel * 100,
            "Finale netto": units_r * price_end, "Scudo fiscale potenziale": shield}),
    }

# ---------- Monte Carlo ----------
@st.cache_data(show_spinner=False)
def run_monte_carlo(R, w, mu_ann, method, block_months, horizon_years, n_paths, seed, param_unc, hist_years, port_vol,
                    initial, flow_mode, monthly, indexation, inflation, reb_mode, rates, comp, div_drag, cost_rate, bollo_rate,
                    cash_first, td=252, div_net=None):
    """Monte Carlo mensile sul portafoglio, con flussi, tasse, costi e valuta (già nei rendimenti R, che sono giornalieri
    dei singoli titoli nella valuta del portafoglio). Metodi: 'BLOCK_BOOTSTRAP' (blocchi di mesi reali, che conservano
    correlazioni, crisi e cambio), 'STUDENT_T_FAT_TAIL' (code spesse, ν=5), 'GAUSSIAN_NAIVE'.
    La media di ogni titolo (mu_ann) è scelta dall'utente, non quella storica pura; con param_unc ogni percorso estrae
    uno scarto comune dalla media (errore standard = volatilità / radice degli anni di storico). Con lo stesso seme le
    estrazioni casuali sono identiche tra le varianti (netto, lordo ingenuo, valuta locale): le differenze sono solo
    effetto di tasse, costi e cambio."""
    R = np.asarray(R, dtype=float)
    w = np.asarray(w, dtype=float)
    mu_ann = np.asarray(mu_ann, dtype=float)
    T, n = R.shape
    S = int(round(horizon_years * 12))
    rng = np.random.default_rng(seed)
    se_ann = port_vol / np.sqrt(max(hist_years, 1.0))
    shift = rng.normal(0.0, se_ann, size=(n_paths, 1)) * 21.0 / td if param_unc else np.zeros((n_paths, 1))
    target_m = (mu_ann * 21.0 / td)[None, :]
    if method == "BLOCK_BOOTSTRAP":
        Lg = np.log1p(R)
        Lc = np.vstack([Lg, Lg[:20]])
        cs = np.vstack([np.zeros((1, n)), np.cumsum(Lc, axis=0)])
        M = np.expm1(cs[21:21 + T] - cs[:T])
        mbar = M.mean(axis=0)[None, :]
        state = {"cur": None}
        K = max(int(block_months), 1)

        def ret_fn(t):
            if t % K == 0 or state["cur"] is None:
                state["cur"] = rng.integers(0, T, size=n_paths)
            else:
                state["cur"] = (state["cur"] + 21) % T
            return np.clip(M[state["cur"]] - mbar + target_m + shift, -0.99, None)
    else:
        cov_m = np.cov(R.T).reshape(n, n) * 21.0
        Lm = np.linalg.cholesky(cov_m + np.eye(n) * 1e-12)
        nu = 5.0

        def ret_fn(t):
            z = rng.standard_normal((n_paths, n)) @ Lm.T
            if method == "STUDENT_T_FAT_TAIL":
                z = z * np.sqrt((nu - 2.0) / rng.chisquare(nu, size=(n_paths, 1)))
            return np.clip(target_m + shift + z, -0.99, None)

    steps = np.arange(S)
    flows = np.zeros(S)
    if flow_mode != "NONE" and monthly > 0:
        fac = (1.0 + inflation) ** (steps // 12) if indexation else np.ones(S)
        flows[steps > 0] = (1.0 if flow_mode == "ACCUMULATION" else -1.0) * monthly * fac[steps > 0]
    if reb_mode == "QUARTERLY":
        reb = (steps > 0) & (steps % 3 == 0)
    elif reb_mode == "ANNUAL":
        reb = (steps > 0) & (steps % 12 == 0)
    else:
        reb = np.zeros(S, dtype=bool)
    thr = 0.05 if reb_mode == "THRESHOLD_5" else None
    bollo = (steps % 12 == 11)
    out = run_engine(ret_fn, S, n_paths, w, rates, comp, initial, flows, reb, bollo, steps // 12, cost_rate, bollo_rate,
                     div_drag, cash_first, thr, div_net=div_net)
    # versamenti/prelievi di ogni percorso espressi in potere d'acquisto di oggi
    deflator = (1.0 + inflation) ** (np.arange(S) / 12.0)
    ext_real = (out["ext"] / deflator[:, None]).sum(axis=0)
    return {"ext_real_sum": ext_real, "V": out["V"].astype(np.float32), "final": out["final"], "final_net": out["final_net"], "taxes": out["taxes"],
            "div_tax": out["div_tax"], "bollo": out["bollo"], "costs": out["costs"], "latent": out["latent"], "mdd": out["mdd"],
            "ruin": out["ruin"], "ext_sum": out["ext"].sum(axis=0), "flows": flows, "S": S}

STRESS_WINDOWS = [
    ("Crisi finanziaria 2008", "2007-10-09", "2009-03-09"),
    ("Fine 2018 (rialzo dei tassi)", "2018-09-20", "2018-12-24"),
    ("Crollo COVID-19", "2020-02-19", "2020-03-23"),
    ("Rialzo dei tassi 2022", "2022-01-03", "2022-10-12"),
]

def perf_stats(r, rf=0.02, td=252):
    """Statistiche di una serie di rendimenti giornalieri (Sharpe con media aritmetica, come nel resto dell'app)."""
    r = pd.Series(r).dropna()
    out = {"total": np.nan, "cagr": np.nan, "vol": np.nan, "sharpe": np.nan, "mdd": np.nan}
    if len(r) < 2:
        return out
    cum = (1 + r).cumprod()
    out["total"] = float(cum.iloc[-1] - 1)
    out["cagr"] = float(cum.iloc[-1] ** (td / len(r)) - 1) if cum.iloc[-1] > 0 else -1.0
    out["vol"] = float(r.std() * np.sqrt(td))
    out["sharpe"] = float((r.mean() * td - rf) / out["vol"]) if out["vol"] > 0 else np.nan
    out["mdd"] = float((cum / cum.cummax().clip(lower=1.0) - 1).min())
    return out

def max_sharpe_weights(train_df, rf=0.02, n=5000, seed=42, td=252):
    """Pesi a Sharpe massimo cercati a caso sul solo periodo di calibrazione: serve a MOSTRARE l'overfitting
    (confronto con la verifica), non a proporre pesi da usare."""
    mu = train_df.mean().values * td
    cov = train_df.cov().values * td
    rng = np.random.default_rng(seed)
    W = rng.dirichlet(np.ones(len(mu)), size=n)
    vols = np.sqrt(np.einsum("ij,jk,ik->i", W, cov, W))
    sh = np.where(vols > 0, (W @ mu - rf) / vols, -np.inf)
    return W[int(np.argmax(sh))]

def window_return(prices, start, end, tol_days=7):
    """Rendimento di un titolo tra due date; NaN se non ha prezzi vicino alle date."""
    s = prices.dropna()
    if s.empty:
        return np.nan
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    a, b = s.loc[start:], s.loc[:end]
    if a.empty or b.empty or (a.index[0] - start).days > tol_days or (end - b.index[-1]).days > tol_days or b.index[-1] <= a.index[0]:
        return np.nan
    return float(b.iloc[-1] / a.iloc[0] - 1)

def stress_window_portfolio(prices_df, weights, start, end):
    """Rendimento del portafoglio in una finestra storica con i pesi attuali; i titoli senza dati sono esclusi
    e i pesi degli altri riproporzionati. Restituisce (rendimento, copertura, rendimenti dei titoli)."""
    per_asset = {t: window_return(prices_df[t], start, end) for t in weights if t in prices_df.columns}
    avail = {t: r for t, r in per_asset.items() if not np.isnan(r)}
    cov_w = float(sum(weights[t] for t in avail))
    if cov_w <= 0:
        return np.nan, 0.0, per_asset
    return float(sum(weights[t] * r for t, r in avail.items()) / cov_w), cov_w, per_asset

def compute_daily_returns(prices):
    """Rendimenti giornalieri robusti a calendari di borsa diversi: i buchi isolati (festivi
    di una sola borsa) vengono riempiti con l'ultimo prezzo noto PRIMA del calcolo, così non
    si buttano via giorni validi degli altri asset. Restano esclusi solo i giorni precedenti
    al primo prezzo disponibile di ciascun asset."""
    p_ = prices.ffill()
    # Con asset quotati 7 giorni su 7 (cripto) i weekend creerebbero rendimenti nulli finti per gli altri
    # titoli e l'annualizzazione a 252 giorni sarebbe sbagliata: si tengono solo i giorni feriali
    # (il movimento del weekend confluisce nel rendimento del lunedì).
    if isinstance(p_.index, pd.DatetimeIndex):
        p_ = p_[p_.index.dayofweek < 5]
    return (p_ / p_.shift(1) - 1).dropna()

def upsert_snapshot(snaps, date, total, flow, positions=None):
    """Una sola istantanea per data: se esiste già viene sostituita."""
    iso = pd.Timestamp(date).date().isoformat()
    out = [x_ for x_ in snaps if x_["date"] != iso]
    out.append({"date": iso, "total": round(float(total), 2), "flow": round(float(flow), 2),
                "positions": {k_: round(float(v_), 2) for k_, v_ in (positions or {}).items()}})
    return sorted(out, key=lambda x_: x_["date"])

def history_metrics(snaps):
    """Rendimento 'time-weighted' dagli snapshot: il versamento di ogni periodo (flow) è assunto a fine periodo, quindi
    rendimento = (valore finale − versamento) / valore iniziale − 1. Così versamenti e prelievi non gonfiano né
    riducono il rendimento. Restituisce None se serve almeno uno snapshot."""
    if not snaps:
        return None
    d = pd.DataFrame(snaps).sort_values("date").reset_index(drop=True)
    dates = pd.to_datetime(d["date"])
    V = d["total"].astype(float).values
    F = d["flow"].astype(float).values.copy()
    F[0] = 0.0                      # il primo snapshot è il capitale di partenza
    n = len(V)
    r = np.zeros(n)
    for i in range(1, n):
        r[i] = (V[i] - F[i]) / V[i - 1] - 1.0 if V[i - 1] > 0 else 0.0
    idx = np.cumprod(1.0 + r)
    invested = V[0] + np.cumsum(F)
    market = np.r_[np.nan, V[1:] - V[:-1] - F[1:]]
    span = float((dates.iloc[-1] - dates.iloc[0]).days)
    xirr_v = np.nan
    if n >= 2 and span >= 1:
        days = np.r_[0.0, (dates.iloc[1:] - dates.iloc[0]).dt.days.values.astype(float), span]
        amounts = np.r_[-V[0], -F[1:], V[-1]]
        xirr_v = xirr(days, amounts)
    return {
        "dates": dates, "value": pd.Series(V, index=dates), "invested": pd.Series(invested, index=dates),
        "twr_index": pd.Series(idx * 100, index=dates), "flow": pd.Series(F, index=dates), "market": pd.Series(market, index=dates),
        "twr_total": float(idx[-1] - 1), "twr_ann": float(idx[-1] ** (365.25 / span) - 1) if span >= 90 and idx[-1] > 0 else np.nan,
        "xirr": xirr_v, "gain": float(V[-1] - invested[-1]), "net_flows": float(F.sum()), "span_days": span,
        "mdd": float((idx / np.maximum.accumulate(idx) - 1).min()), "n": n,
    }

def build_demo_history(prices, w, total_now, months=24, monthly=500.0):
    """Storico dimostrativo coerente con i prezzi reali: un versamento mensile ripartito sui pesi attuali, scalato in modo
    che l'ultimo snapshot coincida con il valore attuale del portafoglio dimostrativo."""
    p = prices.ffill().dropna()
    if len(p) < 60:
        return []
    last_of_month = p.groupby([p.index.year, p.index.month]).tail(1).index
    dts = list(last_of_month[-(months + 1):])
    if dts[-1] != p.index[-1]:
        dts.append(p.index[-1])
    w = np.asarray(w, dtype=float)
    units = 30000.0 * w / p.loc[dts[0]].values
    raw = [(dts[0], float((units * p.loc[dts[0]].values).sum()), 0.0, units * p.loc[dts[0]].values)]
    for dt_ in dts[1:]:
        px = p.loc[dt_].values
        units = units + monthly * w / px
        raw.append((dt_, float((units * px).sum()), monthly, units * px))
    scale = total_now / raw[-1][1]
    return [{"date": d_.date().isoformat(), "total": round(v_ * scale, 2), "flow": round(f_ * scale, 2),
             "positions": {t_: round(float(x_ * scale), 2) for t_, x_ in zip(prices.columns, pos_)}} for d_, v_, f_, pos_ in raw]

def ledger_positions(tx):
    """Costo medio ponderato (a scopo informativo, non fiscale), operazione per operazione in ordine cronologico.
    Acquisto: costo = quantità × prezzo + commissioni. Vendita: incasso = quantità × prezzo − commissioni; profitto realizzato =
    incasso − costo medio × quantità venduta. Una vendita oltre la quantità posseduta viene limitata e segnalata.
    → (posizioni aperte {ticker: dict}, vendite [dict], anomalie [str], flussi [(data, importo)], commissioni per ticker)"""
    pos, realized, anomalies, flows = {}, [], [], []
    for r_ in tx.itertuples(index=False):
        t, q, p, fee, dt_ = r_.Ticker, float(r_[3]), float(r_[4]), float(r_[5]), r_.Data
        st_ = pos.setdefault(t, {"qty": 0.0, "cost": 0.0, "open": None, "fees": 0.0})
        st_["fees"] += fee
        if r_.Tipo == "Acquisto":
            if st_["qty"] <= 1e-9:
                st_["open"] = dt_
            st_["qty"] += q
            st_["cost"] += q * p + fee
            flows.append((dt_, -(q * p + fee)))
        else:
            held = st_["qty"]
            sold = min(q, held)
            if q > held + 1e-9:
                anomalies.append(f"{dt_:%d/%m/%Y} · {t}: vendute {fmt_num(q, 4)} quote ma ne risultavano {fmt_num(held, 4)}. Conteggiata solo la parte posseduta.")
            if sold <= 0:
                continue
            avg = st_["cost"] / held
            fee_part = fee * sold / q
            proceeds = sold * p - fee_part
            realized.append({"Data": dt_, "Ticker": t, "Quantità": sold, "Incasso (€)": proceeds, "Costo (€)": avg * sold,
                             "Profitto realizzato (€)": proceeds - avg * sold})
            st_["qty"] -= sold
            st_["cost"] -= avg * sold
            flows.append((dt_, proceeds))
            if st_["qty"] <= 1e-9:
                st_["qty"], st_["cost"], st_["open"] = 0.0, 0.0, None
    return {t: v_ for t, v_ in pos.items() if v_["qty"] > 1e-9}, realized, anomalies, flows, {t: v_["fees"] for t, v_ in pos.items()}

def holdings_at(tx, dates, tickers):
    """Quantità posseduta di ogni ticker a ciascuna data (DataFrame date × ticker)."""
    out = pd.DataFrame(0.0, index=pd.DatetimeIndex(dates), columns=tickers)
    for r_ in tx.itertuples(index=False):
        if r_.Ticker not in out.columns:
            continue
        sign = 1.0 if r_.Tipo == "Acquisto" else -1.0
        out.loc[out.index >= pd.Timestamp(r_.Data), r_.Ticker] += sign * float(r_[3])
    return out.clip(lower=0.0)

def history_from_ledger(tx, prices):
    """Snapshot di fine mese ricostruiti da quantità × prezzi storici (in €), con i flussi netti di ogni mese.
    Solo per i titoli del registro con prezzi disponibili. → (snapshot, titoli esclusi)"""
    cols = [t for t in prices.columns if t in set(tx["Ticker"])]
    missing = sorted(set(tx["Ticker"]) - set(cols))
    if not cols or tx.empty:
        return [], missing
    p = prices[cols].ffill().dropna()
    first = pd.Timestamp(tx["Data"].min())
    p = p[p.index >= first] if (p.index >= first).any() else p
    if len(p) < 2:
        return [], missing
    eom = list(p.groupby([p.index.year, p.index.month]).tail(1).index)
    if eom[-1] != p.index[-1]:
        eom.append(p.index[-1])
    q = holdings_at(tx, eom, cols)
    snaps, prev = [], None
    txc = tx[tx["Ticker"].isin(cols)]
    for d_ in eom:
        vals = q.loc[d_] * p.loc[d_]
        total = float(vals.sum())
        if total <= 0:
            continue
        lo = prev if prev is not None else pd.Timestamp.min
        sel = txc[(pd.to_datetime(txc["Data"]) > lo) & (pd.to_datetime(txc["Data"]) <= d_)] if prev is not None else txc.iloc[0:0]
        flow = sum((r_[3] * r_[4] + r_[5]) if r_.Tipo == "Acquisto" else -(r_[3] * r_[4] - r_[5]) for r_ in sel.itertuples(index=False))
        snaps.append({"date": d_.date().isoformat(), "total": round(total, 2), "flow": round(float(flow), 2),
                      "positions": {t_: round(float(v_), 2) for t_, v_ in vals.items() if v_ > 0}})
        prev = d_
    return snaps, missing

# ---------- Piano di ribilanciamento eseguibile ----------
def plan_rebalance(values, prices, targets, cash=0.0, mode="FULL", fractional=False, fee_fixed=0.0, fee_pct=0.0,
                   min_order=0.0, tol=0.0, gain_frac=None, tax_rate=0.0):
    """Ordini per avvicinare i pesi ai target con quote INTERE (o frazionabili), commissioni, importo minimo e imposta stimata.
    mode 'BUY_ONLY': si compra soltanto con la liquidità (si alzano per primi i titoli più sotto-pesati rispetto al target).
    mode 'FULL': si vendono gli eccessi (imposta stimata sulla plusvalenza della parte venduta) e si ricompra con ricavato + liquidità.
    tol: scarto in punti percentuali sotto il quale un titolo in eccesso non viene venduto (le liquidità si investono comunque). Acquisti: una quota alla volta al titolo più sotto-pesato.
    → (ordini [dict per titolo], riepilogo dict)"""
    values = np.asarray(values, dtype=float)
    prices = np.asarray(prices, dtype=float)
    tw = np.asarray(targets, dtype=float)
    tw = tw / tw.sum() if tw.sum() > 0 else np.full(len(tw), 1.0 / len(tw))
    n = len(values)
    gain_frac = np.zeros(n) if gain_frac is None else np.asarray(gain_frac, dtype=float)
    tradable = np.isfinite(prices) & (prices > 0)
    px = np.where(tradable, prices, 1.0)
    held_qty = np.where(tradable, values / px, 0.0)
    V0 = float(values.sum())
    fee = lambda amt: (fee_fixed + fee_pct * amt) if amt > 0 else 0.0

    # ---------- vendite ----------
    sell_q = np.zeros(n)
    if mode == "FULL":
        ideal_total = V0 + cash
        for i in range(n):
            if not tradable[i]:
                continue
            over = values[i] - tw[i] * ideal_total
            if over <= 0 or over / ideal_total * 100 <= tol:
                continue
            q = over / px[i]
            q = min(q if fractional else float(np.round(q)), held_qty[i] if fractional else np.floor(held_qty[i] + 1e-9))
            if q > 0 and q * px[i] >= max(min_order, 0.0):
                sell_q[i] = q
    sell_amt = sell_q * px
    sell_fees = float(sum(fee(a_) for a_ in sell_amt))
    tax = float(tax_rate * np.sum(sell_amt * gain_frac))
    budget0 = cash + float(sell_amt.sum()) - sell_fees - tax
    after_sell = values - sell_amt
    Vf = float(after_sell.sum()) + max(budget0, 0.0)
    tgt = tw * Vf

    # ---------- acquisti ----------
    def allocate(excluded):
        buy_q = np.zeros(n)
        left = budget0
        cur = after_sell.copy()
        if fractional:
            for _ in range(4):                       # le commissioni dipendono dagli importi: poche iterazioni bastano
                elig = tradable & ~excluded & (tw > 0)
                lo, hi = 0.0, 10.0
                avail = max(left, 0.0)
                for _b in range(80):
                    mid = (lo + hi) / 2
                    amt = np.where(elig, np.maximum(mid * tgt - after_sell, 0.0), 0.0)
                    lo, hi = (mid, hi) if amt.sum() < avail else (lo, mid)
                amt = np.where(elig, np.maximum(lo * tgt - after_sell, 0.0), 0.0)
                f_tot = sum(fee(a_) for a_ in amt)
                left_new = budget0 - f_tot
                if abs(left_new - left) < 1e-6:
                    break
                left = left_new
            buy_q = amt / px
            return buy_q, budget0 - float((buy_q * px).sum()) - float(sum(fee(a_) for a_ in buy_q * px))
        blocked = excluded.copy()
        for _ in range(100000):
            deficit = tgt - cur
            ratio = np.where(tw > 0, deficit / np.maximum(tgt, 1e-9), -np.inf)
            ok = tradable & ~blocked & (deficit >= px * 0.5) & (tw > 0)
            if not ok.any():
                break
            i = int(np.argmax(np.where(ok, ratio, -np.inf)))
            cost = px[i] + (fee_fixed if buy_q[i] == 0 else 0.0) + fee_pct * px[i]
            if cost > left + 1e-9:
                blocked[i] = True
                continue
            buy_q[i] += 1
            cur[i] += px[i]
            left -= cost
        return buy_q, left

    excluded = np.zeros(n, dtype=bool)
    for _ in range(3):                               # ordini sotto il minimo: si scartano e si riassegna il denaro
        buy_q, left = allocate(excluded)
        small = (buy_q > 0) & (buy_q * px < min_order)
        if not small.any():
            break
        excluded |= small
    buy_amt = buy_q * px
    buy_fees = float(sum(fee(a_) for a_ in buy_amt))
    values_after = after_sell + buy_amt
    inv_after = float(values_after.sum())
    w_before = values / V0 if V0 > 0 else np.zeros(n)
    w_after = values_after / inv_after if inv_after > 0 else np.zeros(n)
    orders = []
    for i in range(n):
        orders.append({"i": i, "side": "Compra" if buy_q[i] > 0 else ("Vendi" if sell_q[i] > 0 else "—"),
                       "qty": float(buy_q[i] or sell_q[i]), "amount": float(buy_amt[i] or sell_amt[i]),
                       "fee": float(fee(buy_amt[i]) or fee(sell_amt[i])), "w_before": float(w_before[i]), "w_after": float(w_after[i]),
                       "value_after": float(values_after[i])})
    summary = {"buy_total": float(buy_amt.sum()), "sell_total": float(sell_amt.sum()), "fees": sell_fees + buy_fees, "tax": tax,
               "cash_left": float(budget0 - buy_amt.sum() - buy_fees), "dev_before": float(np.max(np.abs(w_before - tw)) * 100),
               "dev_after": float(np.max(np.abs(w_after - tw)) * 100), "turnover": float((buy_amt.sum() + sell_amt.sum()) / V0 * 100) if V0 > 0 else 0.0,
               "n_orders": int((buy_q > 0).sum() + (sell_q > 0).sum()), "targets": tw}
    return orders, summary

# ---------- Avvisi di portafoglio ----------
ALERT_DEFAULTS = {"drift": 5.0, "drawdown": 10.0, "stock": 10.0, "month": 10.0}

ALERT_TYPES = {"drift": "Scostamento dal target", "drawdown": "Discesa dal massimo", "stock": "Concentrazione su un'azione",
               "risk": "Rischio sproporzionato", "month": "Forte calo nel mese", "stale": "Prezzi non aggiornati"}

def build_alerts(rows, targets, drawdown_now, month_returns, last_dates, ref_date, th, enabled=None):
    """→ lista di (livello 'alto'|'medio'|'info', titolo, dettaglio). Tutti i valori *_pct e le soglie sono in punti percentuali.
    rows: righe del blotter; month_returns: {ticker: rendimento ~1 mese in frazione}; last_dates: {ticker: ultima data prezzo}."""
    on = set(ALERT_TYPES if enabled is None else enabled)
    out = []
    tg = {str(k).upper(): float(v) for k, v in (targets or {}).items() if v is not None}
    held = [r for r in rows if r.get("weight") is not None]
    if "drift" in on and tg and any(r["ticker"] in tg for r in held):
        for r in held:
            diff = r["weight"] * 100 - tg.get(r["ticker"], 0.0)
            if abs(diff) >= th["drift"]:
                out.append(("alto" if abs(diff) >= 2 * th["drift"] else "medio",
                            f"{r['ticker']}: {'sopra' if diff > 0 else 'sotto'} il target di {_it(abs(diff))} punti",
                            f"Pesa {_it(r['weight'] * 100)}% contro un obiettivo di {_it(tg.get(r['ticker'], 0.0))}%."))
    if "drawdown" in on and drawdown_now is not None and drawdown_now * 100 <= -th["drawdown"]:
        out.append(("alto", f"Portafoglio a {_it(drawdown_now * 100)}% dal massimo",
                    f"La discesa attuale supera la soglia di {_it(th['drawdown'], 0)}%."))
    for r in held:
        w = r["weight"] * 100
        if "stock" in on and r.get("kind") == "Azione" and w >= th["stock"]:
            out.append(("medio", f"{r['ticker']}: singola azione al {_it(w)}% del portafoglio",
                        f"Concentrazione oltre la soglia di {_it(th['stock'], 0)}% su un solo emittente."))
        risk = r.get("risk")
        if "risk" in on and risk is not None and risk * 100 >= 20 and risk * 100 - w >= 10:
            out.append(("medio", f"{r['ticker']}: {_it(risk * 100, 0)}% del rischio con il {_it(w, 0)}% del peso",
                        "Questa posizione muove il portafoglio molto più di quanto suggerisca il suo peso."))
        m = month_returns.get(r["ticker"])
        if "month" in on and m is not None and m * 100 <= -th["month"]:
            out.append(("alto", f"{r['ticker']}: {_it(m * 100)}% nell'ultimo mese",
                        f"Calo oltre la soglia di {_it(th['month'], 0)}% in circa 21 sedute."))
    stale = [f"{t} ({d:%d/%m})" for t, d in last_dates.items() if (ref_date - d).days > 5]
    if "stale" in on and stale:
        out.append(("info", "Prezzi non aggiornati", "Ultimo dato meno recente del resto per: " + ", ".join(stale) + "."))
    order = {"alto": 0, "medio": 1, "info": 2}
    return sorted(out, key=lambda a: order[a[0]])

# ---------- Sintesi di periodo ----------
PERIODS = {"Ultima settimana": 5, "Ultimo mese": 21, "Ultimi 3 mesi": 63}

def period_summary(prices, tickers_, weights, sessions, bench=None):
    """Risultato degli ultimi `sessions` giorni di borsa, con i pesi attuali: totale, contributi dei titoli, benchmark."""
    n = min(sessions, len(prices) - 1)
    if n < 1:
        return None
    ret = prices[list(tickers_)].iloc[-1] / prices[list(tickers_)].iloc[-1 - n] - 1
    contrib = pd.Series(ret.values * np.asarray(weights), index=list(tickers_)).sort_values(ascending=False)
    out = {"start": prices.index[-1 - n], "end": prices.index[-1], "total": float(contrib.sum()),
           "best": [(t, float(ret[t]), float(c)) for t, c in contrib.head(3).items() if c > 0],
           "worst": [(t, float(ret[t]), float(c)) for t, c in contrib.iloc[::-1].head(3).items() if c < 0], "bench": None}
    if bench is not None:
        b = bench[(bench.index >= out["start"]) & (bench.index <= out["end"])].dropna()
        if len(b) > 1:
            out["bench"] = float(b.iloc[-1] / b.iloc[0] - 1)
    return out

def summary_lines(sm, bench_name, snapshot=None, total_value=None):
    """Frasi che riassumono il periodo, usate sia nella dashboard sia nel PDF."""
    if not sm:
        return []
    out = [f"Dal {sm['start']:%d/%m} al {sm['end']:%d/%m} il portafoglio ha fatto {_it(sm['total'] * 100, 1, True)}%"
           + (f" contro {_it(sm['bench'] * 100, 1, True)}% di {bench_name}." if sm["bench"] is not None else ".")]
    if sm["best"]:
        out.append("Ha contribuito di più: " + ", ".join(f"{t} ({_it(r * 100, 1, True)}%)" for t, r, _ in sm["best"]) + ".")
    if sm["worst"]:
        out.append("Ha pesato in negativo: " + ", ".join(f"{t} ({_it(r * 100, 1, True)}%)" for t, r, _ in sm["worst"]) + ".")
    if snapshot and total_value and abs(total_value - snapshot["total"]) >= 1:
        diff = total_value - snapshot["total"]
        out.append(f"Rispetto allo snapshot del {pd.Timestamp(snapshot['date']):%d/%m/%Y} il valore è variato di "
                   f"{'+' if diff >= 0 else '-'}€ {abs(diff):,.0f}".replace(",", ".") + " (versamenti e prelievi inclusi).")
    return out

"""Moteur de backtest unique du labo, bougie par bougie.

Hypothèses (toutes conservatrices, voir docs/protocole.md) :
  - Signal décidé à la clôture de t, entrée à l'ouverture de t+1.
  - Stop et objectif vérifiés sur le haut/bas de chaque bougie. Si les deux sont touchés
    dans la même bougie, on compte le stop (on ne connaît pas l'ordre intrabougie).
  - Ouverture au-delà du stop (gap) : sortie au prix d'ouverture, donc perte > 1 R possible.
  - Frais aller-retour en % déduits de chaque trade.
  - Une seule position à la fois.
Résultat de chaque trade exprimé en R (multiple du risque initial) et en %.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Reglages:
    frais_pct: float = 0.2          # aller-retour, en % du prix
    max_bougies: int | None = None  # sortie au temps (None = pas de limite)
    sortie_fin_de_seance: bool = False  # True = intraday, aucune position la nuit
    suivi_stop_r: float | None = None   # stop suiveur : remonte le stop à (plus haut - x R)
    seuil_breakeven_r: float | None = None  # stop au prix d'entrée dès +x R
    risque_par_trade: float = 0.01   # fraction du capital risquée par trade (courbe de capital)


@dataclass
class Trade:
    entree_t: pd.Timestamp
    sortie_t: pd.Timestamp
    sens: int
    prix_entree: float
    prix_sortie: float
    risque: float
    raison: str
    frais_pct: float
    r: float = field(init=False)
    pct: float = field(init=False)

    def __post_init__(self):
        net = self.sens * (self.prix_sortie - self.prix_entree) - self.prix_entree * self.frais_pct / 100
        self.r = net / self.risque
        self.pct = net / self.prix_entree * 100


def executer(df, sig, reglages=None):
    """df : bougies o,h,l,c ; sig : DataFrame entree/stop/cible aligné. Retourne la liste des trades."""
    rg = reglages or Reglages()
    o, h, l, c = (df[k].to_numpy(float) for k in "ohlc")
    idx = df.index
    jours = idx.date if isinstance(idx, pd.DatetimeIndex) else None
    ent = sig["entree"].fillna(0).to_numpy(int)
    dist_stop = sig["stop"].to_numpy(float)
    dist_cible = sig["cible"].to_numpy(float) if "cible" in sig else np.full(len(df), np.nan)
    n = len(df)

    trades, pos = [], None
    for t in range(1, n):
        if pos is None:
            s, d = ent[t - 1], dist_stop[t - 1]
            if s == 0 or not np.isfinite(d) or d <= 0:
                continue
            if rg.sortie_fin_de_seance and jours is not None and jours[t] != jours[t - 1]:
                continue  # signal sur la dernière bougie de la veille : pas d'entrée sur le gap
            px, dc = o[t], dist_cible[t - 1]
            pos = dict(t0=idx[t], i0=t, sens=s, px=px, risque=d, stop=px - s * d,
                       cible=px + s * dc if np.isfinite(dc) and dc > 0 else None, extreme=px)
        sortie = _verifier_sortie(pos, t, o, h, l, c, rg, jours, n)
        if sortie:
            prix, raison = sortie
            trades.append(Trade(pos["t0"], idx[t], pos["sens"], pos["px"], prix, pos["risque"],
                                raison, rg.frais_pct))
            pos = None
    return trades


def _verifier_sortie(p, t, o, h, l, c, rg, jours, n):
    s, stop, cible = p["sens"], p["stop"], p["cible"]
    if s == 1:
        if t > p["i0"] and o[t] <= stop:
            return o[t], "stop (gap)"
        if l[t] <= stop:
            return stop, "stop"
        if cible is not None and h[t] >= cible:
            return cible, "cible"
        p["extreme"] = max(p["extreme"], h[t])
    else:
        if t > p["i0"] and o[t] >= stop:
            return o[t], "stop (gap)"
        if h[t] >= stop:
            return stop, "stop"
        if cible is not None and l[t] <= cible:
            return cible, "cible"
        p["extreme"] = min(p["extreme"], l[t])

    # stops ajustés après la bougie, effectifs à partir de la suivante
    gain_r = s * (p["extreme"] - p["px"]) / p["risque"]
    candidats = [stop]
    if rg.seuil_breakeven_r is not None and gain_r >= rg.seuil_breakeven_r:
        candidats.append(p["px"])
    if rg.suivi_stop_r is not None:
        candidats.append(p["extreme"] - s * rg.suivi_stop_r * p["risque"])
    p["stop"] = max(candidats) if s == 1 else min(candidats)

    if rg.max_bougies is not None and t - p["i0"] + 1 >= rg.max_bougies:
        return c[t], "temps"
    if rg.sortie_fin_de_seance and jours is not None and (t == n - 1 or jours[t + 1] != jours[t]):
        return c[t], "fin de séance"
    if t == n - 1:
        return c[t], "fin des données"
    return None


def tableau(trades):
    return pd.DataFrame([{**{k: getattr(x, k) for k in
                             ("entree_t", "sortie_t", "sens", "prix_entree", "prix_sortie", "risque", "raison")},
                          "r": x.r, "pct": x.pct} for x in trades])

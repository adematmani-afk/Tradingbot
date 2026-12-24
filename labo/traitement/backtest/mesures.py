"""Mesures d'un backtest. Le chiffre qui décide est l'espérance en R après frais, pas le taux de réussite.

Rappels :
  ratio gain/perte  b = gain moyen / |perte moyenne|
  espérance         E = p * gain moyen - (1 - p) * |perte moyenne|      (en R par trade)
  seuil de réussite p* = 1 / (1 + b)   -> en dessous, la stratégie perd de l'argent
  Exemple : b = 3 -> il suffit de gagner plus de 25 % des trades.
"""
import math

import numpy as np


def mesurer(trades, risque_par_trade=0.01):
    r = np.array([x.r for x in trades], float)
    n = len(r)
    if n == 0:
        return {"trades": 0}
    gains, pertes = r[r > 0], r[r <= 0]
    p = len(gains) / n
    gm = gains.mean() if len(gains) else 0.0
    pm = -pertes.mean() if len(pertes) else 0.0
    b = gm / pm if pm > 0 else math.inf
    capital = np.cumprod(1 + risque_par_trade * r)
    sommet = np.maximum.accumulate(np.concatenate([[1.0], capital]))[1:]
    dd = (capital / sommet - 1).min() * 100
    serie = 0
    pire_serie = 0
    for x in r:
        serie = serie + 1 if x <= 0 else 0
        pire_serie = max(pire_serie, serie)
    return {
        "trades": n,
        "taux_reussite": round(p * 100, 1),
        "gain_moyen_r": round(gm, 3),
        "perte_moyenne_r": round(pm, 3),
        "ratio_gain_perte": round(b, 2) if math.isfinite(b) else None,
        "seuil_reussite": round(100 / (1 + b), 1) if math.isfinite(b) else 0.0,
        "esperance_r": round(r.mean(), 3),
        "erreur_type_r": round(r.std(ddof=1) / math.sqrt(n), 3) if n > 1 else None,
        "facteur_profit": round(gains.sum() / -pertes.sum(), 2) if pertes.sum() < 0 else None,
        "meilleur_r": round(r.max(), 2),
        "pire_r": round(r.min(), 2),
        "pire_serie_pertes": pire_serie,
        "rendement_pct": round((capital[-1] - 1) * 100, 2),
        "baisse_max_pct": round(dd, 2),
        "esperance_pct": round(float(np.mean([x.pct for x in trades])), 3),
    }

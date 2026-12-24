"""EXEMPLE pédagogique, pas une stratégie validée.

Montre la forme « perdre peu, gagner gros » : stop à 1 ATR, objectif à 3 ATR (gain/perte = 3).
Avec ce ratio, le seuil de rentabilité est un taux de réussite d'environ 25 % + frais.
"""
import numpy as np

from labo.traitement.indicateurs.base import atr, zscore
from . import strategie


@strategie("exemple_zscore")
def signaux(df, n=20, seuil=-2.0, stop_atr=1.0, cible_atr=3.0):
    z = zscore(df, n)
    a = atr(df, 14)
    out = df[[]].copy()
    out["entree"] = np.where((z < seuil) & (z.shift(1) >= seuil), 1, 0)
    out["stop"] = stop_atr * a
    out["cible"] = cible_atr * a
    return out

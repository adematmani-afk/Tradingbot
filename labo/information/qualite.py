"""Contrôle qualité des bougies avant de les passer au traitement.

Une donnée fausse produit un backtest faux : mieux vaut un rapport franc qu'un résultat flatteur.
"""
import numpy as np
import pandas as pd


def verifier(df, saut_max_pct=20.0):
    """Retourne un dict {probleme: nombre de bougies concernées}. Vide = rien à signaler."""
    pb = {}
    if df.empty:
        return {"aucune donnée": 1}
    if not df.index.is_monotonic_increasing:
        pb["index non trié"] = 1
    n = int(df.index.duplicated().sum())
    if n:
        pb["horodatages en double"] = n
    n = int(df[["o", "h", "l", "c"]].isna().any(axis=1).sum())
    if n:
        pb["prix manquants"] = n
    n = int((df[["o", "h", "l", "c"]] <= 0).any(axis=1).sum())
    if n:
        pb["prix nuls ou négatifs"] = n
    incoherent = (df["h"] < df[["o", "c", "l"]].max(axis=1)) | (df["l"] > df[["o", "c", "h"]].min(axis=1))
    if int(incoherent.sum()):
        pb["haut/bas incohérents"] = int(incoherent.sum())
    saut = (np.log(df["c"]).diff().abs() * 100) > saut_max_pct
    if int(saut.sum()):
        pb[f"variations > {saut_max_pct:g} % d'une bougie à l'autre"] = int(saut.sum())
    if "v" in df and len(df) > 10 and (df["v"] == 0).mean() > 0.2:
        pb["volume nul sur plus de 20 % des bougies"] = int((df["v"] == 0).sum())
    return pb


# Ces problèmes faussent le calcul lui-même ; les autres (grands sauts, volume nul) peuvent être réels.
BLOQUANTS = ("aucune donnée", "index non trié", "horodatages en double", "prix manquants",
             "prix nuls ou négatifs", "haut/bas incohérents")
TOLERANCE = 0.001   # part des bougies : Yahoo laisse parfois un haut/bas décalé d'un arrondi


class DonneesRefusees(Exception):
    pass


def exiger(df):
    """Porte de sortie du département : refuse les données inutilisables, retourne les avertissements."""
    pb = verifier(df)
    graves = {k: n for k, n in pb.items() if k in BLOQUANTS
              and not (k == "haut/bas incohérents" and n <= TOLERANCE * len(df))}
    if graves:
        raise DonneesRefusees(", ".join(f"{k} ({n})" for k, n in graves.items()))
    return pb


def resume(df):
    return {"bougies": len(df), "debut": str(df.index[0]) if len(df) else None,
            "fin": str(df.index[-1]) if len(df) else None, "problemes": verifier(df)}

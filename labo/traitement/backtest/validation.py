"""Protocole de validation (voir docs/protocole.md). Leçon de novembre : ~175 règles testées,
toutes avaient l'air bonnes sur une partie des données et aucune ne tenait sur l'autre.

  1. Découpage : on règle sur la période « entraînement », on juge sur « test », jamais l'inverse.
  2. Glissant (walk-forward) : la même chose répétée sur plusieurs fenêtres successives.
  3. Hasard : mêmes sorties, mêmes frais, entrées tirées au hasard. La stratégie doit faire mieux
     que presque tous les tirages, sinon son résultat s'explique par la chance.
"""
import numpy as np
import pandas as pd

from .mesures import mesurer
from .moteur import executer

CRITERES = {
    "trades_min_test": 30,
    "esperance_min_r": 0.0,
    "p_hasard_max": 0.05,
}


def decouper(df, part_entrainement=0.5):
    k = int(len(df) * part_entrainement)
    return df.iloc[:k], df.iloc[k:]


def glissant(df, plis=4):
    """Découpe en plis+1 blocs : pli i = entraînement sur les blocs <= i, test sur le bloc i+1."""
    bornes = np.linspace(0, len(df), plis + 2, dtype=int)
    for i in range(1, plis + 1):
        yield df.iloc[: bornes[i]], df.iloc[bornes[i]: bornes[i + 1]]


def hasard(df, sig, reglages, tirages=200, graine=0):
    """Espérances (R) d'entrées au hasard, même nombre de signaux, même stop/cible."""
    rng = np.random.default_rng(graine)
    n_sig = int((sig["entree"] != 0).sum())
    sens = sig.loc[sig["entree"] != 0, "entree"].to_numpy()
    valides = np.flatnonzero(np.isfinite(sig["stop"].to_numpy(float)))
    out = []
    if n_sig == 0 or len(valides) < n_sig:
        return np.array(out)
    for _ in range(tirages):
        alea = sig.copy()
        alea["entree"] = 0
        pos = rng.choice(valides, n_sig, replace=False)
        alea.iloc[pos, alea.columns.get_loc("entree")] = rng.permutation(sens)
        m = mesurer(executer(df, alea, reglages))
        out.append(m.get("esperance_r", np.nan))
    return np.array(out, float)


def juger(fonction_signaux, params, df, reglages, tirages=200):
    """Rapport complet : entraînement / test / glissant / hasard + verdict."""
    sig = fonction_signaux(df, **params)
    ent, tst = decouper(df)
    sig_ent, sig_tst = sig.loc[ent.index], sig.loc[tst.index]
    m_ent = mesurer(executer(ent, sig_ent, reglages), reglages.risque_par_trade)
    m_tst = mesurer(executer(tst, sig_tst, reglages), reglages.risque_par_trade)
    plis = []
    for _, bloc in glissant(df):
        e = mesurer(executer(bloc, sig.loc[bloc.index], reglages)).get("esperance_r")
        plis.append(None if e is None else float(e))
    alea = hasard(tst, sig_tst, reglages, tirages)
    e_tst = m_tst.get("esperance_r")
    p = float((alea >= e_tst).mean()) if len(alea) and e_tst is not None else None

    raisons = []
    if m_tst.get("trades", 0) < CRITERES["trades_min_test"]:
        raisons.append(f"trop peu de trades en test ({m_tst.get('trades', 0)} < {CRITERES['trades_min_test']})")
    for nom, m in (("entraînement", m_ent), ("test", m_tst)):
        if (m.get("esperance_r") or 0) <= CRITERES["esperance_min_r"]:
            raisons.append(f"espérance {nom} <= 0 après frais")
    if p is None or p > CRITERES["p_hasard_max"]:
        raisons.append(f"ne bat pas le hasard (p = {p})")
    return {
        "entrainement": m_ent,
        "test": m_tst,
        "glissant_esperance_r": plis,
        "hasard": {"tirages": len(alea),
                   "esperance_mediane_r": round(float(np.median(alea)), 3) if len(alea) else None,
                   "p": p},
        "verdict": "VALIDÉ (candidat au papier)" if not raisons else "REJETÉ",
        "raisons": raisons,
    }

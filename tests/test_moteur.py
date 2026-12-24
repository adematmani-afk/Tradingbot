import numpy as np
import pandas as pd

from labo.traitement.backtest.mesures import mesurer
from labo.traitement.backtest.moteur import Reglages, executer


def bougies(rows):
    idx = pd.date_range("2025-01-06 09:30", periods=len(rows), freq="h", tz="America/Toronto")
    return pd.DataFrame(rows, columns=list("ohlc"), index=idx)


def signal(df, i, sens=1, stop=1.0, cible=3.0):
    s = pd.DataFrame({"entree": 0, "stop": stop, "cible": cible}, index=df.index)
    s.iloc[i, 0] = sens
    return s


SANS_FRAIS = Reglages(frais_pct=0)


def test_entree_a_l_ouverture_suivante_et_cible():
    df = bougies([(100, 100, 100, 100), (101, 101, 101, 101), (101, 104.5, 100.5, 104)])
    t = executer(df, signal(df, 0), SANS_FRAIS)
    assert len(t) == 1 and t[0].prix_entree == 101 and t[0].raison == "cible"
    assert t[0].prix_sortie == 104 and np.isclose(t[0].r, 3.0)


def test_stop_et_cible_meme_bougie_compte_le_stop():
    df = bougies([(100, 100, 100, 100), (100, 100, 100, 100), (100, 104, 98, 100)])
    t = executer(df, signal(df, 0), SANS_FRAIS)
    assert t[0].raison == "stop" and np.isclose(t[0].r, -1.0)


def test_gap_sous_le_stop_perd_plus_que_1r():
    df = bougies([(100, 100, 100, 100), (100, 100, 100, 100), (97, 97, 96, 96)])
    t = executer(df, signal(df, 0), SANS_FRAIS)
    assert t[0].raison == "stop (gap)" and np.isclose(t[0].r, -3.0)


def test_vente_a_decouvert():
    df = bougies([(100, 100, 100, 100), (100, 100, 100, 100), (100, 100, 96, 97)])
    t = executer(df, signal(df, 0, sens=-1), SANS_FRAIS)
    assert t[0].raison == "cible" and np.isclose(t[0].r, 3.0)


def test_frais_deduits():
    df = bougies([(100, 100, 100, 100), (100, 100, 100, 100), (100, 104, 100, 104)])
    t = executer(df, signal(df, 0), Reglages(frais_pct=0.5))
    assert np.isclose(t[0].r, 2.5)


def test_mesures_seuil_de_reussite():
    class T:  # 1 gain de 3 R, 3 pertes de 1 R
        def __init__(self, r): self.r, self.pct = r, r
    m = mesurer([T(3), T(-1), T(-1), T(-1)])
    assert m["taux_reussite"] == 25.0 and m["ratio_gain_perte"] == 3.0
    assert m["seuil_reussite"] == 25.0 and m["esperance_r"] == 0.0

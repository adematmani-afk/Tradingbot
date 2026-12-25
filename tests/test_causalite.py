"""Aucun indicateur ne doit regarder le futur : couper les données après t ne change pas la valeur en t."""
import numpy as np
import pandas as pd
import pytest

from labo.traitement.indicateurs import REGISTRE


@pytest.mark.parametrize("nom", sorted(REGISTRE))
def test_indicateur_causal(nom, marche):
    complet = REGISTRE[nom](marche)
    for coupe in (300, 1000, 2000):
        partiel = REGISTRE[nom](marche.iloc[:coupe])
        a = pd.DataFrame(complet).iloc[:coupe].to_numpy(float)
        b = pd.DataFrame(partiel).to_numpy(float)
        assert np.allclose(a, b, equal_nan=True), f"{nom} utilise des données futures"


@pytest.mark.parametrize("nom", sorted(REGISTRE))
def test_indicateur_aligne(nom, marche):
    out = REGISTRE[nom](marche)
    assert out.index.equals(marche.index)

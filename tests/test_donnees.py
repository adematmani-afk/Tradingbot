"""Département Information, prix. Aucun accès au réseau."""
import os

import pandas as pd
import pytest

from labo import lancer
from labo.information import donnees, qualite


def bougies(debuts):
    idx = pd.DatetimeIndex([pd.Timestamp(d, tz=donnees.TZ) for d in debuts])
    return pd.DataFrame({k: 1.0 for k in "ohlcv"}, index=idx)


@pytest.mark.parametrize("ticker,intervalle,debut,maintenant,gardee", [
    ("SPY", "1d", "2026-12-23 09:30", "2026-12-23 12:00", False),
    ("SPY", "1d", "2026-12-23 09:30", "2026-12-23 16:00", True),
    ("SPY", "1h", "2026-12-23 15:30", "2026-12-23 16:01", True),
    ("SPY", "1h", "2026-12-23 10:30", "2026-12-23 11:00", False),
    ("BTC-USD", "1h", "2026-12-23 22:00", "2026-12-23 22:30", False),
    ("BTC-USD", "1d", "2026-12-22 19:00", "2026-12-23 18:00", False),
    ("BTC-USD", "1d", "2026-12-22 19:00", "2026-12-23 19:01", True),
])
def test_bougie_en_cours(ticker, intervalle, debut, maintenant, gardee):
    df = donnees.sans_bougie_en_cours(bougies([debut]), ticker, intervalle,
                                      pd.Timestamp(maintenant, tz=donnees.TZ))
    assert len(df) == gardee


def test_granularite_differente_refusee(monkeypatch):
    monkeypatch.setattr(donnees, "_telecharger_json", lambda *a: {"meta": {"dataGranularity": "1mo"}})
    with pytest.raises(donnees.DonneesIndisponibles, match="1mo"):
        donnees.telecharger("SPY", "1d")


def test_cache_perime_est_retelecharge(monkeypatch, tmp_path):
    appels = []
    monkeypatch.setattr(donnees, "CACHE", str(tmp_path))
    monkeypatch.setattr(donnees, "telecharger", lambda *a: appels.append(1) or bougies(["2026-12-23 09:30"]))
    donnees.charger("SPY")
    donnees.charger("SPY")
    assert len(appels) == 1
    chemin = tmp_path / os.listdir(tmp_path)[0]
    os.utime(chemin, (0, 0))
    donnees.charger("SPY")
    assert len(appels) == 2


def test_exiger(marche):
    assert qualite.exiger(marche) == {}
    mauvais = marche.copy()
    mauvais.iloc[5, mauvais.columns.get_loc("c")] = -1
    with pytest.raises(qualite.DonneesRefusees, match="négatifs"):
        qualite.exiger(mauvais)


def test_lanceur_refuse_les_mauvaises_donnees(monkeypatch, tmp_path, marche, capsys):
    mauvais = pd.concat([marche, marche.iloc[-1:]])
    monkeypatch.setattr(lancer, "RESULTATS", str(tmp_path))
    monkeypatch.setattr(donnees, "charger", lambda *a: mauvais)
    with pytest.raises(SystemExit):
        lancer.main(["--strategie", "exemple_zscore", "--ticker", "X"])
    assert "AUCUN BACKTEST" in capsys.readouterr().out and not list(tmp_path.iterdir())

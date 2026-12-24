import pytest

from labo.execution import CourtierSimule
from labo.risque import Compte, Ordre, charger_limites, controler

L = charger_limites()
COMPTE = Compte(capital=100, capital_depart=100, capital_debut_jour=100)
BON = Ordre("X", 1, prix=10.0, stop=9.8, cible=10.6, strategie="s")


def test_accepte_et_calcule_la_taille():
    d = controler(BON, COMPTE, L, ["s"])
    assert d.acceptee
    assert d.risque_dollars == pytest.approx(1.0)       # 1 % de 100 $
    assert d.quantite == pytest.approx(5.0)             # 1 $ / 0,20 $


@pytest.mark.parametrize("ordre,compte,motif", [
    (BON, COMPTE, "non validée"),
    (Ordre("X", 1, 10, 10.2, 11, "s"), COMPTE, "stop"),
    (Ordre("X", 1, 10, 9.8, 10.2, "s"), COMPTE, "ratio"),
    (BON, Compte(96, 100, 100), "perte du jour"),
    (BON, Compte(100, 100, 100, positions_ouvertes=1), "position"),
])
def test_veto(ordre, compte, motif):
    validees = [] if motif == "non validée" else ["s"]
    d = controler(ordre, compte, L, validees)
    assert not d.acceptee and any(motif in r for r in d.raisons)


def test_mode_reel_refuse():
    d = controler(BON, COMPTE, {**L, "mode": "reel"}, ["s"])
    assert not d.acceptee


def test_courtier_simule_cycle(tmp_path):
    c = CourtierSimule(str(tmp_path / "etat.json"), capital_depart=100, frais_pct=0)
    assert not c.proposer(BON, L, []).acceptee                 # veto : rien d'ouvert
    assert c.etat["positions"] == [] and len(c.etat["refus"]) == 1
    assert c.proposer(BON, L, ["s"]).acceptee
    assert not c.proposer(BON, L, ["s"]).acceptee              # une seule position
    t = c.mettre_a_jour("X", haut=10.7, bas=9.9, cloture=10.5)
    assert t[0]["raison"] == "cible" and t[0]["r"] == pytest.approx(3.0)
    assert c.etat["capital"] == pytest.approx(103.0)
    c.sauver()
    assert CourtierSimule(str(tmp_path / "etat.json")).etat["capital"] == pytest.approx(103.0)


def test_qualite_donnees(marche):
    from labo.information.qualite import verifier
    assert verifier(marche) == {}
    abime = marche.copy()
    abime.iloc[5, abime.columns.get_loc("h")] = abime["l"].iloc[5] - 1
    assert "haut/bas incohérents" in verifier(abime)

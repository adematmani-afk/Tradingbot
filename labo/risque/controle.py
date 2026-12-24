"""Droit de veto du contrôle du risque.

    ordre = Ordre("BTCC-B.TO", 1, prix=10.0, stop=9.8, cible=10.6, strategie="ma_strat")
    decision = controler(ordre, compte)
    if decision.acceptee: ... décision.quantite ...

La quantité est calculée ici, pas par le traitement : risque = capital x risque_par_trade_pct,
quantité = risque / |prix - stop|, plafonnée par taille_max_pct_capital.
"""
import json
import math
import os
from dataclasses import dataclass, field

ICI = os.path.dirname(os.path.abspath(__file__))


@dataclass
class Ordre:
    ticker: str
    sens: int            # +1 achat, -1 vente à découvert
    prix: float          # prix d'entrée prévu
    stop: float          # prix du stop (obligatoire)
    cible: float | None  # prix de l'objectif
    strategie: str


@dataclass
class Compte:
    capital: float
    capital_depart: float
    capital_debut_jour: float
    positions_ouvertes: int = 0


@dataclass
class Decision:
    acceptee: bool
    quantite: float = 0.0
    risque_dollars: float = 0.0
    raisons: list = field(default_factory=list)


def charger_limites(chemin=None):
    with open(chemin or os.path.join(ICI, "limites.json")) as f:
        return json.load(f)


def strategies_validees(chemin=None):
    with open(chemin or os.path.join(ICI, "strategies_validees.json")) as f:
        return set(json.load(f)["strategies"])


def controler(ordre, compte, limites=None, validees=None):
    L = limites or charger_limites()
    validees = strategies_validees() if validees is None else set(validees)
    non = []

    if L.get("mode") != "simulation":
        non.append("mode réel non autorisé : seule la simulation est permise pour l'instant")
    if L["exiger_strategie_validee"] and ordre.strategie not in validees:
        non.append(f"stratégie « {ordre.strategie} » non validée (protocole + sceptique + accord de adem)")
    if ordre.sens not in (1, -1):
        non.append("sens invalide")
    dist = (ordre.prix - ordre.stop) * ordre.sens
    if not (math.isfinite(dist) and dist > 0):
        non.append("stop absent ou du mauvais côté du prix")
    if ordre.cible is not None and dist > 0:
        ratio = (ordre.cible - ordre.prix) * ordre.sens / dist
        if ratio < L["ratio_gain_perte_min"]:
            non.append(f"ratio gain/perte {ratio:.2f} < {L['ratio_gain_perte_min']}")
    elif ordre.cible is None and L["ratio_gain_perte_min"] > 0:
        non.append("pas d'objectif : ratio gain/perte impossible à vérifier")
    if compte.positions_ouvertes >= L["positions_max"]:
        non.append(f"déjà {compte.positions_ouvertes} position(s) ouverte(s), maximum {L['positions_max']}")
    perte_jour = (1 - compte.capital / compte.capital_debut_jour) * 100
    if perte_jour >= L["perte_max_jour_pct"]:
        non.append(f"perte du jour {perte_jour:.1f} % >= {L['perte_max_jour_pct']} % : arrêt pour la journée")
    perte_tot = (1 - compte.capital / compte.capital_depart) * 100
    if perte_tot >= L["perte_max_totale_pct"]:
        non.append(f"perte totale {perte_tot:.1f} % >= {L['perte_max_totale_pct']} % : stratégie coupée")
    if non:
        return Decision(False, raisons=non)

    risque = compte.capital * L["risque_par_trade_pct"] / 100
    qte = risque / dist
    plafond = compte.capital * L["taille_max_pct_capital"] / 100 / ordre.prix
    raisons = []
    if qte > plafond:
        qte = plafond
        raisons.append("taille plafonnée par le capital disponible")
    return Decision(True, quantite=qte, risque_dollars=qte * dist, raisons=raisons)

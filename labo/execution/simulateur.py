"""Courtier simulé (papier). Refuse tout ordre sans Decision acceptée du contrôle du risque.

État dans un fichier JSON : capital, positions ouvertes, historique des trades.
"""
import json
import os
from datetime import datetime, timezone

from labo.risque import Compte, controler


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CourtierSimule:
    def __init__(self, chemin_etat, capital_depart=100.0, frais_pct=0.2):
        self.chemin = chemin_etat
        self.frais_pct = frais_pct
        if os.path.exists(chemin_etat):
            with open(chemin_etat) as f:
                self.etat = json.load(f)
        else:
            self.etat = {"capital_depart": capital_depart, "capital": capital_depart,
                         "capital_debut_jour": capital_depart, "jour": None,
                         "positions": [], "historique": [], "refus": []}

    # ---------------------------------------------------------------- état
    def compte(self):
        e = self.etat
        return Compte(e["capital"], e["capital_depart"], e["capital_debut_jour"], len(e["positions"]))

    def nouveau_jour(self, jour):
        if self.etat["jour"] != jour:
            self.etat["jour"] = jour
            self.etat["capital_debut_jour"] = self.etat["capital"]

    def sauver(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.chemin)), exist_ok=True)
        with open(self.chemin, "w") as f:
            json.dump(self.etat, f, indent=1, ensure_ascii=False)

    # ---------------------------------------------------------------- ordres
    def proposer(self, ordre, limites=None, validees=None):
        """Passe par le contrôle du risque. Ouvre la position seulement si elle est acceptée."""
        d = controler(ordre, self.compte(), limites, validees)
        if not d.acceptee:
            self.etat["refus"].append({"t": _maintenant(), "ordre": ordre.__dict__, "raisons": d.raisons})
            return d
        self.etat["positions"].append({"t": _maintenant(), **ordre.__dict__, "quantite": d.quantite,
                                       "risque_dollars": d.risque_dollars})
        return d

    def mettre_a_jour(self, ticker, haut, bas, cloture, forcer_sortie=False):
        """À appeler à chaque bougie : ferme sur stop (prioritaire), objectif, ou sortie forcée."""
        fermes = []
        for p in list(self.etat["positions"]):
            if p["ticker"] != ticker:
                continue
            s = p["sens"]
            if (bas <= p["stop"]) if s == 1 else (haut >= p["stop"]):
                prix, raison = p["stop"], "stop"
            elif p["cible"] is not None and ((haut >= p["cible"]) if s == 1 else (bas <= p["cible"])):
                prix, raison = p["cible"], "cible"
            elif forcer_sortie:
                prix, raison = cloture, "sortie forcée"
            else:
                continue
            fermes.append(self._fermer(p, prix, raison))
        return fermes

    def _fermer(self, p, prix, raison):
        brut = p["sens"] * (prix - p["prix"]) * p["quantite"]
        frais = p["prix"] * p["quantite"] * self.frais_pct / 100
        pnl = brut - frais
        self.etat["capital"] += pnl
        self.etat["positions"].remove(p)
        trade = {"ouvert": p["t"], "ferme": _maintenant(), "ticker": p["ticker"], "strategie": p["strategie"],
                 "sens": p["sens"], "entree": p["prix"], "sortie": prix, "quantite": p["quantite"],
                 "pnl": round(pnl, 4), "r": round(pnl / p["risque_dollars"], 3), "raison": raison}
        self.etat["historique"].append(trade)
        return trade

"""CONTRÔLE DU RISQUE (indépendant) : droit de veto entre traitement et exécution.

Aucun ordre n'atteint l'exécution sans une Decision acceptée par ce module. Ses limites
(limites.json) ne se changent qu'avec l'accord écrit de adem.
"""
from .controle import Compte, Decision, Ordre, controler, charger_limites  # noqa: F401

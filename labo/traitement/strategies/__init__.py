"""Stratégies : branchent un ou plusieurs indicateurs sur des règles d'entrée et de sortie.

Contrat : une stratégie est une fonction `signaux(df, **params) -> DataFrame` aligné sur df, avec
  - entree : +1 (achat), -1 (vente à découvert), 0 (rien), décidé à la clôture de la bougie t
  - stop   : distance du stop en prix (> 0)  -> c'est le risque initial « 1 R »
  - cible  : distance de l'objectif en prix (> 0, ou NaN pour aucun objectif)
Le moteur entre au prix d'ouverture de la bougie t+1 : impossible de tricher avec la clôture.
"""
import importlib
import pkgutil

REGISTRE = {}


def strategie(nom):
    def deco(fn):
        REGISTRE[nom] = fn
        return fn
    return deco


def charger_tout():
    for m in pkgutil.iter_modules(__path__):
        importlib.import_module(f"{__name__}.{m.name}")
    return REGISTRE

"""Indicateurs : fonctions mathématiques pures.

Règles (voir docs/protocole.md) :
  1. Une fonction = une formule écrite en docstring (LaTeX ou texte clair).
  2. Causale : la valeur au temps t n'utilise que les bougies <= t. Testé par tests/test_causalite.py.
  3. Aucun paramètre caché : tout réglage est un argument avec une valeur par défaut.
  4. Entrée = DataFrame o,h,l,c,v ; sortie = Series (ou DataFrame) alignée sur le même index.

Ajouter un indicateur : l'écrire dans un module de ce dossier et le déclarer avec @indicateur.
"""
REGISTRE = {}


def indicateur(nom):
    def deco(fn):
        REGISTRE[nom] = fn
        return fn
    return deco


from . import base  # noqa: E402,F401  (enregistre les briques de base)

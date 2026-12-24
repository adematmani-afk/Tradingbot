# Architecture du labo

```
labo/
  donnees.py            bougies Yahoo -> DataFrame o,h,l,c,v (cache local labo/cache/, non versionné)
  indicateurs/          fonctions mathématiques pures, causales, enregistrées avec @indicateur
    base.py             briques : rendements, moyennes, ATR, volatilité, z-score, pente, VWAP
    <maison>.py         l'indicateur maison viendra ici
  strategies/           indicateurs -> signaux (entree, stop, cible), enregistrées avec @strategie
    exemple_zscore.py   exemple de forme « perdre 1, viser 3 » (rejeté par le protocole, c'est normal)
  backtest/
    moteur.py           un seul moteur pour tout le monde (entrée bougie suivante, stop prioritaire, gaps, frais)
    mesures.py          taux de réussite, ratio gain/perte, seuil, espérance en R, baisse max…
    validation.py       entraînement/test, glissant, comparaison au hasard, verdict
  lancer.py             ligne de commande : lance, affiche, écrit le résultat et le journal
  resultats/            un JSON par essai + journal.md
tests/                  causalité de chaque indicateur, cas limites du moteur
.claude/agents/         l'équipe d'agents Claude Code
.github/workflows/labo.yml   tests à chaque PR + backtest à la demande
```

## Contrats entre les pièces
- **Indicateur** : `f(df, **params) -> Series` alignée sur `df.index`, valeur en t calculée avec les bougies <= t.
- **Stratégie** : `signaux(df, **params) -> DataFrame[entree, stop, cible]`. `entree` vaut +1, -1 ou 0 ;
  `stop` et `cible` sont des distances en prix. Le risque initial (1 R) = distance du stop.
- **Moteur** : `executer(df, signaux, Reglages) -> [Trade]`, chaque trade connaît son résultat en R et en %.
- **Validation** : `juger(strategie, params, df, Reglages) -> rapport` avec verdict VALIDÉ / REJETÉ.

Tout passe par ces contrats : un agent qui écrit un indicateur n'a pas besoin de connaître le moteur,
et le moteur juge toutes les stratégies avec les mêmes hypothèses.

## Plus tard (non construit)
- Exécution : connexion à un courtier avec API (papier d'abord). Choix du courtier à faire.
- Suivi en direct : réutiliser les alertes ntfy de l'ancien système pour les stratégies validées.
- Simulation Monte Carlo (risque) : à rebrancher depuis l'ancien dépôt si utile.

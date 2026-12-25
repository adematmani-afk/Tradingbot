# Protocole de validation

Une stratégie ne passe au papier (simulation en direct) que si **tous** ces points sont vrais.
Ces seuils sont dans `labo/traitement/backtest/validation.py` (CRITERES) ; les changer = décision écrite au journal.

1. **Fixée avant le test.** Les paramètres sont choisis sur la période d'entraînement (1re moitié).
   La période de test (2e moitié) n'est regardée qu'une fois. Si on retouche après l'avoir vue,
   la période de test est « brûlée » : il faut de nouvelles données.
2. **Assez de trades** : au moins 30 trades en test.
3. **Espérance positive après frais** en entraînement ET en test (en R par trade).
4. **Mieux que le hasard** : mêmes stops, cibles et frais avec des entrées au hasard ; la stratégie
   doit battre au moins 95 % des tirages (p <= 0,05).
5. **Stable** : la plupart des blocs du test glissant sont positifs, pas un seul bloc chanceux.
6. **Audit du `sceptique`** : pas de fuite du futur, pas de survivant choisi après coup,
   nombre total d'essais pris en compte (plus on essaie, plus on exige).

## Hypothèses du moteur (prudentes exprès)
- Entrée à l'ouverture de la bougie qui suit le signal.
- Stop et cible touchés dans la même bougie : on compte le stop.
- Ouverture au-delà du stop : sortie à l'ouverture (perte plus grande que 1 R).
- Frais aller-retour par défaut 0,2 % (spread + glissement d'un FNB canadien liquide).

## « Perdre peu, gagner gros », en chiffres
Avec un ratio gain/perte `b`, le taux de réussite minimum pour ne pas perdre est `1 / (1 + b)` :

| ratio b | réussite minimum |
|---|---|
| 1 | 50 % |
| 2 | 33 % |
| 3 | 25 % |
| 5 | 17 % |

Un objectif de taux de réussite seul ne veut rien dire : on vise une **espérance** positive et stable.

## Ce que les essais passés nous ont appris (nov. 2026)
- ~175 règles intraday testées sur 7 titres : aucune positive sur les deux moitiés. Toutes proches
  d'entrées au hasard moins les frais.
- Simulation Monte Carlo : aucun avantage sur la direction, mais bonne estimation des fourchettes
  de prix (utile pour placer stops et cibles).
- Le scanner « billets de loterie » : 39 alertes, aucune cible atteinte.

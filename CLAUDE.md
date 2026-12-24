# Tradingbot : environnement de trading assisté par IA

Projet de adem et d'un ami. Écrire en français (code, commentaires, rapports).

## Deux parties
- **Ancien système d'alertes** (racine : `signals.py`, `research.py`, `brief.py`, workflows `signaux`, `scan`, `brief`…) :
  tourne en simulation, ne pas casser.
- **Labo** (`labo/`) : le nouvel environnement. Indicateur maison 100 % mathématique, stratégies, backtests.
  Architecture : `docs/architecture.md`. Règles de validation : `docs/protocole.md`.

## Équipe d'agents (`.claude/agents/`)
Chaîne de travail : idée → formule → indicateur → stratégie → backtest → audit → papier → réel.

| agent | rôle |
|---|---|
| `chercheur` | propose des hypothèses écrites (pourquoi ça marcherait, formule, comment le réfuter) |
| `mathematicien` | transforme une hypothèse en indicateur causal, testé, documenté |
| `backtesteur` | branche l'indicateur sur une stratégie et applique le protocole, sans retoucher après le test |
| `gestionnaire-risque` | taille de position, R, baisse max, règles d'arrêt |
| `sceptique` | audite tout résultat positif avant qu'on y croie (biais, fuite du futur, surajustement) |

## Règles non négociables
1. **Aucun secret dans le dépôt** : il est public. Clés et sujets ntfy dans les secrets GitHub uniquement.
2. **Aucun ordre réel** n'est passé par le code tant que le protocole n'a pas validé une stratégie
   ET que adem l'a approuvée par écrit. Les ordres réels restent passés à la main pour l'instant.
3. **Pas de boucle infinie dans GitHub Actions** (l'ancien dépôt a été banni) : workflows déclenchés à la main
   ou cron simple, durée bornée.
4. **On juge l'espérance après frais**, pas le taux de réussite seul. « Perdre peu, gagner gros » =
   ratio gain/perte élevé ; le taux de réussite doit rester au-dessus de 1/(1+ratio).
5. **Chaque essai va au journal** (`labo/resultats/journal.md`), même raté. Compter les essais protège
   contre le surajustement.
6. Ne jamais inventer de données ou de résultats. Citer source et date.

## Commandes
```
pip install -r requirements.txt
python -m pytest -q tests                      # tests (causalité des indicateurs, moteur)
python -m labo.lancer --liste
python -m labo.lancer --strategie exemple_zscore --ticker BTCC-B.TO --intervalle 1h
```

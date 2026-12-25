# Architecture : un petit fonds en 3 départements

```
INFORMATION  ->  TRAITEMENT  ->  CONTRÔLE DU RISQUE (veto)  ->  EXÉCUTION
```
Chaque flèche est un contrat écrit (ci-dessous). Un département ne saute jamais le suivant :
le traitement ne passe pas d'ordre, l'exécution ne passe rien que le risque n'a pas accepté.

## Information (`labo/information/`)
- `donnees.py` : bougies Yahoo → DataFrame o,h,l,c,v en heure de Toronto (cache local, non versionné).
- `qualite.py` : contrôle bloquant avant tout backtest (trous, doublons, haut/bas incohérents, sauts aberrants, volume nul).
- `nouvelles/` : nouvelles du monde entier, collectées en continu, dédoublonnées et triées (voir `docs/information.md`).
- Plus tard : données d'entreprise (connecteur FMP), autres marchés.

## Traitement (`labo/traitement/`)
- `indicateurs/` : fonctions mathématiques pures et causales (`@indicateur`). L'indicateur maison viendra ici.
- `strategies/` : indicateurs → signaux `entree / stop / cible` (`@strategie`). `exemple_zscore` est un
  exemple de forme « perdre 1, viser 3 » (rejeté par le protocole, c'est normal).
- `backtest/moteur.py` : un seul moteur pour tous (entrée bougie suivante, stop prioritaire, gaps, frais).
- `backtest/mesures.py` : réussite, ratio gain/perte, seuil, espérance en R, baisse max.
- `backtest/validation.py` : entraînement/test, glissant, hasard, verdict.
- `labo/lancer.py` : ligne de commande + journal `labo/resultats/journal.md`.

## Contrôle du risque (`labo/risque/`), indépendant
- `controle.py` : `controler(Ordre, Compte) -> Decision`. Refuse si : mode réel, stratégie non autorisée,
  stop absent ou mal placé, ratio gain/perte trop faible, trop de positions, perte du jour ou totale dépassée.
  Calcule la quantité : capital × risque par trade ÷ distance du stop.
- `limites.json` : les limites chiffrées (modifiables seulement avec l'accord de adem).
- `strategies_validees.json` : liste des stratégies autorisées (vide au départ).

## Exécution (`labo/execution/`)
- `simulateur.py` : `CourtierSimule` (papier). `proposer()` passe obligatoirement par le contrôle du risque ;
  `mettre_a_jour()` ferme sur stop, objectif ou sortie forcée ; tout est journalisé (trades et refus).
- Plus tard : un vrai courtier avec API, avec les mêmes méthodes, branché seulement après validation et accord.

## Contrats
| de → vers | objet |
|---|---|
| Information → Traitement (prix) | DataFrame o,h,l,c,v + rapport de qualité |
| Information → Traitement (nouvelles) | `evenements(a=instant)` : événements connus à cet instant |
| Traitement (stratégie) → moteur | DataFrame `entree` (+1/-1/0), `stop`, `cible` (distances en prix) |
| Traitement → Risque | `Ordre(ticker, sens, prix, stop, cible, strategie)` |
| Risque → Exécution | `Decision(acceptee, quantite, risque_dollars, raisons)` |

## Tests et automatisation
- `tests/` : causalité de chaque indicateur, cas limites du moteur, veto du risque, courtier simulé, qualité.
- `.github/workflows/labo.yml` : tests à chaque PR, backtest à la demande. Aucune boucle.

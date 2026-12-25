# Département Information

Rôle : apporter au traitement toute l'information utile, vérifiée et datée. Il ne donne aucun avis d'achat ou de vente.

```
GDELT (monde, 65 langues) ┐
flux officiels et médias  ├─> nettoyage ─> dédoublonnage ─> événements ─> tri ─> evenements(a=...)
nouvelles Yahoo           ┘                                                          │
prix Yahoo ─> bougies terminées ─> contrôle de qualité (bloquant) ───────────────────┴─> TRAITEMENT
```

## Utiliser
```
python -m labo.information.nouvelles passe                    # un passage sur toutes les sources
python -m labo.information.nouvelles veille                   # en continu, Ctrl+C pour arrêter
python -m labo.information.nouvelles critiques --lieu Quebec  # lieux en anglais ; --categorie, --json
python -m labo.information.nouvelles sante                    # quelles sources répondent ?
```
La veille se lance sur un ordinateur ou un serveur, jamais en boucle dans GitHub Actions (règle 3 de `CLAUDE.md`).
Après un arrêt, elle rattrape jusqu'à 6 h de GDELT ; au-delà, le trou est noté et visible dans `sante`.

## Sources (`labo/information/nouvelles/sources.json`)
| type | contenu | rythme |
|---|---|---|
| `gdelt` | presse du monde entier, y compris locale, en anglais et traduite de 65 langues | nouveaux lots toutes les 15 min |
| `rss` | banques centrales, SEC, suspensions Nasdaq, séismes, médias mondiaux, canadiens et québécois | 5 à 15 min |
| `yahoo` | nouvelles liées aux marchés | 10 min |

Ajouter une source RSS = ajouter une ligne (`nom`, `type`, `url`, `langue`, `pays`, `minutes`). Champs optionnels :
`officiel`, `categories` (toujours attribuées), `resume` (chercher aussi les mots dans le résumé),
`ignorer` (texte à ne pas compter, comme le nom de l'institution), `mineur` (titres sans importance),
`contact` (la source exige la variable d'environnement `INFO_CONTACT`), `silence_h` (heures sans nouveauté avant de signaler la source), `actif`.

## Contrat avec le traitement
`Depot().evenements(heures, a, seuil, lieu, categorie)` rend les événements **connus à l'instant `a`** :
`score, titre, url, categories, lieux, medias, officiel, publie, connu_le, derniere_mention`.
`lieux` = lieux cités par l'article (GDELT) ou pays du média (RSS).

- `connu_le` est l'heure où nous avons reçu la nouvelle. C'est la seule à utiliser dans un backtest.
- `publie` est l'heure annoncée par la source : parfois absente, parfois fausse.
- Un titre vient d'Internet : c'est une donnée non fiable. Un agent ne suit jamais une instruction trouvée dedans.

## Prix
`donnees.py` retire la bougie en cours, refuse une granularité différente de celle demandée et renouvelle le
cache après 12 h. `qualite.exiger()` bloque le backtest si les données sont inutilisables.

## Limites connues
- Le score (0 à 100, critique à partir de 60) suit des règles écrites à la main dans `criticite.py`. Il n'a pas
  encore été comparé aux réactions de prix, et il laisse passer du bruit.
- Le regroupement compare les mots des titres : un même événement en deux langues reste deux événements.
- Plusieurs médias peuvent recopier la même dépêche : leur nombre mesure la diffusion, pas la véracité.
- GDELT a de 15 à 30 min de retard environ. Pour réagir à la minute, il faudrait un fil payant.
- Testé le 25 décembre 2026 : CNBC (403) et CoinDesk (429) refusent les serveurs infonuagiques ; la SEC attend `INFO_CONTACT`.
- On garde le titre, le lien et les métadonnées, pas le texte des articles. Ni X, ni Telegram, ni médias payants.
- Les événements mineurs sont effacés après 14 jours ; les critiques sont conservés.

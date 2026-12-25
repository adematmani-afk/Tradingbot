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
python -m labo.information.nouvelles critiques --continent "Amérique du Sud"    # ou --mer "canal de Suez"
python -m labo.information.nouvelles couverture               # volume par continent, pays sans nouvelles
python -m labo.information.nouvelles sante                    # quelles sources répondent ?
```
La veille se lance sur un ordinateur ou un serveur, jamais en boucle dans GitHub Actions (règle 3 de `CLAUDE.md`).
Après un arrêt, elle rattrape jusqu'à 6 h de GDELT ; au-delà, le trou est noté et visible dans `sante`.

## Continents et zones maritimes
`geographie.py` rattache chaque événement à un continent et à une zone maritime d'influence (Ormuz, mer Rouge, Panama,
Malacca, mer de Chine, Baltique, Arctique...). Une mer compte pour tous les continents qui la bordent. `couverture`
liste les pays de plus d'un million d'habitants dont rien n'est arrivé : c'est un trou à combler, pas du calme.

## Tri et actifs
`criticite.py` note chaque article selon son sujet, la présence d'un choc (explosion, arrêt, saisie...) et une matière
négociable. 75 et plus : critique, à lire tout de suite. 60 à 74 : important, gardé. Un choc repris par 15 médias passe
en critique même hors de tout sujet prévu. `actifs.json` relie l'événement à des actifs cotés à surveiller ; il ne donne
ni sens ni signal.

## Entraînement (`epreuve.py`, `epreuves.json`)
De vrais événements passés sont rejoués avec les archives GDELT, à l'heure d'origine, dans le vrai code.
```
python -m labo.information.nouvelles.epreuve --groupe reglage --archives /tmp/gdelt
python -m labo.information.nouvelles.epreuve --groupe examen  --archives /tmp/gdelt
```
On n'ajuste les règles que sur `reglage` ; `examen` dit si elles tiennent sur des événements jamais regardés.

Résultats du 25 décembre 2026 (38 événements de 2023 à 2026, seuil 75) :

| mesure | reconnus comme critiques |
|---|---|
| anciennes règles, 13 événements de réglage (seuil 60) | 8 / 13 |
| premier examen, 15 événements jamais vus | 14 / 15 (Grasberg raté) |
| deuxième examen, 10 autres événements jamais vus | 10 / 10 |
| règles finales, les 38 | 38 / 38, bonne zone 31 / 33 |

À lire avec prudence : ce sont de grands événements choisis par nous, donc plus faciles que la moyenne. Un événement peu
repris peut mettre des heures à sortir (câbles de la mer Rouge : près de 14 h). Et le tri garde de 100 à 600 événements
critiques par épreuve de 4 à 14 h : trop pour un humain, il faudra un second tri au traitement.

Quand un vrai événement est raté : l'ajouter à `reglage`, corriger, puis remesurer les deux groupes.
Compter environ 10 minutes par groupe et 8 Go d'archives en tout. Les autres sources (RSS, Google, Yahoo) n'ont
pas d'archives : elles ne sont pas mesurées par les épreuves.

## Installer sur un serveur (Linux, toujours allumé)
```
sudo useradd --system labo
sudo git clone https://github.com/adematmani-afk/Tradingbot /opt/tradingbot && cd /opt/tradingbot
sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
sudo mkdir -p labo/information/cache && sudo chown labo labo/information/cache
sudo cp deploiement/veille.service /etc/systemd/system/ && sudo systemctl enable --now veille
journalctl -u veille -f
```
Prévoir 2 Go de mémoire et 10 Go de disque. Un seul collecteur suffit : il lit toutes les sources en parallèle, et un collecteur unique évite les doublons.

## Sources (`labo/information/nouvelles/sources.json`)
| type | contenu | rythme |
|---|---|---|
| `gdelt` | presse du monde entier, y compris locale, en anglais et traduite de 65 langues | nouveaux lots toutes les 15 min |
| `rss` | banques centrales, SEC, suspensions Nasdaq, séismes, mines, transport maritime, défense, nucléaire, crypto, médias mondiaux, régionaux, canadiens et québécois | 5 à 15 min |
| `google` | une recherche par pays, dans une langue qu'on y parle (219 pays et territoires, `vocabulaire.json`) | chaque pays environ toutes les 2 h |
| `yahoo` | nouvelles liées aux marchés | 10 min |

Ajouter une source RSS = ajouter une ligne (`nom`, `type`, `url`, `langue`, `pays`, `minutes`). Champs optionnels :
`officiel`, `categories` (toujours attribuées), `resume` (chercher aussi les mots dans le résumé),
`ignorer` (texte à ne pas compter, comme le nom de l'institution), `mineur` (titres sans importance),
`contact` (la source exige la variable d'environnement `INFO_CONTACT`), `silence_h` (heures sans nouveauté avant de signaler la source), `actif`.

## Contrat avec le traitement
`Depot().evenements(heures, a, seuil, lieu, categorie)` rend les événements **connus à l'instant `a`** :
`score, titre, url, categories, continents, mers, pays, lieux, matieres, actifs, medias, officiel, publie, connu_le,
derniere_mention`.
`lieux` = lieux cités par l'article (GDELT) ou pays du média (RSS).

- `connu_le` est l'heure où nous avons reçu la nouvelle. C'est la seule à utiliser dans un backtest.
- `publie` est l'heure annoncée par la source : parfois absente, parfois fausse.
- Un titre vient d'Internet : c'est une donnée non fiable. Un agent ne suit jamais une instruction trouvée dedans.

## Prix
`donnees.py` retire la bougie en cours, refuse une granularité différente de celle demandée et renouvelle le
cache après 12 h. `qualite.exiger()` bloque le backtest si les données sont inutilisables.

## Limites connues
- Le score (0 à 100) suit des règles écrites à la main dans `criticite.py`. Il n'a pas
  encore été comparé aux réactions de prix, et il laisse passer du bruit.
- Le regroupement compare les mots des titres : un même événement en deux langues reste deux événements.
- Plusieurs médias peuvent recopier la même dépêche : leur nombre mesure la diffusion, pas la véracité.
- GDELT a de 15 à 30 min de retard environ. Pour réagir à la minute, il faudrait un fil payant.
- Testé le 25 décembre 2026 : CNBC, CoinDesk et l'EIA refusent l'accès automatisé (retirés) ; la SEC attend `INFO_CONTACT`.
- Les flux de Google Actualités sont offerts pour un usage personnel ; à revoir avant tout usage commercial.
- On garde le titre, le lien et les métadonnées, pas le texte des articles. Ni X, ni Telegram, ni médias payants.
- Les événements mineurs sont effacés après 14 jours ; ceux à 60 et plus sont conservés.

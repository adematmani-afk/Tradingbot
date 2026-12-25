"""Entraînement du collecteur : rejouer de vrais événements passés et compter ce qu'il rate.

    python -m labo.information.nouvelles.epreuve --groupe reglage --archives /tmp/gdelt
    python -m labo.information.nouvelles.epreuve --groupe examen  --archives /tmp/gdelt

Les archives GDELT du jour de l'événement passent dans le vrai code, lot par lot, à l'heure d'origine.
Méthode : on ajuste les règles sur le groupe « reglage » seulement ; « examen » mesure si elles tiennent
sur des événements jamais regardés. Après avoir retouché une règle à cause d'un échec de l'examen,
cet événement passe en « reglage » et il faut en trouver un nouveau.

Compter environ 200 Mo de téléchargement par événement (gardés dans le dossier d'archives).
"""
import argparse
import json
import os
import re
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import unquote

from labo.information.nouvelles import criticite, sources
from labo.information.nouvelles.depot import Depot
from labo.information.nouvelles.modele import lire_iso
from labo.information.nouvelles.sources import Recolte, SourceEnPanne

EPREUVES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "epreuves.json")


def charger(groupe=None, chemin=EPREUVES):
    with open(chemin, encoding="utf-8") as f:
        return [e for e in json.load(f)["epreuves"] if groupe in (None, e["groupe"])]


def lot(archives, quand, traduit):
    nom = quand.strftime(sources.FORMAT) + (".translation" if traduit else "") + ".gkg.csv.zip"
    chemin = os.path.join(archives, nom)
    if not os.path.exists(chemin):
        try:
            _, contenu = sources.telecharger(sources.GDELT + nom)
        except SourceEnPanne as e:
            if str(e) != "HTTP 404":
                raise
            contenu = b""
        with open(chemin + ".tmp", "wb") as f:
            f.write(contenu)
        os.replace(chemin + ".tmp", chemin)
    with open(chemin, "rb") as f:
        return f.read()


def heures_des_lots(epreuve):
    t = lire_iso(epreuve["debut"])
    t = t.replace(minute=t.minute // 15 * 15, second=0) + sources.PAS
    fin = lire_iso(epreuve["debut"]) + timedelta(hours=epreuve.get("heures", 4))
    while t <= fin:
        yield t
        t += sources.PAS


def rejouer(epreuve, archives):
    motif = re.compile(epreuve["motif"], re.I)
    debut = lire_iso(epreuve["debut"])
    depot, r = Depot(":memory:"), {"nom": epreuve["nom"], "collecte": None, "critique": None, "signale": None, "score": 0,
                                   "articles": 0, "total": 0, "critiques": 0, "rang": None}
    groupe, meilleur = depot.regroupeur(debut), None
    for t in heures_des_lots(epreuve):
        nouvelles = []
        for traduit in (False, True):
            contenu = lot(archives, t, traduit)
            if contenu:
                nouvelles += sources.analyser_gkg(sources._dezipper(contenu), {"nom": "gdelt"})
        r["total"] += len(nouvelles)
        trouves = {n.id for n in nouvelles if motif.search(n.titre) or motif.search(unquote(n.url))}
        r["articles"] += len(trouves)
        depot.enregistrer("gdelt", Recolte(nouvelles), t, groupe)
        minutes = int((t - debut).total_seconds() // 60)
        if trouves and r["collecte"] is None:
            r["collecte"] = minutes
        toutes = depot.evenements(a=t, a_confirmer=True)
        if r["signale"] is None and any(motif.search(e["titre"]) or motif.search(unquote(e["url"])) for e in toutes):
            r["signale"] = minutes
        evenements = [e for e in toutes if e["confirme"]]
        r["critiques"], r["a_confirmer"] = len(evenements), len(toutes) - len(evenements)
        for rang, e in enumerate(evenements, 1):
            if motif.search(e["titre"]) or motif.search(unquote(e["url"])):
                if r["critique"] is None:
                    r["critique"] = minutes
                r["rang"], meilleur = rang, e
                break
    if meilleur:
        r["score"], r["exemple"] = meilleur["score"], meilleur["titre"][:90]
        if "continents" in meilleur:
            attendus = [epreuve["continent"]] if epreuve["continent"] else []
            r["zone_ok"] = all(c in meilleur["continents"] for c in attendus) and (
                not epreuve.get("maritime") or epreuve["maritime"] in meilleur["mers"])
            r["zone"] = meilleur["continents"] + meilleur["mers"]
    depot.fermer()
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m labo.information.nouvelles.epreuve")
    ap.add_argument("--groupe", choices=["reglage", "examen"])
    ap.add_argument("--archives", required=True)
    ap.add_argument("--processus", type=int, default=os.cpu_count())
    ap.add_argument("--vague", type=int, help="1, 2 ou 3 ; toutes par défaut")
    a = ap.parse_args(argv)
    os.makedirs(a.archives, exist_ok=True)
    epreuves = [e for e in charger(a.groupe) if a.vague in (None, e.get("vague", 1))]
    a_prendre = sorted({(t, traduit) for e in epreuves for t in heures_des_lots(e) for traduit in (False, True)})
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda x: len(lot(a.archives, *x)), a_prendre))
    with ProcessPoolExecutor(a.processus) as pool:
        resultats = list(pool.map(rejouer, epreuves, [a.archives] * len(epreuves)))
    for e, r in zip(epreuves, resultats):
        print(f"{'CRITIQUE' if r['critique'] is not None else 'collecté' if r['collecte'] is not None else 'RATÉ':8s} "
              f"{r['nom']}\n         collecté +{r['collecte']} min, à confirmer +{r['signale']} min, critique +{r['critique']} min, "
              f"score {r['score']}, "
              f"rang {r['rang']}/{r['critiques']}, {r['articles']} articles sur {r['total']}"
              f"{'' if 'zone_ok' not in r else ', zone ' + ('juste' if r['zone_ok'] else 'FAUSSE ' + str(r['zone']))}"
              f"\n         {r.get('exemple', '')}")
    n = len(resultats)
    print(f"\n{a.groupe or 'tout'} : collectés {sum(r['collecte'] is not None for r in resultats)}/{n}, "
          f"classés critiques {sum(r['critique'] is not None for r in resultats)}/{n}, "
          f"zone juste {sum(bool(r.get('zone_ok')) for e, r in zip(epreuves, resultats) if e['continent'])}"
          f"/{sum(bool(e['continent']) for e in epreuves)}, seuil {criticite.SEUIL_CRITIQUE}")
    return resultats


if __name__ == "__main__":
    main()

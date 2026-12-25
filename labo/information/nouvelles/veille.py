"""Collecte ponctuelle ou continue, et consultation des nouvelles.

    python -m labo.information.nouvelles passe
    python -m labo.information.nouvelles veille [--duree 60]
    python -m labo.information.nouvelles critiques [--heures 24] [--lieu Quebec] [--categorie energie] [--json]
    python -m labo.information.nouvelles sante

La veille continue se lance sur un ordinateur ou un serveur, JAMAIS dans GitHub Actions
(règle 3 de CLAUDE.md : pas de boucle).
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

from labo.information.nouvelles.criticite import CATEGORIES, SEUIL_CRITIQUE
from labo.information.nouvelles.depot import CHEMIN, Depot
from labo.information.nouvelles.geographie import CONTINENTS, MERS
from labo.information.nouvelles.modele import lire_iso, maintenant
from labo.information.nouvelles.sources import PAUSE, charger_catalogue, lire

ATTENTE_MAX_MIN = 60


def prochain_essai(source, etat):
    """Heure du prochain passage ; après des échecs, on espace les essais au lieu d'insister."""
    if not etat.get("dernier_essai"):
        return None
    minutes = source["minutes"]
    if etat["echecs"]:
        if PAUSE in (etat["erreur"] or ""):         # pause commune à toutes les recherches Google : on revient à sa fin
            minutes = max(minutes, 5)
        else:
            minutes = max(minutes, min(ATTENTE_MAX_MIN, minutes * 2 ** min(etat["echecs"], 10)))
    return lire_iso(etat["dernier_essai"]) + timedelta(minutes=minutes)


def a_lire(depot, catalogue, quand):
    dues = []
    for s in catalogue:
        p = prochain_essai(s, depot.etat_source(s["nom"]))
        if p is None or p <= quand:
            dues.append(s)
    return dues


def passer(depot, sources, lecteur=lire, groupe=None):
    """Lit les sources en parallèle. Une source en panne n'arrête pas les autres."""
    bilan = {"ajoutees": 0, "lues": 0, "pannes": {}}
    if not sources:
        return bilan
    groupe = groupe or depot.regroupeur(maintenant())
    with ThreadPoolExecutor(8) as pool:
        travaux = {pool.submit(lecteur, s, depot.etat_source(s["nom"])): s["nom"] for s in sources}
        for t in as_completed(travaux):
            nom = travaux[t]
            try:
                recolte = t.result()
            except Exception as e:                      # noqa: BLE001 - toute panne est notée, jamais cachée
                depot.noter_echec(nom, f"{type(e).__name__} : {e}")
                bilan["pannes"][nom] = str(e)[:150]
                continue
            bilan["ajoutees"] += depot.enregistrer(nom, recolte, groupe=groupe)
            bilan["lues"] += 1
    return bilan


def afficher_bilan(b):
    print(f"{maintenant():%Y-%m-%d %H:%M:%S} UTC | {b['lues']} source(s) lue(s) | "
          f"{b['ajoutees']} nouvelle(s) | {len(b['pannes'])} panne(s)", flush=True)
    for nom, e in b["pannes"].items():
        print(f"  EN PANNE {nom} : {e}", flush=True)


def afficher_evenements(evenements, limite):
    for e in evenements[:limite]:
        print(f"[{e['score']:3d}] {'' if e['confirme'] else 'À CONFIRMER : '}{e['titre']}")
        print(f"      {', '.join(e['categories'][:4]) or 'forte diffusion'} | {len(e['medias'])} média(s), {len(e['langues'])} langue(s){' | OFFICIEL' if e['officiel'] else ''}"
              f" | connu le {e['connu_le']} | {', '.join(e['continents'] + e['mers'])}"
              f" | {', '.join(e['pays'][:3])}")
        if e["actifs"]:
            print(f"      à surveiller : {', '.join(e['actifs'])}")
        print(f"      {e['url']}")
    print(f"{len(evenements)} affaire(s)")


def nouvelles_affaires(affaires, vus):
    """Affaires jamais annoncées. `vus` retient (événement, confirmé) : une confirmation est une nouvelle annonce.

    Une affaire regroupe plusieurs événements et son premier peut changer : on regarde donc tous ses membres.
    """
    nouvelles = [e for e in affaires if not any((m, e["confirme"]) in vus or (m, True) in vus for m in e["membres"])]
    vus.update((m, e["confirme"]) for e in affaires for m in e["membres"])
    return nouvelles


def veiller(depot, catalogue, duree=None, dormir=time.sleep):
    fin = maintenant() + timedelta(minutes=duree) if duree else None
    vus = set()
    nouvelles_affaires(depot.evenements(a_confirmer=True), vus)
    entretien = None
    while fin is None or maintenant() < fin:
        if entretien is None or maintenant() - entretien > timedelta(hours=6):
            depot.purger()
            groupe = depot.regroupeur(maintenant())     # recharge les titres et oublie les plus vieux
            entretien = maintenant()
        dues = a_lire(depot, catalogue, maintenant())
        if dues:
            bilan = passer(depot, dues, groupe=groupe)
            afficher_bilan(bilan)
            nouveaux = nouvelles_affaires(depot.evenements(a_confirmer=True), vus) if bilan["ajoutees"] else []
            if nouveaux:
                afficher_evenements(nouveaux, 10)
        dormir(15)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m labo.information.nouvelles")
    ap.add_argument("--base", default=CHEMIN)
    sp = ap.add_subparsers(dest="action", required=True)
    sp.add_parser("passe", help="lire toutes les sources une fois")
    v = sp.add_parser("veille", help="lire en continu")
    v.add_argument("--duree", type=float, help="minutes ; sans limite par défaut")
    c = sp.add_parser("critiques", help="événements classés")
    c.add_argument("--heures", type=float, default=24)
    c.add_argument("--seuil", type=int, default=SEUIL_CRITIQUE)
    c.add_argument("--lieu", help="nom anglais, ex. Quebec, Canada, Japan")
    c.add_argument("--categorie", choices=sorted(CATEGORIES))
    c.add_argument("--continent", choices=CONTINENTS)
    c.add_argument("--mer", choices=sorted(MERS))
    c.add_argument("--limite", type=int, default=30)
    c.add_argument("--a-confirmer", action="store_true", help="montrer aussi ce que moins de trois médias racontent")
    c.add_argument("--json", action="store_true")
    sp.add_parser("sante", help="état des sources")
    sp.add_parser("couverture", help="volume par continent et pays sans nouvelles")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    catalogue, depot = charger_catalogue(), Depot(a.base)
    try:
        if a.action == "passe":
            b = passer(depot, catalogue)
            afficher_bilan(b)
            return 0 if b["lues"] else 1
        if a.action == "veille":
            try:
                veiller(depot, catalogue, a.duree)
            except KeyboardInterrupt:
                print("Veille arrêtée.")
        elif a.action == "critiques":
            ev = depot.evenements(a.heures, seuil=a.seuil, lieu=a.lieu, categorie=a.categorie,
                                  continent=a.continent, mer=a.mer, a_confirmer=a.a_confirmer)
            if a.json:
                print(json.dumps(ev[:a.limite], ensure_ascii=False, indent=1))
            else:
                afficher_evenements(ev, a.limite)
        elif a.action == "couverture":
            for c, v in depot.couverture().items():
                print(f"{c:17s} {v['articles']:7d} articles | {v['medias']:5d} médias | {v['pays']:3d} pays"
                      f"{' | aucune nouvelle : ' + ', '.join(v['muets']) if v['muets'] else ''}")
        else:
            for s in depot.sante(catalogue):
                print(f"{s['etat']:15s} {s['nom']:32s} {s['detail']}")
        return 0
    finally:
        depot.fermer()

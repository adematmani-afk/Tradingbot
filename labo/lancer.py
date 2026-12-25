"""Lance un backtest complet et l'inscrit au journal des expériences.

    python -m labo.lancer --strategie exemple_zscore --ticker BTCC-B.TO --intervalle 1h
    python -m labo.lancer --liste                      # stratégies disponibles
    python -m labo.lancer ... --param seuil=-2.5 --param cible_atr=4

Chaque lancement écrit labo/resultats/<date>_<strategie>_<ticker>.json et ajoute une ligne à
labo/resultats/journal.md, y compris les échecs : un essai raté reste une information.
"""
import argparse
import json
import os
from datetime import datetime, timezone

from labo.information import donnees, qualite
from labo.traitement.backtest.moteur import Reglages
from labo.traitement.backtest.validation import juger
from labo.traitement.strategies import charger_tout

ICI = os.path.dirname(os.path.abspath(__file__))
RESULTATS = os.path.join(ICI, "resultats")


def _valeur(v):
    for f in (int, float):
        try:
            return f(v)
        except ValueError:
            pass
    return {"true": True, "false": False}.get(v.lower(), v)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategie")
    ap.add_argument("--ticker", action="append", help="répétable")
    ap.add_argument("--intervalle", default="1d")
    ap.add_argument("--param", action="append", default=[], help="nom=valeur, répétable")
    ap.add_argument("--frais", type=float, default=0.2, help="aller-retour en %%")
    ap.add_argument("--intraday", action="store_true", help="sortie forcée en fin de séance")
    ap.add_argument("--max-bougies", type=int)
    ap.add_argument("--breakeven-r", type=float)
    ap.add_argument("--suivi-r", type=float)
    ap.add_argument("--tirages", type=int, default=200)
    ap.add_argument("--liste", action="store_true")
    a = ap.parse_args(argv)

    strategies = charger_tout()
    if a.liste or not a.strategie:
        print("Stratégies :", ", ".join(sorted(strategies)))
        return
    fn = strategies[a.strategie]
    params = dict(p.split("=", 1) for p in a.param)
    params = {k: _valeur(v) for k, v in params.items()}
    rg = Reglages(frais_pct=a.frais, sortie_fin_de_seance=a.intraday, max_bougies=a.max_bougies,
                  seuil_breakeven_r=a.breakeven_r, suivi_stop_r=a.suivi_r)

    os.makedirs(RESULTATS, exist_ok=True)
    refus = 0
    for tk in a.ticker or ["BTCC-B.TO"]:
        try:
            df = donnees.charger(tk, a.intervalle)
            avertissements = qualite.exiger(df)
        except (donnees.DonneesIndisponibles, qualite.DonneesRefusees) as e:
            print(f"\n=== {tk} {a.intervalle} : AUCUN BACKTEST, données refusées : {e}")
            refus += 1
            continue
        rapport = juger(fn, params, df, rg, a.tirages)
        rapport["contexte"] = {
            "strategie": a.strategie, "params": params, "ticker": tk, "intervalle": a.intervalle,
            "periode": [str(df.index[0]), str(df.index[-1])], "bougies": len(df),
            "avertissements_donnees": avertissements,
            "reglages": rg.__dict__, "lance_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        afficher(rapport)
        enregistrer(rapport)
    if refus:
        raise SystemExit(1)


def afficher(r):
    c = r["contexte"]
    print(f"\n=== {c['strategie']} {c['params']} | {c['ticker']} {c['intervalle']} | {c['bougies']} bougies")
    for probleme, n in c["avertissements_donnees"].items():
        print(f"  DONNÉES       {probleme} : {n}")
    for nom in ("entrainement", "test"):
        m = r[nom]
        if not m.get("trades"):
            print(f"  {nom:13s} aucun trade")
            continue
        print(f"  {nom:13s} {m['trades']:4d} trades | réussite {m['taux_reussite']:5.1f} % "
              f"(seuil {m['seuil_reussite']} %) | gain/perte {m['ratio_gain_perte']} | "
              f"espérance {m['esperance_r']:+.3f} R ± {m['erreur_type_r']} | baisse max {m['baisse_max_pct']} %")
    print(f"  glissant      espérance par bloc (R) : {r['glissant_esperance_r']}")
    print(f"  hasard        médiane {r['hasard']['esperance_mediane_r']} R, p = {r['hasard']['p']}")
    print(f"  VERDICT       {r['verdict']}" + (f" : {'; '.join(r['raisons'])}" if r["raisons"] else ""))


def enregistrer(r):
    c = r["contexte"]
    jour = c["lance_le"][:10]
    nom = f"{c['lance_le'][:19].replace(':', '')}_{c['strategie']}_{c['ticker']}_{c['intervalle']}.json"
    with open(os.path.join(RESULTATS, nom), "w") as f:
        json.dump(r, f, indent=1, ensure_ascii=False, default=str)
    journal = os.path.join(RESULTATS, "journal.md")
    neuf = not os.path.exists(journal)
    with open(journal, "a") as f:
        if neuf:
            f.write("# Journal des expériences\n\n| date | stratégie | params | ticker | int. | trades test |"
                    " réussite test | gain/perte | espérance test (R) | p hasard | verdict |\n"
                    "|---|---|---|---|---|---|---|---|---|---|---|\n")
        t = r["test"]
        f.write(f"| {jour} | {c['strategie']} | {c['params']} | {c['ticker']} | {c['intervalle']} | "
                f"{t.get('trades', 0)} | {t.get('taux_reussite', '-')} % | {t.get('ratio_gain_perte', '-')} | "
                f"{t.get('esperance_r', '-')} | {r['hasard']['p']} | {r['verdict']} |\n")


if __name__ == "__main__":
    main()

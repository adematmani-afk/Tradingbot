"""Mémoire des nouvelles (SQLite, un seul fichier non versionné).

Règle d'or : `connu_le` est l'heure où NOUS avons reçu la nouvelle. Le traitement ne doit utiliser
que cette heure, sinon un backtest « connaîtrait » une nouvelle avant de l'avoir reçue.
"""
import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from datetime import timedelta

from labo.information.nouvelles import criticite
from labo.information.nouvelles.modele import iso, lire_iso, maintenant

CHEMIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "nouvelles.sqlite")
FENETRE_H = 48          # au-delà, un titre semblable est un autre événement
RESSEMBLANCE = 0.5      # part minimale de mots communs (Jaccard)

SCHEMA = """
CREATE TABLE IF NOT EXISTS nouvelles(
  id TEXT PRIMARY KEY, evenement TEXT NOT NULL, source TEXT NOT NULL, domaine TEXT NOT NULL,
  titre TEXT NOT NULL, url TEXT NOT NULL, publie TEXT, connu_le TEXT NOT NULL, ancienne INTEGER NOT NULL,
  langue TEXT, lieux TEXT NOT NULL, categories TEXT NOT NULL, ton REAL, score INTEGER NOT NULL,
  officiel INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS i_connu ON nouvelles(connu_le);
CREATE INDEX IF NOT EXISTS i_evenement ON nouvelles(evenement);
CREATE TABLE IF NOT EXISTS sources(
  nom TEXT PRIMARY KEY, dernier_essai TEXT, dernier_succes TEXT, derniere_nouveaute TEXT,
  echecs INTEGER NOT NULL DEFAULT 0, erreur TEXT, avertissement TEXT, curseur TEXT, etag TEXT, modifie TEXT);
CREATE TABLE IF NOT EXISTS trous(source TEXT NOT NULL, constate_le TEXT NOT NULL, detail TEXT NOT NULL);
"""


def mots(titre):
    """Mots importants d'un titre ; paires de caractères pour les écritures sans espaces."""
    t = unicodedata.normalize("NFKD", titre.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    r = set()
    for m in re.findall(r"\w+", t):
        if re.search(r"[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f]", m):
            r.update(m[i:i + 2] for i in range(len(m) - 1))
        elif len(m) > 3 or m.isdigit():
            r.add(m)
    return frozenset(r)


class Regroupeur:
    """Rattache chaque titre à un événement déjà vu si les mots se ressemblent assez."""

    def __init__(self):
        self.titres, self.par_mot = {}, defaultdict(set)

    def ajouter(self, cle, evenement, m):
        self.titres[cle] = (evenement, m)
        for x in m:
            self.par_mot[x].add(cle)

    def chercher(self, m):
        if len(m) < 4:
            return None
        communs = Counter()
        for x in m:
            if len(self.par_mot.get(x, ())) <= 500:      # un mot trop courant ne distingue rien
                communs.update(self.par_mot.get(x, ()))
        meilleur, choix = 0, None
        for cle in communs:
            evenement, autre = self.titres[cle]
            j = len(m & autre) / len(m | autre)
            if j > meilleur:
                meilleur, choix = j, evenement
        return choix if meilleur >= RESSEMBLANCE else None


class Depot:
    def __init__(self, chemin=CHEMIN):
        if chemin != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
        self.db = sqlite3.connect(chemin, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def fermer(self):
        self.db.close()

    # --- écriture ---------------------------------------------------------------------------------
    def etat_source(self, nom):
        r = self.db.execute("SELECT * FROM sources WHERE nom=?", (nom,)).fetchone()
        return dict(r) if r else {}

    def regroupeur(self, quand):
        g = Regroupeur()
        for r in self.db.execute("SELECT id, evenement, titre FROM nouvelles WHERE connu_le >= ?",
                                 (iso(quand - timedelta(hours=FENETRE_H)),)):
            g.ajouter(r["id"], r["evenement"], mots(r["titre"]))
        return g

    def enregistrer(self, nom, recolte, quand=None, groupe=None):
        """Ajoute les nouvelles inédites et avance le curseur, d'un seul bloc : tout ou rien."""
        quand = quand or maintenant()
        t = iso(quand)
        groupe = groupe or self.regroupeur(quand)
        ajoutees = 0
        with self.db:
            for n in recolte.nouvelles:
                if self.db.execute("SELECT 1 FROM nouvelles WHERE id=?", (n.id,)).fetchone():
                    continue
                publie = n.publie if n.publie and n.publie <= iso(quand + timedelta(minutes=10)) else None
                ancienne = bool(publie and lire_iso(publie) < quand - timedelta(hours=FENETRE_H))
                m = mots(n.titre)
                evenement = (None if ancienne else groupe.chercher(m)) or n.id
                self.db.execute(
                    "INSERT INTO nouvelles VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (n.id, evenement, n.source, n.domaine, n.titre, n.url, publie, t, ancienne, n.langue,
                     json.dumps(n.lieux, ensure_ascii=False), json.dumps(n.categories), n.ton,
                     criticite.score_article(n.categories, n.officiel), n.officiel))
                if not ancienne:
                    groupe.ajouter(n.id, evenement, m)
                ajoutees += 1
            self.db.executemany("INSERT INTO trous VALUES(?,?,?)", [(nom, t, d) for d in recolte.trous])
            self.db.execute(
                """INSERT INTO sources(nom, dernier_essai, dernier_succes, derniere_nouveaute, echecs, erreur,
                                       avertissement, curseur, etag, modifie) VALUES(?,?,?,?,0,NULL,?,?,?,?)
                   ON CONFLICT(nom) DO UPDATE SET dernier_essai=excluded.dernier_essai,
                     dernier_succes=excluded.dernier_succes,
                     derniere_nouveaute=COALESCE(excluded.derniere_nouveaute, derniere_nouveaute),
                     echecs=0, erreur=NULL, avertissement=excluded.avertissement,
                     curseur=excluded.curseur, etag=excluded.etag, modifie=excluded.modifie""",
                (nom, t, t, t if ajoutees else None, recolte.avertissement, recolte.curseur,
                 recolte.etag, recolte.modifie))
        return ajoutees

    def noter_echec(self, nom, erreur, quand=None):
        with self.db:
            self.db.execute(
                """INSERT INTO sources(nom, dernier_essai, echecs, erreur) VALUES(?,?,1,?)
                   ON CONFLICT(nom) DO UPDATE SET dernier_essai=excluded.dernier_essai,
                     echecs=echecs+1, erreur=excluded.erreur""",
                (nom, iso(quand or maintenant()), str(erreur)[:300]))

    def purger(self, jours=14, quand=None):
        """Retire les événements anciens et mineurs. Un événement critique est gardé en entier."""
        limite = iso((quand or maintenant()) - timedelta(days=jours))
        with self.db:
            return self.db.execute(
                """DELETE FROM nouvelles WHERE evenement IN (
                     SELECT evenement FROM nouvelles GROUP BY evenement
                     HAVING MAX(connu_le) < ? AND
                            MAX(score) + MIN(25, 5 * (COUNT(DISTINCT domaine) - 1)) < ?)""",
                (limite, criticite.SEUIL_CRITIQUE)).rowcount

    # --- lecture (contrat avec le traitement) -------------------------------------------------------
    def evenements(self, heures=24, a=None, seuil=criticite.SEUIL_CRITIQUE, lieu=None, categorie=None):
        """Événements classés, tels qu'on les connaissait à l'instant `a` (maintenant par défaut)."""
        a = a or maintenant()
        groupes = defaultdict(list)
        for r in self.db.execute(
                "SELECT * FROM nouvelles WHERE connu_le <= ? AND connu_le > ? AND ancienne=0 ORDER BY connu_le, rowid",
                (iso(a), iso(a - timedelta(hours=heures)))):
            groupes[r["evenement"]].append(r)
        sortie = []
        for cle, articles in groupes.items():
            tete = max(articles, key=lambda r: r["score"])
            medias = sorted({r["domaine"] for r in articles})
            score = criticite.score_evenement(tete["score"], len(medias))
            if score < seuil:
                continue
            categories = criticite.fusionner(*(json.loads(r["categories"]) for r in articles))
            lieux = list(dict.fromkeys(x for r in articles for x in json.loads(r["lieux"])))
            if categorie and categorie not in categories:
                continue
            if lieu and not any(lieu.lower() in x.lower() for x in lieux):
                continue
            sortie.append({
                "evenement": cle, "score": score, "titre": tete["titre"], "url": tete["url"],
                "langue": tete["langue"], "categories": sorted(categories, key=categories.get, reverse=True),
                "lieux": lieux[:10], "medias": medias, "officiel": any(r["officiel"] for r in articles),
                "publie": tete["publie"], "connu_le": articles[0]["connu_le"],
                "derniere_mention": articles[-1]["connu_le"]})
        return sorted(sortie, key=lambda e: (e["score"], len(e["medias"]), e["derniere_mention"]), reverse=True)

    def sante(self, catalogue, quand=None):
        """État de chaque source. Le silence d'une source n'est pas une absence de nouvelles."""
        quand = quand or maintenant()
        r = []
        for s in catalogue:
            e = self.etat_source(s["nom"])
            trous = self.db.execute("SELECT detail FROM trous WHERE source=? AND constate_le > ?",
                                    (s["nom"], iso(quand - timedelta(days=7)))).fetchall()
            silence = timedelta(hours=s.get("silence_h", 24))
            if not e:
                etat, detail = "jamais lue", ""
            elif e["echecs"]:
                etat, detail = "en panne", f"{e['echecs']} échec(s) de suite : {e['erreur']}"
            elif e["derniere_nouveaute"] is None or lire_iso(e["derniere_nouveaute"]) < quand - silence:
                etat, detail = "silencieuse", f"rien de neuf depuis {e['derniere_nouveaute'] or 'le début'}"
            elif e["avertissement"]:
                etat, detail = "incomplète", e["avertissement"]
            elif trous:
                etat, detail = "ok, avec trous", f"{len(trous)} en 7 jours, dernier : {trous[-1]['detail']}"
            else:
                etat, detail = "ok", ""
            r.append({"nom": s["nom"], "etat": etat, "detail": detail, "dernier_succes": e.get("dernier_succes")})
        return r
